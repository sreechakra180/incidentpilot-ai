"""Recovery verification: compares telemetry before vs after an executed action and re-runs
the anomaly model on post-action samples. Physical incidents are also checked against the assets'
expected ranges (simulated rack telemetry) and for new physical anomalies. Uses only stored measurements."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import (
    Anomaly,
    Incident,
    MetricSample,
    PhysicalAnomaly,
    PhysicalAsset,
    PhysicalTelemetry,
    RecoveryVerification,
    RemediationAction,
    Service,
    utcnow,
)
from app.database.session import session_scope
from app.ml.feature_engineering import RAW_FEATURES
from app.services import connector_service
from app.services.audit_service import audit
from app.services.incident_service import refresh_open_gauge
from app.services.registry import model_for, model_registry


def _wait_for_samples(count_stmt, n: int) -> None:
    """Wait until `count_stmt` (a select of ids) returns at least n rows, ticking directly if the loop is off."""
    from app.services.monitoring_engine import monitoring_engine

    s = get_settings()
    deadline = time.monotonic() + s.tick_seconds * (n + 4)
    while True:
        with session_scope() as db:
            count = len(list(db.scalars(count_stmt)))
        if count >= n or time.monotonic() > deadline:
            return
        if monitoring_engine.running:
            time.sleep(min(1.0, s.tick_seconds))
        else:
            monitoring_engine.tick()  # loop disabled (tests / manual mode): collect directly


def _means(samples: list[MetricSample]) -> dict:
    out = {}
    for f in RAW_FEATURES:
        vals = [getattr(s, f) for s in samples if getattr(s, f) is not None]
        if vals:
            out[f] = round(sum(vals) / len(vals), 3)
    return out


def verify(incident_id: int, action_id: int | None = None, actor: str = "verification_agent", wait: bool = True) -> dict:
    s = get_settings()
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        if not inc:
            raise ValueError("incident not found")
        action = db.get(RemediationAction, action_id) if action_id else db.scalar(
            select(RemediationAction).where(RemediationAction.incident_id == incident_id,
                                            RemediationAction.executed_at.is_not(None))
            .order_by(RemediationAction.executed_at.desc()))
        pivot = action.executed_at if action and action.executed_at else utcnow()
        svc_ids = {inc.service_id} | {a.service_id for a in inc.anomalies}
        if action:
            tgt = db.scalar(select(Service).where(
                Service.project_id == inc.project_id,
                Service.name == action.target_service,
            ))
            if tgt:
                svc_ids.add(tgt.id)
        # Physical incident: check the affected assets, and the software services they host.
        asset_ids = set(db.scalars(select(PhysicalAnomaly.asset_id).where(PhysicalAnomaly.incident_id == incident_id)))
        for a in db.scalars(select(PhysicalAsset).where(PhysicalAsset.id.in_(asset_ids))):
            svc_ids |= set(db.scalars(select(Service.id).where(Service.name.in_(a.hosted_services or []))))
        svc_ids -= set(db.scalars(select(Service.id).where(Service.id.in_(svc_ids), Service.kind == "facility")))
        action_ref = action.id if action else None
        workloads = {s.id: (s.config or {}).get("kubernetes") for s in db.scalars(select(Service).where(Service.id.in_(svc_ids)))}
    if wait:
        clusters = {k["integration_id"] for k in workloads.values() if k}
        for integration_id in clusters:  # ask the cluster now instead of waiting for the next poll
            connector_service.poll(integration_id)
        if svc_ids and not clusters:
            sid = next(iter(svc_ids))
            _wait_for_samples(select(MetricSample.id).where(MetricSample.service_id == sid, MetricSample.timestamp > pivot),
                              s.verification_ticks)
        if asset_ids:
            _wait_for_samples(select(PhysicalTelemetry.id).where(PhysicalTelemetry.asset_id == next(iter(asset_ids)),
                                                                 PhysicalTelemetry.timestamp > pivot), s.verification_ticks)

    checks, before_all, after_all = [], {}, {}
    pivot_utc = pivot if pivot.tzinfo else pivot.replace(tzinfo=timezone.utc)
    rates_before, rates_after = [], []
    with session_scope() as db:
        for sid in svc_ids:
            svc = db.get(Service, sid)
            before = list(db.scalars(select(MetricSample).where(MetricSample.service_id == sid, MetricSample.timestamp < pivot,
                                                                MetricSample.timestamp >= pivot - timedelta(minutes=5))
                                     .order_by(MetricSample.timestamp.desc()).limit(6)))
            after = list(db.scalars(select(MetricSample).where(MetricSample.service_id == sid, MetricSample.timestamp > pivot)
                                    .order_by(MetricSample.timestamp).limit(12)))
            before_all[svc.name], after_all[svc.name] = _means(before), _means(after)
            anom_before = len(list(db.scalars(select(Anomaly.id).where(Anomaly.metric_sample_id.in_([b.id for b in before])))))
            rb = anom_before / len(before) if before else None
            model = model_for(svc)
            if model is None:
                hist = list(db.scalars(select(MetricSample).where(MetricSample.service_id == svc.id)
                                       .order_by(MetricSample.timestamp.desc()).limit(200)))
                if len(hist) >= 30:
                    key = f"{svc.project_id}:{svc.name}" if svc.project_id else svc.name
                    model = model_registry.train(
                        key,
                        [{f: (getattr(r, f) if getattr(r, f) is not None else 0.0) for f in RAW_FEATURES} for r in hist],
                        [r.timestamp for r in hist],
                        "historical",
                    )
            ra = None
            if after and model:
                dets = model.score_batch(
                    [{f: (getattr(a, f) if getattr(a, f) is not None else 0.0) for f in RAW_FEATURES} for a in after],
                    [a.timestamp for a in after],
                )
                ra = sum(d.is_anomaly for d in dets) / len(dets)
            if rb is not None:
                rates_before.append(rb)
            if ra is not None:
                rates_after.append(ra)
            k8s = (svc.config or {}).get("kubernetes")
            if k8s:
                fresh = datetime.fromisoformat(k8s["observed_at"]) > pivot_utc
                problems = ", ".join(sorted({p["reason"] for p in k8s["problems"]}))
                checks.append({"check": f"Kubernetes {k8s['kind']} {svc.name} has all pods ready", "after": k8s["ready"],
                               "limit": k8s["desired"], "passed": fresh and k8s["ready"] >= k8s["desired"] and not problems,
                               "detail": problems or ("read from the cluster" if fresh else "the cluster could not be read again")})
            if ra is None and k8s:
                continue  # no metrics or no trained model: the cluster's own state is the evidence
            ok = ra is not None and ra <= 0.25
            checks.append({"check": f"anomaly rate on {svc.name}", "before": rb, "after": ra, "passed": ok,
                           "detail": "post-action samples re-scored by the anomaly model" if after else "no post-action samples yet"})
            if model and after:
                base = model.summary()["baseline"]
                for f in ("error_rate", "latency_ms"):
                    if f in after_all[svc.name]:
                        limit = base[f]["mean"] + 3 * base[f]["std"]
                        checks.append({"check": f"{f} on {svc.name} within baseline + 3σ", "before": before_all[svc.name].get(f),
                                       "after": after_all[svc.name][f], "limit": round(limit, 3),
                                       "passed": after_all[svc.name][f] <= limit})
        for asset in db.scalars(select(PhysicalAsset).where(PhysicalAsset.id.in_(asset_ids))):
            after = list(db.scalars(select(PhysicalTelemetry).where(PhysicalTelemetry.asset_id == asset.id,
                                                                    PhysicalTelemetry.timestamp > pivot)
                                    .order_by(PhysicalTelemetry.timestamp).limit(12)))
            before = db.scalar(select(PhysicalTelemetry).where(PhysicalTelemetry.asset_id == asset.id,
                                                               PhysicalTelemetry.timestamp < pivot)
                               .order_by(PhysicalTelemetry.timestamp.desc()).limit(1))
            for metric, (lo, hi) in (asset.thresholds or {}).items():
                vals = [getattr(t, metric) for t in after if getattr(t, metric) is not None]
                ok = bool(vals) and all((lo is None or v >= lo) and (hi is None or v <= hi) for v in vals)
                checks.append({"check": f"{metric} on {asset.name} within expected range (simulated telemetry)",
                               "before": getattr(before, metric, None), "after": round(sum(vals) / len(vals), 2) if vals else None,
                               "limit": [lo, hi], "passed": ok,
                               "detail": f"{len(vals)} post-action samples" if vals else "no post-action samples yet"})
        if asset_ids:
            new = len(list(db.scalars(select(PhysicalAnomaly.id).where(PhysicalAnomaly.asset_id.in_(asset_ids),
                                                                       PhysicalAnomaly.timestamp > pivot))))
            checks.append({"check": "no new physical anomalies on affected assets after the action", "after": new,
                           "passed": new == 0})
        recovered = bool(checks) and all(c["passed"] for c in checks)
        inc = db.get(Incident, incident_id)
        primary = db.get(Service, inc.service_id)
        rec = RecoveryVerification(
            incident_id=incident_id, action_id=action_ref, before_metrics=before_all, after_metrics=after_all,
            anomaly_rate_before=round(sum(rates_before) / len(rates_before), 3) if rates_before else None,
            anomaly_rate_after=round(sum(rates_after) / len(rates_after), 3) if rates_after else None,
            service_status=primary.status, recovered=recovered, checks=checks,
            details="All recovery checks passed." if recovered else
                    "Recovery not confirmed: " + "; ".join(c["check"] for c in checks if not c["passed"]))
        db.add(rec)
        if recovered:
            inc.status, inc.resolved_at, inc.current_stage = "resolved", utcnow(), "resolved"
        else:
            pending = [a for a in inc.actions if a.status == "proposed"]
            inc.status = "awaiting_approval" if pending else "remediation_failed"
            inc.current_stage = "verification_failed"
        inc.stage_log = [*(inc.stage_log or []), {"stage": inc.current_stage, "agent": actor,
                                                  "message": rec.details, "at": utcnow().isoformat()}]
        audit(db, actor, "recovery.verified" if recovered else "recovery.not_confirmed", "incident", inc.key,
              incident_id=incident_id, checks=len(checks))
        refresh_open_gauge(db)
        db.flush()
        return {"verification_id": rec.id, "recovered": recovered, "checks": checks, "details": rec.details}
