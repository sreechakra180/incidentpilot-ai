"""Background monitoring loop: collect → store → detect → open incidents → dispatch agents."""
from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import Anomaly, Deployment, LogRecord, MetricSample, Service, User
from app.database.session import engine as db_engine
from app.database.session import session_scope
from app.ml.feature_engineering import RAW_FEATURES
from app.monitoring.health_checker import derive_status
from app.monitoring.log_collector import store_logs
from app.monitoring.metrics_collector import (
    ANOMALIES_TOTAL,
    REAL_SERVICE_NAME,
    SERVICE_HEALTH,
    HostMetricsCollector,
    publish_sample,
)
from app.monitoring.simulator import PROFILES
from app.services import incident_service
from app.services.audit_service import audit
from app.services.registry import model_registry, simulator

log = get_logger(__name__)
REAL_WARMUP_SAMPLES = 60
RETENTION = timedelta(hours=6)


class MonitoringEngine:
    def __init__(self):
        self.lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="agents")
        self.host = HostMetricsCollector()
        self.task: asyncio.Task | None = None
        self.last_tick: datetime | None = None
        self.ticks = 0
        self.extra_collectors: list = []  # e.g. physical telemetry collector (Cyberwave module)

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    # ---------------- bootstrap ----------------
    def bootstrap(self) -> None:
        s = get_settings()
        from app.database.models import Organization, Project

        with session_scope() as db:
            org = db.scalar(select(Organization).where(Organization.slug == "demo"))
            proj = db.scalar(select(Project).where(Project.organization_id == org.id, Project.slug == "default")) if org else None
            org_id = org.id if org else None
            proj_id = proj.id if proj else None
            existing = {sv.name for sv in db.scalars(select(Service))}
            for p in PROFILES.values():
                if p.name not in existing:
                    db.add(Service(organization_id=org_id, project_id=proj_id, name=p.name, display_name=p.display_name,
                                   kind=p.kind, environment="demo", is_simulated=True, version=p.version,
                                   replicas=p.replicas, config=p.config, dependencies=p.dependencies))
            if REAL_SERVICE_NAME not in existing:
                db.add(Service(organization_id=org_id, project_id=proj_id, name=REAL_SERVICE_NAME,
                               display_name="IncidentPilot Backend (real host)", kind="platform",
                               environment=s.environment, is_simulated=False, version="1.0.0", replicas=1,
                               config={"runtime": "Python / FastAPI"}, dependencies=[]))
            for sv in db.scalars(select(Service).where(Service.organization_id.is_(None))):
                sv.organization_id = org_id
                sv.project_id = proj_id
            if not db.scalar(select(User).where(User.username == "oncall")):
                db.add(User(username="oncall", full_name="On-call Engineer", role="operator"))
                db.add(User(username="admin", full_name="Platform Admin", role="admin"))
            # Re-sync simulator versions with persisted service records
            for sv in db.scalars(select(Service).where(Service.is_simulated.is_(True))):
                if sv.name in simulator.services:
                    simulator.services[sv.name].version = sv.version
                    simulator.services[sv.name].replicas = sv.replicas
        for name in PROFILES:
            if not model_registry.get(name) and not model_registry.load(name):
                model_registry.train_simulated_baseline(name)
        model_registry.load(REAL_SERVICE_NAME)
        for c in self.extra_collectors:
            c.bootstrap()

    # ---------------- one tick ----------------
    def tick(self) -> dict:
        with self.lock:
            now = datetime.now(timezone.utc)
            s = get_settings()
            opened: list[int] = []
            anomalies = 0
            with session_scope() as db:
                services = {sv.name: sv for sv in db.scalars(select(Service))}
                for ev in simulator.drain_events():
                    if ev["type"] == "deployment":
                        svc = services[ev["service"]]
                        for d in db.scalars(select(Deployment).where(Deployment.service_id == svc.id, Deployment.status == "active")):
                            d.status = "superseded"
                        svc.version = ev["version"]
                        db.add(Deployment(service_id=svc.id, version=ev["version"], previous_version=ev["previous_version"],
                                          change_summary=ev["summary"], deployed_at=now, status="active"))
                        audit(db, "ci-pipeline", "deployment.created", "service", svc.name, version=ev["version"],
                              simulated=True)
                batch: list[tuple[Service, dict, bool]] = []
                if s.demo_mode:
                    for item in simulator.step(now):
                        svc = services.get(item["service"])
                        if not svc:
                            continue
                        store_logs(db, svc, item["logs"], now, simulated=True)
                        batch.append((svc, item["sample"], True))
                pool = db_engine.pool
                db_conns = float(pool.checkedout()) if hasattr(pool, "checkedout") else None
                if REAL_SERVICE_NAME in services:
                    batch.append((services[REAL_SERVICE_NAME], self.host.collect(db_conns), False))

                for svc, sample, simulated in batch:
                    m = MetricSample(service_id=svc.id, timestamp=now, is_simulated=simulated, **sample)
                    db.add(m)
                    db.flush()
                    publish_sample(svc.name, sample, simulated)
                    model = model_registry.get(svc.name)
                    if model is None:
                        continue
                    det = model.score_batch([sample], [now])[0]
                    if det.is_anomaly:
                        anomalies += 1
                        ANOMALIES_TOTAL.labels(svc.name, det.category).inc()
                        db.add(Anomaly(service_id=svc.id, metric_sample_id=m.id, timestamp=now, score=det.score,
                                       is_anomaly=True, category=det.category,
                                       contributing_features=det.contributions, detector=det.detector,
                                       model_version=det.model_version))
                db.flush()

                for svc, _, simulated in batch:
                    flags = self._recent_flags(db, svc.id, s.incident_window)
                    svc.status = derive_status(flags)
                    SERVICE_HEALTH.labels(svc.name, str(simulated).lower()).set(
                        {"healthy": 1, "degraded": 0.5, "down": 0}[svc.status])
                    if sum(flags) >= s.incident_min_anomalies:
                        inc_id = incident_service.open_or_attach(db, svc)
                        if inc_id:
                            opened.append(inc_id)
                self._maybe_train_real(db, services[REAL_SERVICE_NAME])
                self.ticks += 1
                if self.ticks % 200 == 0:
                    cutoff = now - RETENTION
                    db.execute(delete(LogRecord).where(LogRecord.timestamp < cutoff))
                    db.execute(delete(MetricSample).where(MetricSample.timestamp < cutoff))
            for c in self.extra_collectors:
                try:
                    opened += c.tick(now)
                except Exception as exc:
                    log.warning("extra collector failed: %s", exc)
            self.last_tick = now
        for inc_id in opened:
            self.dispatch_investigation(inc_id)
        return {"anomalies": anomalies, "incidents_opened": opened}

    def _recent_flags(self, db, service_id: int, window: int) -> list[bool]:
        sample_ids = list(db.scalars(select(MetricSample.id).where(MetricSample.service_id == service_id)
                                     .order_by(MetricSample.timestamp.desc()).limit(window)))
        if not sample_ids:
            return []
        flagged = set(db.scalars(select(Anomaly.metric_sample_id).where(Anomaly.metric_sample_id.in_(sample_ids))))
        return [sid in flagged for sid in reversed(sample_ids)]

    def _maybe_train_real(self, db, svc: Service) -> None:
        if model_registry.get(svc.name):
            return
        count = db.scalar(select(func.count()).select_from(MetricSample).where(MetricSample.service_id == svc.id))
        if count and count >= REAL_WARMUP_SAMPLES:
            rows = list(db.scalars(select(MetricSample).where(MetricSample.service_id == svc.id)
                                   .order_by(MetricSample.timestamp.desc()).limit(720)))
            model_registry.train(svc.name, [{f: getattr(r, f) for f in RAW_FEATURES} for r in rows],
                                 [r.timestamp for r in rows], "historical")
            log.info("trained real-host model from %d historical samples", len(rows))

    def dispatch_investigation(self, incident_id: int) -> None:
        from app.services.analysis_service import run_investigation

        self.executor.submit(run_investigation, incident_id)

    # ---------------- loop ----------------
    async def _loop(self) -> None:
        tick_s = get_settings().tick_seconds
        while True:
            try:
                await asyncio.to_thread(self.tick)
            except Exception:
                log.exception("monitoring tick failed")
            await asyncio.sleep(tick_s)

    def start(self) -> None:
        if not self.running:
            self.task = asyncio.get_event_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
            self.task = None


monitoring_engine = MonitoringEngine()
