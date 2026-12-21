"""Incident lifecycle: creation from anomalies, alert correlation, severity, queries."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Anomaly, Incident, MetricSample, Service
from app.monitoring.metrics_collector import INCIDENTS_TOTAL, OPEN_INCIDENTS
from app.services.audit_service import audit

OPEN_STATUSES = ("open", "investigating", "investigated", "awaiting_approval", "remediating", "verifying", "remediation_failed")
CORRELATION_WINDOW = timedelta(minutes=10)
CATEGORY_TITLES = {
    "database_saturation": "Database connection saturation",
    "latency_degradation": "Latency degradation",
    "error_rate_spike": "Error-rate spike",
    "cpu_saturation": "CPU saturation",
    "memory_pressure": "Memory pressure",
    "disk_pressure": "Disk pressure",
    "network_anomaly": "Network anomaly",
    "kubernetes_workload": "Unhealthy Kubernetes workload",
    "physical_temperature": "Physical infrastructure anomaly: temperature",
    "physical_environment": "Physical infrastructure anomaly",
}


def severity_for(anomalies: list[Anomaly]) -> str:
    worst_err = max((a.contributing_features.get("error_rate", 0) for a in anomalies), default=0)
    worst_lat = max((a.contributing_features.get("latency_ms", 0) for a in anomalies), default=0)
    max_score = max((a.score for a in anomalies), default=0)
    if worst_err >= 20 or worst_lat >= 50:
        return "critical"
    if worst_err >= 6 or worst_lat >= 10 or max_score >= 0.75:
        return "high"
    if max_score >= 0.62:
        return "medium"
    return "low"


def _related(db: Session, svc: Service) -> set[int]:
    ids = {svc.id}
    for s in db.scalars(select(Service).where(Service.project_id == svc.project_id)):
        if s.name in (svc.dependencies or []) or svc.name in (s.dependencies or []):
            ids.add(s.id)
    return ids


def recent_flags(db: Session, service_id: int) -> list[bool]:
    """Whether each sample in the detection window was anomalous, oldest first."""
    ids = _window_ids(db, service_id)
    flagged = set(db.scalars(select(Anomaly.metric_sample_id).where(Anomaly.metric_sample_id.in_(ids))))
    return [i in flagged for i in reversed(ids)]


def _window_ids(db: Session, service_id: int) -> list[int]:
    return list(db.scalars(select(MetricSample.id).where(MetricSample.service_id == service_id)
                           .order_by(MetricSample.timestamp.desc()).limit(get_settings().incident_window)))


def open_or_attach(db: Session, svc: Service) -> int | None:
    """Open a new incident for `svc`, or attach its anomalies to a correlated open incident.
    Returns the id of a NEWLY opened incident (which then needs investigation), else None."""
    unlinked = list(db.scalars(select(Anomaly).where(Anomaly.service_id == svc.id, Anomaly.incident_id.is_(None))
                               .order_by(Anomaly.timestamp)))
    if not unlinked:
        return None
    # An isolated anomaly from earlier is not part of this incident and must not move its start time back.
    window = set(_window_ids(db, svc.id))
    unlinked = [a for a in unlinked if a.metric_sample_id in window or a is unlinked[-1]]
    now = datetime.now(timezone.utc)
    own = db.scalar(select(Incident).where(Incident.service_id == svc.id, Incident.status.in_(OPEN_STATUSES)))
    related = own or db.scalar(select(Incident).where(
        Incident.service_id.in_(_related(db, svc)), Incident.status.in_(OPEN_STATUSES),
        Incident.detected_at >= now - CORRELATION_WINDOW).order_by(Incident.detected_at))
    if related:
        for a in unlinked:
            a.incident_id = related.id
        return None
    cats = [a.category for a in unlinked]
    category = max(set(cats), key=cats.count)
    inc = create_incident(
        db, svc, title=f"{CATEGORY_TITLES.get(category, 'Anomaly')} on {svc.display_name}",
        description=_describe(unlinked), severity=severity_for(unlinked), category=category,
        detected_at=unlinked[0].timestamp, actor="monitoring_agent", is_simulated=svc.is_simulated)
    for a in unlinked:
        a.incident_id = inc.id
    return inc.id


def _describe(anoms: list[Anomaly]) -> str:
    last = anoms[-1]
    top = list(last.contributing_features.items())[:3]
    if not top:
        return f"Reported by {last.detector}: {last.category.replace('_', ' ')}."
    return (f"{len(anoms)} anomalous samples detected by {last.detector} (latest score {last.score:.2f}). "
            f"Most deviating features: " + ", ".join(f"{f} z={z:+.1f}" for f, z in top) + ".")


def create_incident(db: Session, svc: Service, title: str, description: str, severity: str, category: str,
                    detected_at: datetime | None = None, actor: str = "user", is_simulated: bool = True) -> Incident:
    inc = Incident(key="pending", title=title, description=description, severity=severity, category=category,
                   organization_id=svc.organization_id, project_id=svc.project_id,
                   service_id=svc.id, detected_at=detected_at or datetime.now(timezone.utc), status="open",
                   current_stage="detected", is_simulated=is_simulated,
                   stage_log=[{"stage": "detected", "agent": actor, "message": "Incident opened",
                               "at": datetime.now(timezone.utc).isoformat()}])
    db.add(inc)
    db.flush()
    inc.key = f"INC-{inc.id:04d}"
    INCIDENTS_TOTAL.labels(svc.name, severity).inc()
    audit(db, actor, "incident.created", "incident", inc.key, incident_id=inc.id,
          organization_id=svc.organization_id, project_id=svc.project_id, severity=severity, service=svc.name)
    refresh_open_gauge(db)
    return inc


def refresh_open_gauge(db: Session) -> None:
    OPEN_INCIDENTS.set(len(list(db.scalars(select(Incident.id).where(Incident.status.in_(OPEN_STATUSES))))))
