"""AGENT 2 — Investigation agent: collects metrics, logs, deployments, Kubernetes state and configuration
for the affected service and its dependency neighbourhood. Everything it outputs exists in the database.

It measures rather than matches: each metric is compared before and after the incident started, and each
log template is compared with how often it appeared beforehand, so failures nobody has described yet
still produce evidence.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.agents.common import record_evidence, set_stage
from app.agents.state import InvestigationState
from app.database.models import Deployment, Incident, LogRecord, MetricSample, Service
from app.database.session import session_scope
from app.ml.feature_engineering import RAW_FEATURES
from app.ml.root_cause import CHANGE_THRESHOLD, MIN_BASELINE, MetricChange, detect_change
from app.services.registry import model_for

AGENT = "investigation_agent"
METRIC_BASELINE = timedelta(minutes=30)
INCIDENT_WINDOW = timedelta(minutes=10)  # later samples may already show recovery
LOG_BASELINE = timedelta(minutes=15)
ONSET_SLACK = timedelta(seconds=30)  # a fault can log before it is detectable in the metrics
DEPLOY_LOOKBACK = timedelta(hours=2)
SURGE_RATIO = 3.0
MAX_LOG_GROUPS = 12
LEVEL_RANK = {"FATAL": 3, "CRITICAL": 3, "ERROR": 2, "WARN": 1, "WARNING": 1}

_VARIABLE = re.compile(r"""'[^']*'|"[^"]*"|\b[0-9a-f]{8}-[0-9a-f-]{27}\b|\b0x[0-9a-f]+\b|\b[0-9a-f]{12,}\b|\d+(?:\.\d+)*""", re.I)


def log_template(message: str) -> str:
    """Message with its variable parts masked, so repeats of one event group together."""
    return _VARIABLE.sub("<*>", message.splitlines()[0] if message else "")[:300]


def _utc(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)  # SQLite drops the timezone


def release_period(released: list[datetime], onset: datetime) -> tuple[datetime, datetime]:
    """(start of the baseline, moment that separates before from after) for one service; `released` newest first."""
    start = onset - METRIC_BASELINE
    recent = next((i for i, at in enumerate(released) if onset - INCIDENT_WINDOW <= at <= onset), None)
    if recent is None or recent + 1 == len(released):  # nothing released shortly before, or no earlier release to compare with
        return start, onset
    return max(start, released[recent + 1]), released[recent]


def metric_changes(samples: list[MetricSample], onset: datetime, baseline: dict | None) -> dict[str, MetricChange]:
    """Measured shift per feature. With too little pre-incident history, fall back to the model's baseline."""
    ts = [_utc(s.timestamp).timestamp() for s in samples]
    start = onset.timestamp()
    out = {}
    for f in RAW_FEATURES:
        vals = [getattr(s, f) for s in samples]
        before = [v for t, v in zip(ts, vals) if v is not None and t < start]
        after = [v for t, v in zip(ts, vals) if v is not None and t >= start]
        if len(before) >= MIN_BASELINE:
            change = detect_change(f, ts, [float("nan") if v is None else v for v in vals], start)
        elif baseline and after:
            cur = sum(after) / len(after)
            z = (cur - baseline[f]["mean"]) / baseline[f]["std"]
            change = MetricChange(f, round(abs(z), 2), "up" if z > 0 else "down", baseline[f]["mean"], round(cur, 4),
                                  start) if abs(z) >= CHANGE_THRESHOLD else None
        else:
            change = None
        if change:
            out[f] = change
    return out


def log_groups(logs: list[LogRecord], names: dict[int, str], onset: datetime) -> list[dict]:
    """Group warnings/errors by template and compare each group's rate with the time before the incident."""
    split = onset - ONSET_SLACK
    groups: dict[tuple, list[LogRecord]] = defaultdict(list)
    for lg in logs:
        groups[(names[lg.service_id], lg.level, log_template(lg.message))].append(lg)
    last = max((_utc(lg.timestamp) for lg in logs), default=onset)
    incident_s = max(30.0, (last - split).total_seconds())
    baseline_s = (LOG_BASELINE - ONSET_SLACK).total_seconds()
    out = []
    for (svc, level, template), items in groups.items():
        during = [i for i in items if _utc(i.timestamp) >= split]
        if not during:
            continue
        before = len(items) - len(during)
        ratio = (len(during) / incident_s) / (before / baseline_s) if before else None
        novelty = "new" if before == 0 else "surging" if ratio >= SURGE_RATIO else "ongoing"
        out.append({
            "service": svc, "level": level, "template": template, "items": during, "before": before, "novelty": novelty,
            "mentions": [n for n in names.values() if n != svc and re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", during[-1].message)],
        })
    out.sort(key=lambda g: (g["novelty"] == "ongoing", -LEVEL_RANK.get(g["level"], 0), -len(g["items"])))
    return out[:MAX_LOG_GROUPS]


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "investigation", 25, "Collecting logs, metrics, deployments, Kubernetes state and config", AGENT)
    evidence: list[dict] = []
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        onset = _utc(inc.detected_at)
        services = {s.name: s for s in db.scalars(select(Service).where(
            Service.project_id == inc.project_id, Service.name.in_(state["scope_services"])))}
        names = {s.id: n for n, s in services.items()}

        deploys = list(db.scalars(select(Deployment).where(Deployment.service_id.in_(names),
                                                           Deployment.deployed_at >= onset - DEPLOY_LOOKBACK)
                                  .order_by(Deployment.deployed_at.desc())))
        # A crash is the end of a failure, not its start: when a service was released shortly before, compare
        # it with its previous release, so a slow leak is not mistaken for its normal level.
        periods = {sid: release_period([_utc(d.deployed_at) for d in deploys if d.service_id == sid], onset) for sid in names}

        # ---- metrics: before vs after the incident started ----
        metric_items = []
        for name, svc in services.items():
            since, split = periods[svc.id]
            samples = list(db.scalars(select(MetricSample).where(
                MetricSample.service_id == svc.id, MetricSample.timestamp >= since,
                MetricSample.timestamp <= onset + INCIDENT_WINDOW).order_by(MetricSample.timestamp)))
            if not samples:
                continue
            model = model_for(svc)
            changes = metric_changes(samples, split, model.summary()["baseline"] if model else None)
            if changes or name == state["service"]:
                metric_items.append((name, samples[-1].timestamp, changes, samples[-1].is_simulated))

        # ---- logs: warnings/errors, new or surging templates first ----
        logs = list(db.scalars(select(LogRecord).where(
            LogRecord.service_id.in_(names), LogRecord.timestamp >= onset - LOG_BASELINE,
            LogRecord.timestamp <= onset + INCIDENT_WINDOW, LogRecord.level.in_(tuple(LEVEL_RANK)))
            .order_by(LogRecord.timestamp)))
        groups = log_groups(logs, names, onset)

        deploy_items = [(names[d.service_id], d.version, d.previous_version, _utc(d.deployed_at), d.change_summary, d.status,
                         d.deployed_by, d.id) for d in deploys]
        configs = [(n, dict(s.config or {}), s.version, s.replicas, list(s.dependencies or [])) for n, s in services.items()]

    for name, ts, changes, simulated in metric_items:
        content = "; ".join(
            f"{f}: {c.baseline:g} → {c.current:g} ({c.direction}, {c.score:g}× normal spread, from "
            f"{datetime.fromtimestamp(c.onset, tz=timezone.utc):%H:%M:%S} UTC)"
            for f, c in sorted(changes.items(), key=lambda kv: -kv[1].score)) \
            or "No metric shifted significantly when the incident started."
        evidence.append(record_evidence(incident_id, "confirmed_evidence", "metric", f"metrics:{name}",
                                        f"Metric change on {name}", content,
                                        data={"changes": {f: c.as_dict() for f, c in changes.items()},
                                              "elevated": [f for f, c in changes.items() if c.direction == "up"],
                                              "simulated": simulated},
                                        observed_at=ts, service=name).model_dump())
    for g in groups:
        items = g["items"]
        evidence.append(record_evidence(
            incident_id, "confirmed_evidence", "log", f"logs:{g['service']}",
            f"{g['level']} x{len(items)} on {g['service']} ({g['novelty']})", items[-1].message,
            data={"level": g["level"], "count": len(items), "count_before": g["before"], "novelty": g["novelty"],
                  "template": g["template"], "mentions": g["mentions"], "first_seen": items[0].timestamp.isoformat(),
                  "last_seen": items[-1].timestamp.isoformat(), "log_ids": [i.id for i in items[:20]],
                  "source": (items[-1].attributes or {}).get("source"), "simulated": items[0].is_simulated},
            observed_at=items[-1].timestamp, service=g["service"]).model_dump())
    for svc, version, prev, at, summary, status, by, dep_id in deploy_items:
        evidence.append(record_evidence(
            incident_id, "confirmed_evidence", "deployment", f"deployments:{svc}",
            f"Deployment {svc} {prev} -> {version}", f"{summary} (by {by}, status {status})",
            data={"version": version, "previous_version": prev, "deployed_at": at.isoformat(), "deployment_id": dep_id,
                  "status": status}, observed_at=at, service=svc).model_dump())
    k8s_count = 0
    for name, cfg, version, replicas, deps in configs:
        k8s = cfg.pop("kubernetes", None)
        if k8s:
            k8s_count += 1
            problems = "; ".join(f"{p['reason']} on {p['object']}: {p['message']}" for p in k8s["problems"]) or "no problem reported"
            evidence.append(record_evidence(
                incident_id, "confirmed_evidence", "kubernetes", f"kubernetes:{k8s['namespace']}/{name}",
                f"Kubernetes {k8s['kind']} {name}: {k8s['ready']}/{k8s['desired']} ready",
                f"{problems}. Restarts: {k8s['restarts']}. Image: {k8s['image']}.", data=k8s, service=name,
                observed_at=datetime.fromisoformat(k8s["observed_at"])).model_dump())
        evidence.append(record_evidence(
            incident_id, "confirmed_evidence", "config", f"config:{name}", f"Configuration of {name}",
            ", ".join(f"{k}={v}" for k, v in cfg.items()) + f", version={version}, replicas={replicas}",
            data={"config": cfg, "version": version, "replicas": replicas, "dependencies": deps}, service=name).model_dump())

    note = (f"Investigation agent recorded {len(metric_items)} metric, {len(groups)} log-group, {len(deploy_items)} deployment, "
            f"{k8s_count} Kubernetes and {len(configs)} config evidence records.")
    return {"evidence": [*state.get("evidence", []), *evidence], "notes": [note]}
