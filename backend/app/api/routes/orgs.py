"""Multi-tenant organization, team RBAC, project, ingestion token, and integration routes."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import encrypt
from app.core.security import Principal, generate_ingestion_token, get_principal, hash_token, require_auth, require_role
from app.core.ssrf import SSRFError, validate_integration_url
from app.database.models import IngestionToken, Integration, Organization, OrganizationMember, Project, User
from app.database.session import get_db
from app.integrations.connector import ConnectorError
from app.schemas import row
from app.services.audit_service import audit
from app.services.connector_service import CONFIGS, forget_workloads, poll, validate_config

router = APIRouter(prefix="/api", tags=["organizations"])


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:48] or "item"


def _project_for_org(db: Session, project_id: int, org_id: int) -> Project:
    proj = db.get(Project, project_id)
    if not proj or proj.organization_id != org_id:
        raise HTTPException(status_code=404, detail="project not found")
    return proj


class CreateOrgRequest(BaseModel):
    name: str = Field(min_length=2, max_length=128)


class InviteMemberRequest(BaseModel):
    email_or_username: str
    role: str = Field(default="sre_engineer", pattern="^(org_admin|sre_engineer|developer|viewer)$")


class UpdateRoleRequest(BaseModel):
    role: str = Field(pattern="^(org_admin|sre_engineer|developer|viewer)$")


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    environment: str = Field(default="production", max_length=32)
    remediation_mode: str = Field(default="read_only", pattern="^(read_only|enabled)$")


class UpdateProjectRequest(BaseModel):
    name: str | None = None
    environment: str | None = None
    remediation_mode: str | None = Field(default=None, pattern="^(read_only|enabled)$")


class CreateTokenRequest(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    expires_days: int | None = Field(default=90, ge=1, le=365)


class CreateIntegrationRequest(BaseModel):
    kind: str = Field(pattern="^(prometheus|loki|elasticsearch|kubernetes|opentelemetry|github)$")
    name: str = Field(min_length=2, max_length=128)
    config: dict = Field(default_factory=dict)
    secret: str | None = Field(default=None, max_length=8000)  # token, API key or "user:password"
    poll_interval_seconds: int = Field(default=30, ge=10, le=3600)
    enabled: bool = True


@router.get("/orgs")
def list_orgs(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if not principal.authenticated:
        org = db.get(Organization, principal.organization_id)
        return [{**row(org), "role": principal.role}] if org else []
    mems = list(db.scalars(select(OrganizationMember).where(OrganizationMember.user_id == principal.user_id)))
    out = []
    for m in mems:
        org = db.get(Organization, m.organization_id)
        if org:
            out.append({**row(org), "role": m.role})
    return out


@router.post("/orgs", status_code=201)
def create_org(req: CreateOrgRequest, principal: Principal = Depends(require_auth), db: Session = Depends(get_db)):
    base = _slugify(req.name)
    slug = base
    idx = 1
    while db.scalar(select(Organization).where(Organization.slug == slug)):
        idx += 1
        slug = f"{base}-{idx}"
    org = Organization(name=req.name.strip(), slug=slug, plan="free")
    db.add(org)
    db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=principal.user_id, role="org_admin"))
    proj = Project(organization_id=org.id, name="Default Application", slug="default", environment="production")
    db.add(proj)
    audit(db, principal.username, "organization.created", "organization", org.slug, organization_id=org.id)
    db.commit()
    return {**row(org), "default_project": row(proj)}


@router.get("/orgs/current/members")
def list_members(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    mems = list(db.scalars(select(OrganizationMember).where(OrganizationMember.organization_id == principal.organization_id)))
    out = []
    for m in mems:
        u = db.get(User, m.user_id)
        if u:
            out.append({"id": m.id, "user_id": u.id, "username": u.username, "email": u.email,
                        "full_name": u.full_name, "role": m.role, "joined_at": m.created_at})
    return out


@router.post("/orgs/current/members", status_code=201, dependencies=[Depends(require_role("org_admin"))])
def invite_member(req: InviteMemberRequest, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    ident = req.email_or_username.strip()
    user = db.scalar(select(User).where((User.email == ident.lower()) | (User.username == ident)))
    if not user:
        raise HTTPException(status_code=404, detail="User not found; user must register first")
    existing = db.scalar(select(OrganizationMember).where(
        OrganizationMember.organization_id == principal.organization_id,
        OrganizationMember.user_id == user.id,
    ))
    if existing:
        existing.role = req.role
        db.commit()
        return {"id": existing.id, "user_id": user.id, "username": user.username, "role": existing.role}
    m = OrganizationMember(organization_id=principal.organization_id, user_id=user.id, role=req.role)
    db.add(m)
    audit(db, principal.username, "member.added", "user", user.username, organization_id=principal.organization_id, role=req.role)
    db.commit()
    return {"id": m.id, "user_id": user.id, "username": user.username, "role": m.role}


@router.patch("/orgs/current/members/{member_id}", dependencies=[Depends(require_role("org_admin"))])
def update_member_role(member_id: int, req: UpdateRoleRequest, principal: Principal = Depends(get_principal),
                       db: Session = Depends(get_db)):
    m = db.get(OrganizationMember, member_id)
    if not m or m.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="member not found")
    m.role = req.role
    audit(db, principal.username, "member.role_updated", "member", str(member_id),
          organization_id=principal.organization_id, role=req.role)
    db.commit()
    return {"id": m.id, "role": m.role}


@router.delete("/orgs/current/members/{member_id}", dependencies=[Depends(require_role("org_admin"))])
def remove_member(member_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    m = db.get(OrganizationMember, member_id)
    if not m or m.organization_id != principal.organization_id:
        raise HTTPException(status_code=404, detail="member not found")
    if m.user_id == principal.user_id:
        raise HTTPException(status_code=400, detail="Cannot remove yourself")
    db.delete(m)
    audit(db, principal.username, "member.removed", "member", str(member_id), organization_id=principal.organization_id)
    db.commit()
    return {"removed": True}


# ---------------- Projects ----------------

@router.get("/projects")
def list_projects(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    projs = list(db.scalars(select(Project).where(Project.organization_id == principal.organization_id).order_by(Project.id)))
    return [row(p) for p in projs]


@router.post("/projects", status_code=201, dependencies=[Depends(require_role("developer"))])
def create_project(req: CreateProjectRequest, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    base = _slugify(req.name)
    slug = base
    idx = 1
    while db.scalar(select(Project).where(Project.organization_id == principal.organization_id, Project.slug == slug)):
        idx += 1
        slug = f"{base}-{idx}"
    p = Project(organization_id=principal.organization_id, name=req.name.strip(), slug=slug,
                environment=req.environment.strip(), remediation_mode=req.remediation_mode)
    db.add(p)
    db.flush()
    audit(db, principal.username, "project.created", "project", p.slug, organization_id=principal.organization_id, project_id=p.id)
    db.commit()
    return row(p)


@router.patch("/projects/{project_id}", dependencies=[Depends(require_role("org_admin"))])
def update_project(project_id: int, req: UpdateProjectRequest, principal: Principal = Depends(get_principal),
                   db: Session = Depends(get_db)):
    p = _project_for_org(db, project_id, principal.organization_id)
    if req.name is not None:
        p.name = req.name.strip()
    if req.environment is not None:
        p.environment = req.environment.strip()
    if req.remediation_mode is not None:
        p.remediation_mode = req.remediation_mode
    audit(db, principal.username, "project.updated", "project", p.slug, organization_id=principal.organization_id,
          project_id=p.id, remediation_mode=p.remediation_mode)
    db.commit()
    return row(p)


# ---------------- Ingestion Tokens ----------------

@router.get("/projects/{project_id}/tokens")
def list_tokens(project_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _project_for_org(db, project_id, principal.organization_id)
    toks = list(db.scalars(select(IngestionToken).where(IngestionToken.project_id == project_id)
                           .order_by(IngestionToken.created_at.desc())))
    return [row(t, ("token_hash",)) for t in toks]


@router.post("/projects/{project_id}/tokens", status_code=201, dependencies=[Depends(require_role("developer"))])
def create_token(project_id: int, req: CreateTokenRequest, principal: Principal = Depends(get_principal),
                 db: Session = Depends(get_db)):
    _project_for_org(db, project_id, principal.organization_id)
    raw, prefix, th = generate_ingestion_token()
    exp = datetime.now(timezone.utc) + timedelta(days=req.expires_days) if req.expires_days else None
    t = IngestionToken(project_id=project_id, name=req.name.strip(), token_prefix=prefix, token_hash=th,
                       created_by=principal.username, expires_at=exp)
    db.add(t)
    db.flush()
    audit(db, principal.username, "ingestion_token.created", "ingestion_token", prefix,
          organization_id=principal.organization_id, project_id=project_id)
    db.commit()
    return {**row(t, ("token_hash",)), "token": raw, "note": "Copy this token now; it will never be shown again."}


@router.post("/projects/{project_id}/tokens/{token_id}/rotate", dependencies=[Depends(require_role("developer"))])
def rotate_token(project_id: int, token_id: int, principal: Principal = Depends(get_principal),
                 db: Session = Depends(get_db)):
    _project_for_org(db, project_id, principal.organization_id)
    old = db.get(IngestionToken, token_id)
    if not old or old.project_id != project_id:
        raise HTTPException(status_code=404, detail="token not found")
    old.revoked_at = datetime.now(timezone.utc)
    raw, prefix, th = generate_ingestion_token()
    new_tok = IngestionToken(project_id=project_id, name=old.name, token_prefix=prefix, token_hash=th,
                             created_by=principal.username, expires_at=old.expires_at)
    db.add(new_tok)
    db.flush()
    audit(db, principal.username, "ingestion_token.rotated", "ingestion_token", prefix,
          organization_id=principal.organization_id, project_id=project_id, replaced_id=old.id)
    db.commit()
    return {**row(new_tok, ("token_hash",)), "token": raw, "note": "Old token revoked; copy the new token now."}


@router.post("/projects/{project_id}/tokens/{token_id}/revoke", dependencies=[Depends(require_role("developer"))])
def revoke_token(project_id: int, token_id: int, principal: Principal = Depends(get_principal),
                 db: Session = Depends(get_db)):
    _project_for_org(db, project_id, principal.organization_id)
    t = db.get(IngestionToken, token_id)
    if not t or t.project_id != project_id:
        raise HTTPException(status_code=404, detail="token not found")
    t.revoked_at = datetime.now(timezone.utc)
    audit(db, principal.username, "ingestion_token.revoked", "ingestion_token", t.token_prefix,
          organization_id=principal.organization_id, project_id=project_id)
    db.commit()
    return row(t, ("token_hash",))


# ---------------- Integrations ----------------

def _integration_view(i: Integration) -> dict:
    return {**row(i, ("secret_encrypted", "state")), "has_secret": bool(i.secret_encrypted)}


def _integration(db: Session, project_id: int, integration_id: int, org_id: int) -> Integration:
    _project_for_org(db, project_id, org_id)
    item = db.get(Integration, integration_id)
    if not item or item.project_id != project_id:
        raise HTTPException(status_code=404, detail="integration not found")
    return item


@router.get("/projects/{project_id}/integrations")
def list_integrations(project_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _project_for_org(db, project_id, principal.organization_id)
    items = list(db.scalars(select(Integration).where(Integration.project_id == project_id).order_by(Integration.id)))
    return [_integration_view(i) for i in items]


@router.post("/projects/{project_id}/integrations", status_code=201, dependencies=[Depends(require_role("developer"))])
def create_integration(project_id: int, req: CreateIntegrationRequest, principal: Principal = Depends(get_principal),
                       db: Session = Depends(get_db)):
    _project_for_org(db, project_id, principal.organization_id)
    config = req.config
    if req.kind in CONFIGS:
        try:
            config = validate_config(req.kind, req.config, bool(req.secret))
            validate_integration_url(config["url"])
        except (ConnectorError, SSRFError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    item = Integration(project_id=project_id, kind=req.kind, name=req.name.strip(), config=config,
                       secret_encrypted=encrypt(req.secret) if req.secret else None,
                       poll_interval_seconds=req.poll_interval_seconds, enabled=req.enabled)
    db.add(item)
    db.flush()
    audit(db, principal.username, "integration.created", "integration", req.kind,
          organization_id=principal.organization_id, project_id=project_id)
    db.commit()
    return _integration_view(item)


@router.post("/projects/{project_id}/integrations/{integration_id}/test", dependencies=[Depends(require_role("developer"))])
def test_integration(project_id: int, integration_id: int, principal: Principal = Depends(get_principal),
                     db: Session = Depends(get_db)):
    """Connect now and store what the source returns, as a scheduled poll would."""
    item = _integration(db, project_id, integration_id, principal.organization_id)
    if item.kind not in CONFIGS:
        item.last_status, item.last_error, item.last_checked_at = "connected", None, datetime.now(timezone.utc)
        db.commit()
        return {"id": item.id, "kind": item.kind, "ok": True, "status": item.last_status,
                "message": f"{item.kind} configuration saved (push-based ingestion)"}
    res = poll(item.id)
    db.refresh(item)
    return {"id": item.id, "kind": item.kind, "ok": res["ok"], "status": item.last_status, "message": res["message"]}


@router.delete("/projects/{project_id}/integrations/{integration_id}", status_code=204,
               dependencies=[Depends(require_role("developer"))])
def delete_integration(project_id: int, integration_id: int, principal: Principal = Depends(get_principal),
                       db: Session = Depends(get_db)):
    """Remove the connection and its credential. Telemetry already collected is kept."""
    item = _integration(db, project_id, integration_id, principal.organization_id)
    forget_workloads(db, item)
    db.delete(item)
    audit(db, principal.username, "integration.deleted", "integration", item.kind,
          organization_id=principal.organization_id, project_id=project_id)
    db.commit()
