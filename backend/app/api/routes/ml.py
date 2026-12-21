"""ML anomaly detection endpoints."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, not_found, require_api_key, since
from app.core.security import Principal, get_principal
from app.database.models import Anomaly, MetricSample, Service
from app.ml.benchmark import load_results
from app.ml.evaluation import evaluate
from app.monitoring.metrics_collector import REAL_SERVICE_NAME
from app.monitoring.simulator import FEATURES, PROFILES, generate_labeled_dataset
from app.schemas import AnomalyDetectionRequest, TrainRequest, row
from app.services.cache import cache
from app.services.registry import model_registry

router = APIRouter(prefix="/api/ml", tags=["ml"])


@router.post("/anomaly-detection")
def detect(req: AnomalyDetectionRequest):
    """Score caller-supplied metric samples with the service's fitted model (no data is stored)."""
    model = model_registry.get(req.service)
    if not model:
        raise HTTPException(404, f"no trained model for '{req.service}'")
    bad = [k for s in req.samples for k in s if k not in (*FEATURES, "timestamp")]
    if bad:
        raise HTTPException(422, f"unknown features: {sorted(set(bad))}; expected {FEATURES}")
    now = datetime.now(timezone.utc)
    stamps = [datetime.fromisoformat(s["timestamp"]) if s.get("timestamp") else now for s in req.samples]
    rows = [{f: s.get(f) for f in FEATURES} for s in req.samples]
    return {"service": req.service, "model_version": model.version,
            "detections": [asdict(d) for d in model.score_batch(rows, stamps)]}


@router.get("/anomalies")
def anomalies(service: str | None = None, minutes: int = Query(60, ge=1, le=1440), limit: int = Query(200, ge=1, le=2000),
              principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    names = {sv.id: sv.name for sv in db.scalars(select(Service).where(Service.organization_id == principal.organization_id))}
    stmt = select(Anomaly).where(Anomaly.timestamp >= since(minutes), Anomaly.service_id.in_(names)).order_by(Anomaly.timestamp.desc()).limit(limit)
    if service:
        sid = next((i for i, n in names.items() if n == service), None)
        if sid is None:
            raise not_found("service")
        stmt = stmt.where(Anomaly.service_id == sid)
    return [{**row(a), "service": names.get(a.service_id)} for a in db.scalars(stmt)]


@router.get("/status")
def status():
    models = {}
    for name in [*PROFILES, REAL_SERVICE_NAME]:
        m = model_registry.get(name)
        models[name] = m.summary() if m else {"service": name, "trained": False,
                                              "note": "real-host model trains after enough historical samples"}
    return {"algorithm": "IsolationForest + z-score ensemble (per service)", "features": FEATURES, "models": models}


@router.post("/train", dependencies=[Depends(require_api_key)])
def train(req: TrainRequest, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if req.source == "simulated_baseline":
        if req.service not in PROFILES:
            raise HTTPException(400, "simulated baseline only exists for simulated services")
        return model_registry.train_simulated_baseline(req.service).summary()
    sv = db.scalar(select(Service).where(Service.name == req.service, Service.organization_id == principal.organization_id))
    if not sv:
        raise not_found("service")
    rows = list(db.scalars(select(MetricSample).where(MetricSample.service_id == sv.id)
                           .order_by(MetricSample.timestamp.desc()).limit(2000)))
    try:
        return model_registry.train(req.service, [{f: getattr(r, f) for f in FEATURES} for r in rows],
                                    [r.timestamp for r in rows], "historical").summary()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/evaluation")
def evaluation(service: str | None = None):
    """`real`: measured on recorded telemetry (ml/benchmark.py). `results`: on SYNTHETIC labelled simulator data."""
    names = [service] if service else list(PROFILES)
    out = []
    for name in names:
        if name not in PROFILES:
            raise HTTPException(400, "evaluation needs labelled data, which exists only for simulated services")
        model = model_registry.get(name)
        if not model:
            continue
        key = f"ml:eval:{name}:{model.version}"
        res = cache.get(key)
        if res is None:
            rows, stamps, labels = generate_labeled_dataset(name, 950, 50, seed=123)
            res = evaluate(model, rows, stamps, labels)
            cache.set(key, res, ttl=3600)
        out.append(res)
    return {"real": load_results(), "dataset": "synthetic_labelled_simulator",
            "disclaimer": "Measured on synthetic fault-injected data from the simulator; not production performance.",
            "results": out}
