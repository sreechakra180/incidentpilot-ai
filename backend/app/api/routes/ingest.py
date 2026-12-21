"""Authenticated real-telemetry, OpenTelemetry trace, log, and deployment ingestion."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_jwt, hash_token
from app.database.models import (
    AgentRegistration,
    Deployment,
    IngestionToken,
    LogRecord,
    Project,
    Service,
    TraceRecord,
)
from app.database.session import get_db
from app.ml.feature_engineering import RAW_FEATURES
from app.services.audit_service import audit
from app.services.cache import cache
from app.services.monitoring_engine import monitoring_engine
from app.services.telemetry_service import get_or_create_service, record_metrics

router = APIRouter(prefix="/api/ingest", tags=["ingestion"])
MAX_DRIFT = timedelta(hours=24)


def require_ingestion_token(
    x_ingestion_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> tuple[IngestionToken | AgentRegistration, Project]:
    now = datetime.now(timezone.utc)
    if authorization and authorization.lower().startswith("bearer "):
        payload = decode_jwt(authorization.split(" ", 1)[1].strip())
        if payload.get("type") != "agent_access":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid agent token type")
        agent = db.scalar(select(AgentRegistration).where(
            AgentRegistration.agent_id == payload.get("sub"),
            AgentRegistration.project_id == payload.get("project_id"),
        ))
        if not agent or agent.revoked_at is not None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Agent revoked or not found")
        proj = db.get(Project, agent.project_id)
        if not proj:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Project not found")
        bucket = f"ratelimit:agent:{agent.id}:{int(time.time() // 60)}"
        count = int(cache.get(bucket) or 0) + 1
        cache.set(bucket, count, ttl=65)
        if count > get_settings().ingestion_rate_limit_per_min:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Agent rate limit exceeded")
        return agent, proj

    if not x_ingestion_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Ingestion-Token or agent Bearer token")
    th = hash_token(x_ingestion_token.strip())
    tok = db.scalar(select(IngestionToken).where(IngestionToken.token_hash == th))
    if not tok or tok.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked ingestion token")
    if tok.expires_at:
        exp = tok.expires_at if tok.expires_at.tzinfo else tok.expires_at.replace(tzinfo=timezone.utc)
        if exp < now:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Ingestion token expired")
    proj = db.get(Project, tok.project_id)
    if not proj:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Project not found")

    # Rate limit per token per minute
    bucket = f"ratelimit:ingest:{tok.id}:{int(time.time() // 60)}"
    count = int(cache.get(bucket) or 0) + 1
    cache.set(bucket, count, ttl=65)
    if count > get_settings().ingestion_rate_limit_per_min:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Ingestion rate limit exceeded")

    tok.last_used_at = now
    return tok, proj


def _validate_ts(ts: datetime | None) -> datetime:
    now = datetime.now(timezone.utc)
    if ts is None:
        return now
    t = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    if abs(t - now) > MAX_DRIFT:
        raise HTTPException(status_code=400, detail="Timestamp outside allowed ±24h window")
    return t


class MetricPoint(BaseModel):
    service_name: str = Field(min_length=1, max_length=64)
    environment: str | None = Field(default=None, max_length=32)
    timestamp: datetime | None = None
    cpu: float | None = Field(default=None, ge=0, le=100)
    memory: float | None = Field(default=None, ge=0, le=100)
    disk: float | None = Field(default=None, ge=0, le=100)
    network: float | None = Field(default=None, ge=0)
    latency_ms: float | None = Field(default=None, ge=0)
    error_rate: float | None = Field(default=None, ge=0, le=100)
    db_connections: float | None = Field(default=None, ge=0)


class IngestMetricsRequest(BaseModel):
    metrics: list[MetricPoint] = Field(min_length=1, max_length=500)


class LogEntry(BaseModel):
    service_name: str = Field(min_length=1, max_length=64)
    timestamp: datetime | None = None
    level: str = Field(default="INFO", max_length=16)
    message: str = Field(min_length=1, max_length=4000)
    attributes: dict = Field(default_factory=dict)


class IngestLogsRequest(BaseModel):
    logs: list[LogEntry] = Field(min_length=1, max_length=1000)


class TraceSpan(BaseModel):
    service_name: str = Field(min_length=1, max_length=64)
    trace_id: str = Field(min_length=4, max_length=64)
    span_id: str = Field(min_length=4, max_length=32)
    parent_span_id: str | None = Field(default=None, max_length=32)
    operation: str = Field(min_length=1, max_length=256)
    duration_ms: float = Field(ge=0)
    status: str = Field(default="ok", pattern="^(ok|error)$")
    timestamp: datetime | None = None
    attributes: dict = Field(default_factory=dict)


class IngestTracesRequest(BaseModel):
    spans: list[TraceSpan] = Field(min_length=1, max_length=1000)


class IngestDeploymentRequest(BaseModel):
    service_name: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    previous_version: str | None = Field(default=None, max_length=64)
    commit_sha: str | None = Field(default=None, max_length=64)
    branch: str | None = Field(default=None, max_length=128)
    environment: str = Field(default="production", max_length=32)
    deployed_by: str = Field(default="github-actions", max_length=64)
    change_summary: str = Field(default="", max_length=2000)
    status: str = Field(default="active", pattern="^(active|failed|rolled_back)$")
    deployed_at: datetime | None = None


@router.post("/metrics", status_code=202)
def ingest_metrics(req: IngestMetricsRequest, auth=Depends(require_ingestion_token), db: Session = Depends(get_db)):
    tok, proj = auth
    anomalies_detected = 0
    opened_incidents: list[int] = []

    for pt in req.metrics:
        ts = _validate_ts(pt.timestamp)
        svc = get_or_create_service(db, proj, pt.service_name, environment=pt.environment)
        is_anomaly, inc_id = record_metrics(db, svc, ts, {f: getattr(pt, f) for f in RAW_FEATURES})
        anomalies_detected += is_anomaly
        if inc_id:
            opened_incidents.append(inc_id)

    db.commit()
    for inc_id in opened_incidents:
        monitoring_engine.dispatch_investigation(inc_id)
    return {"accepted": len(req.metrics), "project_id": proj.id, "anomalies_detected": anomalies_detected,
            "opened_incidents": opened_incidents}


@router.post("/logs", status_code=202)
def ingest_logs(req: IngestLogsRequest, auth=Depends(require_ingestion_token), db: Session = Depends(get_db)):
    _, proj = auth
    for entry in req.logs:
        ts = _validate_ts(entry.timestamp)
        svc = get_or_create_service(db, proj, entry.service_name)
        db.add(LogRecord(
            service_id=svc.id, timestamp=ts, level=entry.level.upper(),
            message=entry.message, attributes=entry.attributes, is_simulated=False,
        ))
    db.commit()
    return {"accepted": len(req.logs), "project_id": proj.id}


@router.post("/traces", status_code=202)
def ingest_traces(req: IngestTracesRequest, auth=Depends(require_ingestion_token), db: Session = Depends(get_db)):
    _, proj = auth
    for sp in req.spans:
        ts = _validate_ts(sp.timestamp)
        svc = get_or_create_service(db, proj, sp.service_name)
        db.add(TraceRecord(
            project_id=proj.id, service_id=svc.id, trace_id=sp.trace_id, span_id=sp.span_id,
            parent_span_id=sp.parent_span_id, operation=sp.operation, duration_ms=sp.duration_ms,
            status=sp.status, timestamp=ts, attributes=sp.attributes,
        ))
    db.commit()
    return {"accepted": len(req.spans), "project_id": proj.id}


@router.post("/deployments", status_code=201)
def ingest_deployment(req: IngestDeploymentRequest, auth=Depends(require_ingestion_token), db: Session = Depends(get_db)):
    _, proj = auth
    ts = _validate_ts(req.deployed_at)
    svc = get_or_create_service(db, proj, req.service_name, environment=req.environment)
    for d in db.scalars(select(Deployment).where(Deployment.service_id == svc.id, Deployment.status == "active")):
        d.status = "superseded"
    prev = req.previous_version or svc.version
    if req.status == "active":
        svc.version = req.version
    dep = Deployment(
        organization_id=proj.organization_id, project_id=proj.id, service_id=svc.id,
        version=req.version, previous_version=prev, commit_sha=req.commit_sha, branch=req.branch,
        environment=req.environment, deployed_at=ts, deployed_by=req.deployed_by,
        change_summary=req.change_summary, status=req.status, is_simulated=False,
    )
    db.add(dep)
    db.flush()
    audit(db, req.deployed_by, "deployment.ingested", "service", svc.name,
          organization_id=proj.organization_id, project_id=proj.id, version=req.version, commit_sha=req.commit_sha)
    db.commit()
    return {"id": dep.id, "project_id": proj.id, "service": svc.name, "version": dep.version, "status": dep.status}
