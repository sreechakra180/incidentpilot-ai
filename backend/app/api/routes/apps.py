"""Application Connection Center, local agent registration/heartbeat, and per-app monitoring."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.ingest import require_ingestion_token
from app.core.security import Principal, create_jwt, decode_jwt, get_principal, hash_token, require_role
from app.core.ssrf import SSRFError, probe_public_health, validate_public_url
from app.database.models import (
    AgentEnrollmentToken,
    AgentRegistration,
    ConnectedApplication,
    Incident,
    LogRecord,
    MetricSample,
    Project,
    Service,
)
from app.database.session import get_db
from app.schemas import row
from app.services.audit_service import audit

router = APIRouter(prefix="/api", tags=["applications"])


class CreateAppRequest(BaseModel):
    project_id: int
    name: str = Field(min_length=2, max_length=128)
    connection_type: str = Field(pattern="^(local_agent|public_url|github_repo)$")
    environment: str = Field(default="production", max_length=32)
    runtime: str = Field(default="python", max_length=64)
    health_url: str | None = Field(default=None, max_length=512)
    check_interval_seconds: int = Field(default=30, ge=10, le=3600)
    repo_url: str | None = Field(default=None, max_length=512)
    config: dict = Field(default_factory=dict)


class AgentRegisterRequest(BaseModel):
    agent_id: str = Field(min_length=4, max_length=64)
    application_name: str = Field(min_length=2, max_length=128)
    hostname: str = Field(min_length=1, max_length=128)
    os_platform: str = Field(min_length=1, max_length=64)
    agent_version: str = Field(default="0.1.0", max_length=32)
    environment: str = Field(default="local", max_length=32)
    runtime: str = Field(default="python", max_length=64)
    monitored_processes: list[str] = Field(default_factory=list)
    monitored_log_paths: list[str] = Field(default_factory=list)


class AgentHeartbeatRequest(BaseModel):
    agent_id: str = Field(min_length=4, max_length=64)
    application_name: str | None = None
    monitored_processes: list[dict] = Field(default_factory=list)
    status: str = Field(default="online", pattern="^(online|degraded)$")


def _agent_state(db: Session, app_obj: ConnectedApplication, agent: AgentRegistration | None) -> str:
    if app_obj.connection_type != "local_agent":
        return "CONNECTED" if app_obj.status == "connected" else ("ERROR" if app_obj.status == "down" else "PENDING ENROLLMENT")
    if agent is None:
        pending = db.scalar(select(AgentEnrollmentToken).where(
            AgentEnrollmentToken.project_id == app_obj.project_id,
            AgentEnrollmentToken.used_at.is_(None),
            AgentEnrollmentToken.revoked_at.is_(None),
        ))
        return "PENDING ENROLLMENT" if pending else "NOT INSTALLED"
    if agent.revoked_at is not None or agent.status == "revoked":
        return "ERROR"
    if not agent.last_heartbeat_at:
        return "PENDING ENROLLMENT"
    hb = agent.last_heartbeat_at if agent.last_heartbeat_at.tzinfo else agent.last_heartbeat_at.replace(tzinfo=timezone.utc)
    stale_after = timedelta(seconds=max(60, 3 * (app_obj.check_interval_seconds or 30)))
    if datetime.now(timezone.utc) - hb > stale_after:
        return "OFFLINE"
    svc = db.scalar(select(Service).where(Service.project_id == app_obj.project_id, Service.name == app_obj.name))
    has_samples = svc is not None and db.scalar(select(MetricSample.id).where(MetricSample.service_id == svc.id).limit(1)) is not None
    return "MONITORING" if has_samples else "CONNECTED"


class EnrollmentTokenRequest(BaseModel):
    application_name: str | None = Field(default=None, max_length=128)
    ttl_minutes: int = Field(default=15, ge=1, le=120)


class AgentEnrollRequest(BaseModel):
    enrollment_token: str = Field(min_length=8, max_length=256)
    agent_id: str | None = Field(default=None, max_length=64)
    application_name: str | None = Field(default=None, max_length=128)
    hostname: str = Field(min_length=1, max_length=128)
    os_platform: str = Field(min_length=1, max_length=64)
    agent_version: str = Field(default="0.1.0", max_length=32)
    environment: str = Field(default="local", max_length=32)
    runtime: str = Field(default="python", max_length=64)
    monitored_processes: list[str] = Field(default_factory=list)
    monitored_log_paths: list[str] = Field(default_factory=list)


class AgentRefreshRequest(BaseModel):
    refresh_token: str


@router.get("/apps")
def list_apps(project_id: int | None = None, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    stmt = select(ConnectedApplication).where(ConnectedApplication.organization_id == principal.organization_id)
    if project_id is not None:
        stmt = stmt.where(ConnectedApplication.project_id == project_id)
    apps = list(db.scalars(stmt.order_by(ConnectedApplication.created_at.desc())))
    out = []
    for a in apps:
        ag = db.scalar(select(AgentRegistration).where(AgentRegistration.application_id == a.id))
        out.append({**row(a), "agent_state": _agent_state(db, a, ag), "agent_id": ag.agent_id if ag else None})
    return out


@router.post("/apps", status_code=201, dependencies=[Depends(require_role("developer"))])
def create_app(req: CreateAppRequest, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    proj = db.get(Project, req.project_id)
    if not proj or proj.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="project not found")

    if req.connection_type == "public_url":
        if not req.health_url:
            raise HTTPException(status_code=400, detail="health_url is required for public_url applications")
        try:
            validate_public_url(req.health_url)
        except SSRFError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif req.connection_type == "github_repo":
        if not req.repo_url or not req.repo_url.startswith(("https://github.com/", "http://github.com/")):
            raise HTTPException(status_code=400, detail="Valid https://github.com/ repository URL is required")

    app_obj = ConnectedApplication(
        organization_id=principal.organization_id,
        project_id=proj.id,
        name=req.name.strip(),
        connection_type=req.connection_type,
        environment=req.environment.strip(),
        runtime=req.runtime.strip(),
        health_url=req.health_url.strip() if req.health_url else None,
        check_interval_seconds=req.check_interval_seconds,
        repo_url=req.repo_url.strip() if req.repo_url else None,
        status="pending",
        config=req.config,
    )
    db.add(app_obj)
    db.flush()

    svc = db.scalar(select(Service).where(Service.project_id == proj.id, Service.name == app_obj.name))
    if not svc:
        db.add(Service(
            organization_id=principal.organization_id,
            project_id=proj.id,
            name=app_obj.name,
            display_name=app_obj.name,
            kind="api",
            environment=app_obj.environment,
            is_simulated=False,
            version="1.0.0",
            replicas=1,
            config={"connection_type": app_obj.connection_type, "runtime": app_obj.runtime},
        ))

    audit(db, principal.username, "application.connected", "application", app_obj.name,
          organization_id=principal.organization_id, project_id=proj.id, connection_type=req.connection_type)
    db.commit()
    return row(app_obj)


@router.get("/apps/{app_id}")
def app_detail(app_id: int, minutes: int = Query(60, ge=5, le=1440),
               principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    app_obj = db.get(ConnectedApplication, app_id)
    if not app_obj or app_obj.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="application not found")
    svc = db.scalar(select(Service).where(Service.project_id == app_obj.project_id, Service.name == app_obj.name))
    agent = db.scalar(select(AgentRegistration).where(AgentRegistration.application_id == app_obj.id))
    since_ts = datetime.now(timezone.utc) - timedelta(minutes=minutes)

    metrics = []
    logs = []
    incidents = []
    if svc:
        metrics = [row(m) for m in db.scalars(
            select(MetricSample).where(MetricSample.service_id == svc.id, MetricSample.timestamp >= since_ts)
            .order_by(MetricSample.timestamp))]
        logs = [row(l) for l in db.scalars(
            select(LogRecord).where(LogRecord.service_id == svc.id, LogRecord.timestamp >= since_ts)
            .order_by(LogRecord.timestamp.desc()).limit(100))]
        incidents = [row(i, ("stage_log",)) for i in db.scalars(
            select(Incident).where(Incident.service_id == svc.id).order_by(Incident.detected_at.desc()).limit(20))]

    lats = [m["latency_ms"] for m in metrics if m.get("latency_ms") is not None]
    p95 = round(sorted(lats)[int(0.95 * (len(lats) - 1))], 1) if lats else None
    avg_lat = round(sum(lats) / len(lats), 1) if lats else None

    return {
        "application": {**row(app_obj), "agent_state": _agent_state(db, app_obj, agent)},
        "service": row(svc),
        "agent": row(agent),
        "summary": {
            "sample_count": len(metrics),
            "avg_latency_ms": avg_lat,
            "p95_latency_ms": p95,
            "error_logs": sum(1 for l in logs if l["level"] in ("ERROR", "FATAL")),
            "latest_metrics": metrics[-1] if metrics else None,
        },
        "metrics": metrics,
        "logs": logs,
        "incidents": incidents,
    }


@router.post("/apps/{app_id}/verify", dependencies=[Depends(require_role("developer"))])
def verify_app(app_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    app_obj = db.get(ConnectedApplication, app_id)
    if not app_obj or app_obj.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="application not found")
    now = datetime.now(timezone.utc)

    if app_obj.connection_type == "public_url" and app_obj.health_url:
        ok, latency_ms, code, err = probe_public_health(app_obj.health_url)
        app_obj.status = "connected" if ok else "down"
        app_obj.last_latency_ms = latency_ms
        app_obj.last_error = err
        if ok:
            app_obj.last_heartbeat_at = now
            svc = db.scalar(select(Service).where(Service.project_id == app_obj.project_id, Service.name == app_obj.name))
            if svc:
                db.add(MetricSample(service_id=svc.id, timestamp=now, latency_ms=latency_ms,
                                    error_rate=0.0 if ok else 100.0, is_simulated=False))
        db.commit()
        return {"ok": ok, "status": app_obj.status, "latency_ms": latency_ms, "status_code": code, "error": err}

    if app_obj.connection_type == "local_agent":
        agent = db.scalar(select(AgentRegistration).where(AgentRegistration.application_id == app_obj.id))
        if agent and agent.last_heartbeat_at:
            app_obj.status = "connected"
            app_obj.last_heartbeat_at = agent.last_heartbeat_at
            db.commit()
            return {"ok": True, "status": "connected", "agent_id": agent.agent_id, "last_heartbeat_at": agent.last_heartbeat_at}
        return {"ok": False, "status": app_obj.status, "error": "Waiting for local agent registration / heartbeat"}

    # github_repo: code & deployment context only
    app_obj.status = "connected"
    app_obj.last_error = None
    db.commit()
    return {"ok": True, "status": "connected",
            "note": "GitHub repository connected for deployment & commit context. Add Agent, OTel, or Health URL for runtime monitoring."}


@router.delete("/apps/{app_id}", dependencies=[Depends(require_role("developer"))])
def delete_app(app_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    app_obj = db.get(ConnectedApplication, app_id)
    if not app_obj or app_obj.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="application not found")
    db.delete(app_obj)
    audit(db, principal.username, "application.deleted", "application", app_obj.name,
          organization_id=principal.organization_id, project_id=app_obj.project_id)
    db.commit()
    return {"deleted": True}


# ---------------- Local Agent Endpoints (X-Ingestion-Token) ----------------

@router.post("/agent/register", status_code=201)
def agent_register(req: AgentRegisterRequest, auth=Depends(require_ingestion_token), db: Session = Depends(get_db)):
    _, proj = auth
    now = datetime.now(timezone.utc)

    app_obj = db.scalar(select(ConnectedApplication).where(
        ConnectedApplication.project_id == proj.id,
        ConnectedApplication.name == req.application_name.strip(),
    ))
    if not app_obj:
        app_obj = ConnectedApplication(
            organization_id=proj.organization_id,
            project_id=proj.id,
            name=req.application_name.strip(),
            connection_type="local_agent",
            environment=req.environment,
            runtime=req.runtime,
            status="connected",
            last_heartbeat_at=now,
        )
        db.add(app_obj)
        db.flush()
    else:
        app_obj.status = "connected"
        app_obj.last_heartbeat_at = now

    svc = db.scalar(select(Service).where(Service.project_id == proj.id, Service.name == app_obj.name))
    if not svc:
        db.add(Service(
            organization_id=proj.organization_id, project_id=proj.id, name=app_obj.name, display_name=app_obj.name,
            kind="api", environment=req.environment, is_simulated=False, version="1.0.0", replicas=1,
            config={"connection_type": "local_agent", "runtime": req.runtime, "hostname": req.hostname},
        ))

    agent = db.scalar(select(AgentRegistration).where(AgentRegistration.agent_id == req.agent_id))
    if not agent:
        agent = AgentRegistration(
            organization_id=proj.organization_id, project_id=proj.id, application_id=app_obj.id,
            agent_id=req.agent_id, hostname=req.hostname, os_platform=req.os_platform,
            agent_version=req.agent_version, status="online", last_heartbeat_at=now,
            monitored_processes=req.monitored_processes, monitored_log_paths=req.monitored_log_paths,
        )
        db.add(agent)
    else:
        agent.application_id = app_obj.id
        agent.hostname = req.hostname
        agent.os_platform = req.os_platform
        agent.agent_version = req.agent_version
        agent.status = "online"
        agent.last_heartbeat_at = now
        agent.monitored_processes = req.monitored_processes
        agent.monitored_log_paths = req.monitored_log_paths

    audit(db, f"agent:{req.agent_id}", "agent.registered", "application", app_obj.name,
          organization_id=proj.organization_id, project_id=proj.id, hostname=req.hostname)
    db.commit()
    return {"status": "registered", "agent_id": agent.agent_id, "application_id": app_obj.id, "project_id": proj.id}


@router.post("/agent/heartbeat")
def agent_heartbeat(req: AgentHeartbeatRequest, auth=Depends(require_ingestion_token), db: Session = Depends(get_db)):
    _, proj = auth
    now = datetime.now(timezone.utc)
    agent = db.scalar(select(AgentRegistration).where(
        AgentRegistration.agent_id == req.agent_id, AgentRegistration.project_id == proj.id))
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not registered for this project")
    agent.last_heartbeat_at = now
    agent.status = req.status
    if req.monitored_processes:
        agent.monitored_processes = req.monitored_processes
    if agent.application_id:
        app_obj = db.get(ConnectedApplication, agent.application_id)
        if app_obj:
            app_obj.last_heartbeat_at = now
            app_obj.status = "connected" if req.status == "online" else "degraded"
    db.commit()
    return {"status": "ok", "agent_id": agent.agent_id, "heartbeat_at": now}


@router.post("/projects/{project_id}/agent-enrollment", status_code=201, dependencies=[Depends(require_role("developer"))])
def create_enrollment_token(project_id: int, req: EnrollmentTokenRequest | None = None,
                            principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    proj = db.get(Project, project_id)
    if not proj or proj.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="project not found")
    req = req or EnrollmentTokenRequest()
    raw = "ipe_" + secrets.token_urlsafe(24)
    exp = datetime.now(timezone.utc) + timedelta(minutes=req.ttl_minutes)
    tok = AgentEnrollmentToken(
        organization_id=principal.organization_id, project_id=proj.id, token_prefix=raw[:10],
        token_hash=hash_token(raw), application_name=req.application_name,
        created_by=principal.username, expires_at=exp,
    )
    db.add(tok)
    audit(db, principal.username, "agent.enrollment_created", "project", proj.slug,
          organization_id=principal.organization_id, project_id=proj.id)
    db.commit()
    return {"enrollment_token": raw, "token_prefix": tok.token_prefix, "expires_at": exp,
            "project_id": proj.id, "note": "One-time use only. Expires after enrollment or TTL."}


@router.post("/agent/enroll", status_code=201)
def enroll_agent(req: AgentEnrollRequest, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    th = hash_token(req.enrollment_token.strip())
    et = db.scalar(select(AgentEnrollmentToken).where(AgentEnrollmentToken.token_hash == th))
    if not et or et.revoked_at is not None or et.used_at is not None:
        raise HTTPException(status_code=401, detail="Invalid, used, or revoked enrollment token")
    exp = et.expires_at if et.expires_at.tzinfo else et.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=401, detail="Enrollment token expired")
    et.used_at = now

    proj = db.get(Project, et.project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    app_name = (req.application_name or et.application_name or "local-app").strip()
    agent_id = (req.agent_id or f"ag-{secrets.token_hex(6)}").strip()

    app_obj = db.scalar(select(ConnectedApplication).where(
        ConnectedApplication.project_id == proj.id, ConnectedApplication.name == app_name))
    if not app_obj:
        app_obj = ConnectedApplication(
            organization_id=proj.organization_id, project_id=proj.id, name=app_name,
            connection_type="local_agent", environment=req.environment, runtime=req.runtime,
            status="pending",
        )
        db.add(app_obj)
        db.flush()

    svc = db.scalar(select(Service).where(Service.project_id == proj.id, Service.name == app_name))
    if not svc:
        db.add(Service(
            organization_id=proj.organization_id, project_id=proj.id, name=app_name, display_name=app_name,
            kind="api", environment=req.environment, is_simulated=False, version="1.0.0", replicas=1,
            config={"connection_type": "local_agent", "runtime": req.runtime, "hostname": req.hostname},
        ))

    agent = AgentRegistration(
        organization_id=proj.organization_id, project_id=proj.id, application_id=app_obj.id,
        agent_id=agent_id, hostname=req.hostname, os_platform=req.os_platform,
        agent_version=req.agent_version, status="online", last_heartbeat_at=None,
        monitored_processes=req.monitored_processes, monitored_log_paths=req.monitored_log_paths,
    )
    db.add(agent)
    audit(db, f"agent:{agent_id}", "agent.enrolled", "application", app_name,
          organization_id=proj.organization_id, project_id=proj.id, hostname=req.hostname)
    db.commit()

    access = create_jwt({"sub": agent_id, "project_id": proj.id, "org_id": proj.organization_id, "type": "agent_access"}, 3600)
    refresh = create_jwt({"sub": agent_id, "project_id": proj.id, "org_id": proj.organization_id, "type": "agent_refresh"}, 7 * 86400)
    return {"status": "enrolled", "agent_id": agent_id, "project_id": proj.id, "application_id": app_obj.id,
            "application_name": app_name, "access_token": access, "refresh_token": refresh, "expires_in": 3600}


@router.post("/agent/refresh")
def refresh_agent_token(req: AgentRefreshRequest, db: Session = Depends(get_db)):
    payload = decode_jwt(req.refresh_token)
    if payload.get("type") != "agent_refresh":
        raise HTTPException(status_code=401, detail="Invalid agent refresh token")
    agent = db.scalar(select(AgentRegistration).where(
        AgentRegistration.agent_id == payload.get("sub"),
        AgentRegistration.project_id == payload.get("project_id"),
    ))
    if not agent or agent.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Agent revoked or not found")
    access = create_jwt({"sub": agent.agent_id, "project_id": agent.project_id,
                         "org_id": agent.organization_id, "type": "agent_access"}, 3600)
    return {"access_token": access, "expires_in": 3600}


@router.post("/projects/{project_id}/agents/{agent_id}/revoke", dependencies=[Depends(require_role("developer"))])
def revoke_agent(project_id: int, agent_id: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    proj = db.get(Project, project_id)
    if not proj or proj.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="project not found")
    agent = db.scalar(select(AgentRegistration).where(
        AgentRegistration.agent_id == agent_id, AgentRegistration.project_id == project_id))
    if not agent:
        raise HTTPException(status_code=404, detail="agent not found")
    agent.revoked_at = datetime.now(timezone.utc)
    agent.status = "revoked"
    audit(db, principal.username, "agent.revoked", "agent", agent_id,
          organization_id=principal.organization_id, project_id=project_id)
    db.commit()
    return {"revoked": True, "agent_id": agent_id}
