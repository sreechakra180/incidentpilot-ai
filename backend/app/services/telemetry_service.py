"""Stores real telemetry and scores it, whether it was pushed (ingest API) or pulled (connectors)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Anomaly, MetricSample, Project, Service
from app.ml.feature_engineering import RAW_FEATURES
from app.monitoring.health_checker import derive_status
from app.services import incident_service
from app.services.registry import model_for, model_registry

MIN_TRAINING_SAMPLES = 30


def get_or_create_service(db: Session, proj: Project, name: str, kind: str = "api", environment: str | None = None) -> Service:
    svc = db.scalar(select(Service).where(Service.project_id == proj.id, Service.name == name))
    if not svc:
        svc = Service(organization_id=proj.organization_id, project_id=proj.id, name=name, display_name=name, kind=kind,
                      environment=environment or proj.environment, is_simulated=False, version="1.0.0", replicas=1)
        db.add(svc)
        db.flush()
    return svc


def record_metrics(db: Session, svc: Service, ts: datetime, raw: dict) -> tuple[bool, int | None]:
    """Store one sample and score it. Returns (is_anomaly, id of a newly opened incident)."""
    sample = MetricSample(service_id=svc.id, timestamp=ts, is_simulated=False, **{f: raw.get(f) for f in RAW_FEATURES})
    db.add(sample)
    db.flush()
    model = model_for(svc)
    if model is None:
        hist = list(db.scalars(select(MetricSample).where(MetricSample.service_id == svc.id)
                               .order_by(MetricSample.timestamp.desc()).limit(200)))
        if len(hist) < MIN_TRAINING_SAMPLES:
            return False, None
        model = model_registry.train(f"{svc.project_id}:{svc.name}", [{f: getattr(r, f) for f in RAW_FEATURES} for r in hist],
                                     [r.timestamp for r in hist], "historical")
    det = model.score_batch([raw], [ts])[0]  # a metric that was not reported counts as missing, not as zero
    if det.is_anomaly:
        db.add(Anomaly(service_id=svc.id, metric_sample_id=sample.id, timestamp=ts, score=det.score, is_anomaly=True,
                       category=det.category, contributing_features=det.contributions, detector=det.detector,
                       model_version=det.model_version))
        db.flush()
    flags = incident_service.recent_flags(db, svc.id)
    svc.status = derive_status(flags)
    enough = det.is_anomaly and sum(flags) >= get_settings().incident_min_anomalies
    return det.is_anomaly, incident_service.open_or_attach(db, svc) if enough else None
