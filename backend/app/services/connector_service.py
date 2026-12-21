"""Polls the configured connectors and turns what they return into services, metrics, logs, releases and incidents."""
from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import SecretUnreadable, decrypt
from app.core.logging import get_logger
from app.database.models import Anomaly, Deployment, Incident, Integration, LogRecord, Project, Service
from app.database.session import session_scope
from app.integrations import elasticsearch, kubernetes, loki, prometheus
from app.integrations.connector import Connector, ConnectorError
from app.ml.feature_engineering import RAW_FEATURES
from app.services import incident_service
from app.services.telemetry_service import get_or_create_service, record_metrics

log = get_logger(__name__)
CHECK_EVERY_S = 5
MAX_NAME = 64  # Service.name


# ---------------- configuration ----------------
class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=512)
    auth: Literal["bearer", "basic", "api_key"] = "bearer"
    ca_cert: str | None = Field(default=None, max_length=20000)

    @field_validator("url")
    @classmethod
    def _plain_base_url(cls, v: str) -> str:
        p = urlsplit(v.strip())
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ValueError("must be an http(s) URL")
        if p.username or p.password or p.query or p.fragment:
            raise ValueError("must not contain credentials, a query or a fragment; use the credential field")
        return v.strip().rstrip("/")


class PrometheusConfig(_Config):
    service: str | None = Field(default=None, max_length=MAX_NAME)  # default: the integration's name
    queries: dict[Literal["cpu", "memory", "disk", "network", "latency_ms", "error_rate", "db_connections"], str] = Field(default_factory=dict)


class LokiConfig(_Config):
    selector: str | None = Field(default=None, max_length=1000, pattern=r"^\{.*\}$")
    service_label: str | None = Field(default=None, max_length=128)
    tenant_id: str | None = Field(default=None, max_length=128, pattern=r"^[\w.|-]+$")


class ElasticsearchConfig(_Config):
    index: str | None = Field(default=None, max_length=256, pattern=r"^[^/\\?#\s]+$")
    service_field: str | None = Field(default=None, max_length=128)
    message_field: str | None = Field(default=None, max_length=128)
    timestamp_field: str | None = Field(default=None, max_length=128)


class KubernetesConfig(_Config):
    namespace: str = Field(default="default", max_length=63, pattern=r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


CONFIGS: dict[str, type[_Config]] = {"prometheus": PrometheusConfig, "loki": LokiConfig,
                                     "elasticsearch": ElasticsearchConfig, "kubernetes": KubernetesConfig}
CLIENTS = {"prometheus": prometheus, "loki": loki, "elasticsearch": elasticsearch, "kubernetes": kubernetes}


def validate_config(kind: str, config: dict, has_secret: bool) -> dict:
    """Checked and normalised config; raises ConnectorError with a readable reason."""
    try:
        cfg = CONFIGS[kind](**config).model_dump(exclude_none=True)
    except ValidationError as exc:
        raise ConnectorError("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from exc
    if has_secret and cfg["url"].startswith("http://") and not get_settings().allow_private_integration_urls:
        raise ConnectorError("url: use https when a credential is set, otherwise it is sent unencrypted")
    return cfg


# ---------------- applying results ----------------
def _service(db: Session, proj: Project, name: str, source: str) -> Service | None:
    """The project's service with this name; None if a simulated one has it, so real data never mixes with the demo."""
    svc = get_or_create_service(db, proj, name[:MAX_NAME])
    if svc.is_simulated:
        return None
    if "data_source" not in (svc.config or {}):
        svc.config = {**(svc.config or {}), "data_source": source}
    return svc


def _store_logs(db: Session, proj: Project, source: str, lines: list[dict]) -> set[str]:
    skipped = set()
    for x in lines:
        svc = _service(db, proj, x["service"], source)
        if svc is None:
            skipped.add(x["service"])
            continue
        db.add(LogRecord(service_id=svc.id, timestamp=x["timestamp"], level=x["level"], message=x["message"][:4000],
                         attributes=x["attributes"], is_simulated=False))
    return skipped


def _open_for_problems(db: Session, svc: Service, before: dict, problems: list[dict], now: datetime) -> int | None:
    """Open (or join) an incident when a workload shows a kind of problem it did not show at the previous poll."""
    known = {p["reason"] for p in before.get("problems") or []}
    new = [p for p in problems if p["reason"] not in known]
    if not new:
        return None
    since = [datetime.fromisoformat(p["since"]) for p in new if p.get("since")]
    db.add(Anomaly(service_id=svc.id, timestamp=min([*since, now]), score=1.0, is_anomaly=True,
                   category="kubernetes_workload", contributing_features={}, detector="kubernetes_state",
                   model_version="reported by the cluster"))
    db.flush()
    opened = incident_service.open_or_attach(db, svc)
    if opened:
        inc = db.get(Incident, opened)
        inc.title = f"{new[0]['reason']} on {svc.display_name}"
        inc.description = "; ".join(f"{p['reason']} on {p['object']}: {p['message']}" for p in new[:3])
    return opened


def forget_workloads(db: Session, integration: Integration, keep: set[str] = frozenset()) -> None:
    """Drop the Kubernetes state of workloads this integration no longer reports."""
    for svc in db.scalars(select(Service).where(Service.project_id == integration.project_id)):
        if ((svc.config or {}).get("kubernetes") or {}).get("integration_id") == integration.id and svc.name not in keep:
            svc.config = {k: v for k, v in svc.config.items() if k != "kubernetes"}
            svc.status = "healthy"


def _apply_kubernetes(db: Session, item: Integration, proj: Project, result: dict) -> tuple[set[str], list[int]]:
    skipped = _store_logs(db, proj, "kubernetes", result["events"])
    opened = []
    # Every workload is stored before any incident opens, so its neighbours are current when it is investigated.
    pending = []
    for w in result["workloads"]:
        svc = _service(db, proj, w["name"], "kubernetes")
        if svc is None:
            skipped.add(w["name"])
            continue
        now = datetime.fromisoformat(w["observed_at"])
        before = (svc.config or {}).get("kubernetes") or {}
        svc.version, svc.replicas, svc.dependencies = w["version"][:32], w["desired"], w["dependencies"]
        svc.config = {"runtime": "Kubernetes", **svc.config, "kubernetes": {
            "integration_id": item.id, **{k: w[k] for k in ("namespace", "kind", "ready", "desired", "restarts", "image",
                                                            "observed_at", "problems")}}}
        rel = w["release"]
        active = list(db.scalars(select(Deployment).where(Deployment.service_id == svc.id, Deployment.status == "active")))
        if rel and rel["version"][:64] not in [d.version for d in active]:  # already known if the connector was re-added
            for d in active:
                d.status = "superseded"
            db.add(Deployment(organization_id=proj.organization_id, project_id=proj.id, service_id=svc.id,
                              version=rel["version"][:64], previous_version=(rel["previous_version"] or "")[:64] or None,
                              environment=proj.environment, deployed_at=rel["at"], deployed_by="kubernetes",
                              change_summary=rel["summary"][:2000], status="active", is_simulated=False))
        if w["cpu"] is not None or w["memory"] is not None:
            _, inc = record_metrics(db, svc, now, {"cpu": w["cpu"], "memory": w["memory"]})
            opened += [inc] if inc else []
        else:
            svc.status = "healthy"
        if w["problems"] or w["ready"] < w["desired"]:
            svc.status = "degraded" if w["ready"] else "down"
        pending.append((svc, before, w["problems"], now))
    db.flush()
    for svc, before, problems, now in pending:
        inc = _open_for_problems(db, svc, before, problems, now)
        opened += [inc] if inc else []
    forget_workloads(db, item, {w["name"][:MAX_NAME] for w in result["workloads"]})
    return skipped, opened


# ---------------- polling ----------------
_in_flight: set[int] = set()
_lock = threading.Lock()


def poll(integration_id: int, transport=None) -> dict:
    """Fetch once from one integration and store the result. Never raises for a problem with the remote side."""
    with _lock:
        if integration_id in _in_flight:
            return {"ok": True, "message": "A poll is already running", "opened": []}
        _in_flight.add(integration_id)
    try:
        return _poll(integration_id, transport)
    finally:
        with _lock:
            _in_flight.discard(integration_id)


def _poll(integration_id: int, transport) -> dict:
    # The network request happens outside any transaction, so a slow endpoint cannot hold database locks.
    with session_scope() as db:
        item = db.get(Integration, integration_id)
        kind, name, config, state, sealed = item.kind, item.name, item.config or {}, item.state or {}, item.secret_encrypted
    client = CLIENTS[kind]
    result, message = None, ""
    try:
        cfg = validate_config(kind, config, bool(sealed))
        with Connector(cfg, decrypt(sealed) if sealed else None, transport) as c:
            message = client.check(c, cfg)
            result = client.fetch(c, cfg) if kind == "prometheus" else client.fetch(c, cfg, state)
    except (ConnectorError, SecretUnreadable) as exc:
        message = str(exc)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        log.exception("connector %s returned an unexpected response", integration_id)
        message = f"Unexpected response from {kind} ({type(exc).__name__}); is this the right URL?"

    now, opened = datetime.now(timezone.utc), []
    with session_scope() as db:
        item = db.get(Integration, integration_id)
        if item is None:  # deleted while we were fetching
            return {"ok": False, "message": "Integration was deleted", "opened": []}
        item.last_checked_at = now
        if result is None:
            item.last_status, item.last_error = "error", message
            return {"ok": False, "message": message, "opened": []}
        proj = db.get(Project, item.project_id)
        if kind == "prometheus":
            target = cfg.get("service") or name
            svc = _service(db, proj, target, kind)
            skipped = set() if svc else {target}
            if svc:
                # Prometheus queries are free-form; values outside the percentage range are clamped, not trusted
                raw = {f: v if v is None else max(0.0, min(v, 100.0) if f in ("cpu", "memory", "disk", "error_rate") else v)
                       for f, v in result.items() if f in RAW_FEATURES}
                inc = record_metrics(db, svc, now, raw)[1]
                opened = [inc] if inc else []
        elif kind == "kubernetes":
            skipped, opened = _apply_kubernetes(db, item, proj, result[0])
            item.state = result[1]
        else:
            skipped = _store_logs(db, proj, kind, result[0])
            item.state = result[1]
        item.last_status = "connected"
        item.last_error = f"Ignored (a simulated service has the same name): {', '.join(sorted(skipped))}" if skipped else None
    from app.services.monitoring_engine import monitoring_engine

    for inc_id in opened:
        monitoring_engine.dispatch_investigation(inc_id)
    return {"ok": True, "message": message, "opened": opened}


class ConnectorPoller:
    """Polls each enabled integration at its own interval, separately from the monitoring tick."""

    def __init__(self):
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="connectors")
        self.task: asyncio.Task | None = None

    @staticmethod
    def due(now: datetime) -> list[int]:
        with session_scope() as db:
            items = db.scalars(select(Integration).where(Integration.enabled.is_(True), Integration.kind.in_(CLIENTS)))
            out = []
            for i in items:
                last = i.last_checked_at
                last = last.replace(tzinfo=timezone.utc) if last and last.tzinfo is None else last
                if last is None or now - last >= timedelta(seconds=i.poll_interval_seconds):
                    out.append(i.id)
            return out

    @staticmethod
    def _safe_poll(integration_id: int) -> None:
        try:
            poll(integration_id)
        except Exception:
            log.exception("connector %s: storing results failed", integration_id)

    async def _loop(self) -> None:
        while True:
            try:
                for i in await asyncio.to_thread(self.due, datetime.now(timezone.utc)):
                    if i not in _in_flight:
                        self.executor.submit(self._safe_poll, i)
            except Exception:
                log.exception("connector scheduling failed")
            await asyncio.sleep(CHECK_EVERY_S)

    def start(self) -> None:
        self.task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None


connector_poller = ConnectorPoller()
