"""AGENT 2 — Investigation agent: collects logs, metrics, deployments and configuration for the
affected service and its dependency neighbourhood. Everything it outputs exists in the database."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select

from app.agents.common import record_evidence, set_stage
from app.agents.state import InvestigationState
from app.database.models import Deployment, Incident, LogRecord, MetricSample, Service
from app.database.session import session_scope
from app.ml.feature_engineering import RAW_FEATURES
from app.services.registry import model_registry

AGENT = "investigation_agent"
LOOKBACK = timedelta(minutes=15)
DEPLOY_LOOKBACK = timedelta(hours=2)


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "investigation", 25, "Collecting logs, metrics, deployments and config", AGENT)
    evidence: list[dict] = []
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        since = inc.detected_at - LOOKBACK
        services = {s.name: s for s in db.scalars(select(Service).where(Service.name.in_(state["scope_services"])))}
        ids = {s.id: n for n, s in services.items()}

        # ---- metrics: recent window vs the model's learned baseline ----
        metric_items = []
        for name, svc in services.items():
            samples = list(db.scalars(select(MetricSample).where(MetricSample.service_id == svc.id)
                                      .order_by(MetricSample.timestamp.desc()).limit(10)))
            model = model_registry.get(name)
            if not samples or not model:
                continue
            base = model.summary()["baseline"]
            stats, elevated = {}, {}
            for f in RAW_FEATURES:
                vals = [getattr(s, f) for s in samples if getattr(s, f) is not None]
                if not vals:
                    continue
                cur = sum(vals) / len(vals)
                z = (cur - base[f]["mean"]) / base[f]["std"]
                stats[f] = {"current_avg": round(cur, 2), "baseline_mean": base[f]["mean"], "z": round(z, 2)}
                if abs(z) >= 3:
                    elevated[f] = stats[f]
            if elevated or name == state["service"]:
                metric_items.append((name, samples[0].timestamp, stats, elevated, samples[0].is_simulated))

        # ---- logs: warnings/errors grouped by message ----
        logs = list(db.scalars(select(LogRecord).where(LogRecord.service_id.in_(ids), LogRecord.timestamp >= since,
                                                       LogRecord.level.in_(("WARN", "ERROR", "FATAL", "CRITICAL")))
                               .order_by(LogRecord.timestamp)))
        groups: dict[tuple, list[LogRecord]] = defaultdict(list)
        for lg in logs:
            groups[(ids[lg.service_id], lg.level, lg.message)].append(lg)
        top_groups = sorted(groups.items(), key=lambda kv: (-{"FATAL": 3, "CRITICAL": 3, "ERROR": 2, "WARN": 1}[kv[0][1]], -len(kv[1])))[:10]

        deploys = list(db.scalars(select(Deployment).where(Deployment.service_id.in_(ids),
                                                           Deployment.deployed_at >= inc.detected_at - DEPLOY_LOOKBACK)
                                  .order_by(Deployment.deployed_at.desc())))
        deploy_items = [(ids[d.service_id], d.version, d.previous_version, d.deployed_at, d.change_summary, d.status,
                         d.deployed_by, d.id) for d in deploys]
        configs = [(n, dict(s.config or {}), s.version, s.replicas) for n, s in services.items()]

    for name, ts, stats, elevated, simulated in metric_items:
        content = "; ".join(f"{f}: {v['current_avg']} vs baseline {v['baseline_mean']} (z={v['z']})" for f, v in elevated.items()) \
            or "No metric deviates more than 3σ from baseline in the last 10 samples."
        evidence.append(record_evidence(incident_id, "confirmed_evidence", "metric", f"metrics:{name}",
                                        f"Metric deviation on {name}", content,
                                        data={"stats": stats, "elevated": list(elevated), "simulated": simulated},
                                        observed_at=ts, service=name).model_dump())
    for (svc, level, msg), items in top_groups:
        evidence.append(record_evidence(
            incident_id, "confirmed_evidence", "log", f"logs:{svc}", f"{level} x{len(items)} on {svc}", msg,
            data={"level": level, "count": len(items), "first_seen": items[0].timestamp.isoformat(),
                  "last_seen": items[-1].timestamp.isoformat(), "log_ids": [i.id for i in items[:20]],
                  "simulated": items[0].is_simulated},
            observed_at=items[-1].timestamp, service=svc).model_dump())
    for svc, version, prev, at, summary, status, by, dep_id in deploy_items:
        evidence.append(record_evidence(
            incident_id, "confirmed_evidence", "deployment", f"deployments:{svc}",
            f"Deployment {svc} {prev} -> {version}", f"{summary} (by {by}, status {status})",
            data={"version": version, "previous_version": prev, "deployed_at": at.isoformat(), "deployment_id": dep_id,
                  "status": status}, observed_at=at, service=svc).model_dump())
    for name, cfg, version, replicas in configs:
        evidence.append(record_evidence(
            incident_id, "confirmed_evidence", "config", f"config:{name}", f"Configuration of {name}",
            ", ".join(f"{k}={v}" for k, v in cfg.items()) + f", version={version}, replicas={replicas}",
            data={"config": cfg, "version": version, "replicas": replicas}, service=name).model_dump())

    note = (f"Investigation agent recorded {len(metric_items)} metric, {len(top_groups)} log-group, "
            f"{len(deploy_items)} deployment and {len(configs)} config evidence records.")
    return {"evidence": [*state.get("evidence", []), *evidence], "notes": [note]}
