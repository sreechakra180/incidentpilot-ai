"""Physical infrastructure telemetry collection + anomaly detection + incident creation.

Telemetry source today: the clearly-labelled simulated generator (no real rack sensors attached).
Detection combines the existing Isolation Forest infrastructure (one model per asset, trained
on simulated normal data) with configurable expected-range rules.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import Incident, LogRecord, PhysicalAnomaly, PhysicalAsset, PhysicalTelemetry, Service
from app.database.session import session_scope
from app.monitoring.metrics_collector import SERVICE_METRIC
from app.monitoring.physical_simulator import ASSETS, FEATURES, OVERHEAT_EFFECTS, PhysicalSimulator
from app.services import incident_service
from app.services.audit_service import audit
from app.services.registry import simulator as software_sim

log = get_logger(__name__)
FACILITY_SERVICE = "dc1-facility"


def thresholds() -> dict:
    s = get_settings()
    return {"temperature": [s.rack_temp_min_c, s.rack_temp_max_c], "humidity": [s.humidity_min_pct, s.humidity_max_pct],
            "vibration": [None, s.vibration_max_mm_s]}


class PhysicalCollector:
    def __init__(self):
        self.sim = PhysicalSimulator()
        self.models: dict[str, tuple[IsolationForest, float, np.ndarray, np.ndarray]] = {}

    # ---------------- setup ----------------
    def bootstrap(self) -> None:
        from app.database.models import Organization, Project

        with session_scope() as db:
            org = db.scalar(select(Organization).where(Organization.slug == "demo"))
            proj = db.scalar(select(Project).where(Project.organization_id == org.id, Project.slug == "default")) if org else None
            if not db.scalar(select(Service).where(Service.name == FACILITY_SERVICE)):
                hosted = sorted({s for a in ASSETS.values() for s in a.hosted_services})
                db.add(Service(organization_id=org.id if org else None, project_id=proj.id if proj else None,
                               name=FACILITY_SERVICE, display_name="Data Centre DC1 (physical)", kind="facility",
                               environment="demo", is_simulated=True, version="n/a", replicas=1,
                               config={"runtime": "Data-centre facility", "cooling": "CRAC-01, CRAC-02"},
                               dependencies=hosted))
            existing = {a.asset_key for a in db.scalars(select(PhysicalAsset))}
            for a in ASSETS.values():
                if a.key not in existing:
                    th = thresholds() if a.kind == "server_rack" else {"vibration": [None, get_settings().vibration_max_mm_s]}
                    db.add(PhysicalAsset(asset_key=a.key, name=a.name, kind=a.kind, zone=a.zone, is_simulated=True,
                                         thresholds=th, hosted_services=a.hosted_services))
        for key, a in ASSETS.items():
            self._train(key, a)

    def _train(self, key: str, a) -> None:
        rng = random.Random(11)
        X = np.array([[self.sim.sample(a, None, 0, rng)[f] for f in FEATURES] for _ in range(600)])
        mean, std = X.mean(axis=0), np.maximum(X.std(axis=0), [0.3, 1.0, 0.1])
        model = IsolationForest(n_estimators=150, random_state=42).fit((X - mean) / std)
        thr = float(np.quantile(-model.score_samples((X - mean) / std), 0.995) + 0.02)
        self.models[key] = (model, thr, mean, std)

    # ---------------- scenario control ----------------
    def inject(self) -> None:
        self.sim.inject_overheat()
        software_sim.inject("rack_thermal_throttling")

    def restore(self) -> bool:
        software_sim.clear("rack_thermal_throttling")
        return self.sim.restore_cooling()

    # ---------------- detection ----------------
    def detect(self, key: str, sample: dict, th: dict) -> list[dict]:
        model, thr, mean, std = self.models[key]
        x = (np.array([[sample[f] for f in FEATURES]]) - mean) / std
        score = float(-model.score_samples(x)[0])
        out = []
        for f, (lo, hi) in th.items():
            v = sample.get(f)
            if v is None:
                continue
            if (lo is not None and v < lo) or (hi is not None and v > hi):
                bound = hi if hi is not None and v > hi else lo
                excess = abs(v - bound)
                sev = "critical" if f == "temperature" and excess >= 15 else "high" if excess >= 5 or f == "temperature" else "medium"
                out.append({"metric": f, "observed": v, "min": lo, "max": hi, "severity": sev, "score": score,
                            "detector": "range_rule+isolation_forest" if score > thr else "range_rule"})
        if not out and score > thr:
            z = dict(zip(FEATURES, ((x[0]) if x.ndim == 2 else x).round(2)))
            f = max(z, key=lambda k: abs(z[k]))
            out.append({"metric": f, "observed": sample[f], "min": None, "max": None, "severity": "low", "score": score,
                        "detector": "isolation_forest"})
        return out

    def tick(self, now: datetime) -> list[int]:
        s = get_settings()
        if not s.physical_sim_enabled:
            return []
        opened: list[int] = []
        with session_scope() as db:
            assets = {a.asset_key: a for a in db.scalars(select(PhysicalAsset))}
            facility = db.scalar(select(Service).where(Service.name == FACILITY_SERVICE))
            for key, sample, logs in self.sim.step():
                a = assets.get(key)
                if not a:
                    continue
                t = PhysicalTelemetry(asset_id=a.id, timestamp=now, source="simulated_generator",
                                      temperature=sample.get("temperature"), humidity=sample.get("humidity"),
                                      vibration=sample.get("vibration"), equipment_status=sample.get("equipment_status"),
                                      sensor_connected=sample.get("sensor_connected"), data={"simulated": True})
                db.add(t)
                db.flush()
                for f in FEATURES:
                    SERVICE_METRIC.labels(f"physical:{key}", f, "true").set(sample[f])
                for level, msg in logs:
                    db.add(LogRecord(service_id=facility.id, timestamp=now, level=level, message=msg,
                                     attributes={"asset": key}, is_simulated=True))
                found = self.detect(key, sample, a.thresholds or {})
                for d in found:
                    db.add(PhysicalAnomaly(asset_id=a.id, telemetry_id=t.id, timestamp=now, metric=d["metric"],
                                           observed=d["observed"], expected_min=d["min"], expected_max=d["max"],
                                           severity=d["severity"], score=round(d["score"], 4), detector=d["detector"]))
                a.status = "critical" if any(d["severity"] in ("critical", "high") for d in found) else \
                    "degraded" if found or sample.get("equipment_status") == "degraded" else "healthy"
            db.flush()
            rank = {"healthy": 0, "degraded": 1, "critical": 2}
            worst = max((a.status for a in assets.values()), key=lambda x: rank.get(x, 0), default="healthy")
            facility.status = {"critical": "down", "degraded": "degraded"}.get(worst, "healthy")
            for a in assets.values():
                inc_id = self._maybe_open(db, a, facility, now)
                if inc_id:
                    opened.append(inc_id)
        return opened

    def _maybe_open(self, db, asset: PhysicalAsset, facility: Service, now: datetime) -> int | None:
        s = get_settings()
        recent = list(db.scalars(select(PhysicalTelemetry.id).where(PhysicalTelemetry.asset_id == asset.id)
                                 .order_by(PhysicalTelemetry.timestamp.desc()).limit(s.incident_window)))
        anoms = list(db.scalars(select(PhysicalAnomaly).where(PhysicalAnomaly.telemetry_id.in_(recent))
                                .order_by(PhysicalAnomaly.timestamp)))
        if len({x.telemetry_id for x in anoms}) < s.incident_min_anomalies or asset.kind != "server_rack":
            return None
        open_inc = db.scalar(select(Incident).where(Incident.service_id == facility.id,
                                                    Incident.status.in_(incident_service.OPEN_STATUSES)))
        unlinked = [x for x in anoms if x.incident_id is None]
        if open_inc:
            for x in unlinked:
                x.incident_id = open_inc.id
            return None
        worst = max(anoms, key=lambda x: (x.metric == "temperature", x.observed or 0))
        sev = "high" if worst.severity in ("high", "medium") else worst.severity
        rng = f"{worst.expected_min:g}–{worst.expected_max:g}" if worst.expected_min is not None else f"≤{worst.expected_max:g}"
        unit = {"temperature": "°C", "humidity": "%", "vibration": " mm/s"}[worst.metric]
        inc = incident_service.create_incident(
            db, facility,
            title=f"PHYSICAL INFRASTRUCTURE ANOMALY: {asset.name} {worst.metric} {worst.observed:.1f}{unit}",
            description=(f"Asset: {asset.name}. Observed {worst.metric}: {worst.observed:.1f}{unit}. Expected range: {rng}{unit} "
                         f"(configurable demo threshold, not a universal safety standard). Severity: {sev}. "
                         f"Status: investigation required. Source: SIMULATED environmental telemetry."),
            severity=sev, category="physical_temperature" if worst.metric == "temperature" else "physical_environment",
            detected_at=anoms[0].timestamp, actor="physical_monitoring", is_simulated=True)
        for x in anoms:
            x.incident_id = inc.id
        audit(db, "physical_monitoring", "physical_anomaly.incident", "physical_asset", asset.asset_key, incident_id=inc.id)
        return inc.id


physical_collector = PhysicalCollector()


def asset_window(db, asset_id: int, minutes: int = 15) -> list[PhysicalTelemetry]:
    since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return list(db.scalars(select(PhysicalTelemetry).where(PhysicalTelemetry.asset_id == asset_id,
                                                           PhysicalTelemetry.timestamp >= since)
                           .order_by(PhysicalTelemetry.timestamp)))


__all__ = ["physical_collector", "FACILITY_SERVICE", "OVERHEAT_EFFECTS", "thresholds", "asset_window"]
