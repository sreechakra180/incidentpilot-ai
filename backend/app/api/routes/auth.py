"""Authentication routes: registration, login, JWT refresh, current user."""
from __future__ import annotations

import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import (
    Principal,
    create_access_token,
    decode_jwt,
    hash_password,
    hash_token,
    issue_refresh_token,
    require_auth,
    verify_password,
)
from app.database.models import Organization, OrganizationMember, Project, RefreshToken, User
from app.database.session import get_db
from app.services.audit_service import audit
from app.services.cache import cache

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _auth_rate_limit(request: Request, action: str, limit: int = 20) -> None:
    ip = request.client.host if request.client else "unknown"
    key = f"ratelimit:auth:{action}:{ip}:{int(time.time() // 60)}"
    count = int(cache.get(key) or 0) + 1
    cache.set(key, count, ttl=65)
    if count > limit:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many authentication attempts; try again shortly")


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return s[:48] or "org"


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=256)
    username: str = Field(min_length=2, max_length=64)
    full_name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=8, max_length=128)
    organization_name: str | None = Field(default=None, max_length=128)


class LoginRequest(BaseModel):
    email_or_username: str = Field(min_length=2, max_length=256)
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


class VerifyEmailRequest(BaseModel):
    token: str


class ResendVerificationRequest(BaseModel):
    email: str


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=128)
    onboarding_completed: bool | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/register", status_code=201)
def register(req: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    _auth_rate_limit(request, "register", limit=15)
    email = req.email.strip().lower()
    if db.scalar(select(User).where((User.email == email) | (User.username == req.username.strip()))):
        raise HTTPException(status_code=409, detail="User with this email or username already exists")

    verify_raw = secrets.token_urlsafe(24)
    user = User(
        username=req.username.strip(),
        email=email,
        full_name=req.full_name.strip(),
        role="org_admin",
        is_active=True,
        email_verified=False,
        verification_token_hash=hash_token(verify_raw),
        password_hash=hash_password(req.password),
    )
    db.add(user)
    db.flush()

    org_name = (req.organization_name or f"{req.full_name.strip()}'s Org").strip()
    base_slug = _slugify(org_name)
    slug = base_slug
    idx = 1
    while db.scalar(select(Organization).where(Organization.slug == slug)):
        idx += 1
        slug = f"{base_slug}-{idx}"

    org = Organization(name=org_name, slug=slug, plan="free")
    db.add(org)
    db.flush()

    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="org_admin"))
    proj = Project(organization_id=org.id, name="Default Application", slug="default", environment="production",
                   remediation_mode="read_only")
    db.add(proj)
    db.flush()

    audit(db, user.username, "user.registered", "organization", org.slug, organization_id=org.id, project_id=proj.id)
    refresh_jwt, _ = issue_refresh_token(db, user.id, org.id)
    db.commit()

    from app.core.config import get_settings

    resp = {
        "access_token": create_access_token(user.id, user.username, org.id, "org_admin", user.is_super_admin),
        "refresh_token": refresh_jwt,
        "token_type": "bearer",
        "user": {"id": user.id, "username": user.username, "email": user.email, "full_name": user.full_name,
                 "role": "org_admin", "email_verified": user.email_verified,
                 "onboarding_completed": bool(user.onboarding_completed)},
        "organization": {"id": org.id, "name": org.name, "slug": org.slug},
        "default_project": {"id": proj.id, "name": proj.name, "slug": proj.slug},
    }
    if get_settings().environment != "production":
        resp["verification_token"] = verify_raw
    return resp


@router.post("/verify-email")
def verify_email(req: VerifyEmailRequest, db: Session = Depends(get_db)):
    th = hash_token(req.token.strip())
    user = db.scalar(select(User).where(User.verification_token_hash == th))
    if not user:
        raise HTTPException(status_code=400, detail="Invalid verification token")
    user.email_verified = True
    user.verification_token_hash = None
    audit(db, user.username, "user.email_verified", "user", str(user.id))
    db.commit()
    return {"status": "verified", "email": user.email}


@router.post("/resend-verification")
def resend_verification(req: ResendVerificationRequest, request: Request, db: Session = Depends(get_db)):
    from app.core.config import get_settings

    _auth_rate_limit(request, "resend", limit=10)
    user = db.scalar(select(User).where(User.email == req.email.strip().lower()))
    out: dict = {"status": "if_account_exists_verification_sent"}
    if user and not user.email_verified:
        raw = secrets.token_urlsafe(24)
        user.verification_token_hash = hash_token(raw)
        db.commit()
        if get_settings().environment != "production":
            out["verification_token"] = raw
    return out


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


@router.post("/logout")
def logout(
    req: LogoutRequest | None = None,
    principal: Principal = Depends(require_auth),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    if req and req.refresh_token:
        try:
            payload = decode_jwt(req.refresh_token)
            jti = payload.get("jti")
            if jti:
                rt = db.scalar(select(RefreshToken).where(RefreshToken.jti == jti, RefreshToken.user_id == principal.user_id))
                if rt:
                    for fam_tok in db.scalars(select(RefreshToken).where(
                        RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None)
                    )):
                        fam_tok.revoked_at = now
        except HTTPException:
            pass
    elif principal.user_id:
        for tok in db.scalars(select(RefreshToken).where(
            RefreshToken.user_id == principal.user_id, RefreshToken.revoked_at.is_(None)
        )):
            tok.revoked_at = now
    audit(db, principal.username, "user.logout", "user", str(principal.user_id), organization_id=principal.organization_id)
    db.commit()
    return {"status": "logged_out"}


@router.post("/login")
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)):
    _auth_rate_limit(request, "login", limit=30)
    ident = req.email_or_username.strip()
    user = db.scalar(select(User).where((User.email == ident.lower()) | (User.username == ident)))
    if not user or not user.password_hash or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    memberships = list(db.scalars(select(OrganizationMember).where(OrganizationMember.user_id == user.id)))
    primary = memberships[0] if memberships else None
    org_id = primary.organization_id if primary else None
    role = "super_admin" if user.is_super_admin else (primary.role if primary else "viewer")
    audit(db, user.username, "user.login", "user", str(user.id), organization_id=org_id)
    refresh_jwt, _ = issue_refresh_token(db, user.id, org_id)
    db.commit()

    return {
        "access_token": create_access_token(user.id, user.username, org_id, role, user.is_super_admin),
        "refresh_token": refresh_jwt,
        "token_type": "bearer",
        "user": {"id": user.id, "username": user.username, "email": user.email, "full_name": user.full_name,
                 "role": role, "onboarding_completed": bool(user.onboarding_completed)},
        "organization_id": org_id,
    }


@router.post("/refresh")
def refresh(req: RefreshRequest, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    payload = decode_jwt(req.refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    jti = payload.get("jti")
    if not jti:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    rt = db.scalar(select(RefreshToken).where(RefreshToken.jti == jti))
    if not rt:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token not recognized")
    if rt.revoked_at is not None:
        # Replay protection: revoke all tokens in the same family on reuse of a rotated/revoked token
        for fam_tok in db.scalars(select(RefreshToken).where(
            RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None)
        )):
            fam_tok.revoked_at = now
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked or replayed")
    exp = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

    uid = int(payload["sub"])
    user = db.get(User, uid)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    org_id = payload.get("org_id")
    mem = db.scalar(select(OrganizationMember).where(
        OrganizationMember.user_id == uid, OrganizationMember.organization_id == org_id)) if org_id else None
    role = "super_admin" if user.is_super_admin else (mem.role if mem else "viewer")

    # Rotate refresh token
    new_refresh, new_jti = issue_refresh_token(db, user.id, org_id, family_id=rt.family_id)
    rt.revoked_at = now
    rt.replaced_by_jti = new_jti
    db.commit()

    return {
        "access_token": create_access_token(user.id, user.username, org_id, role, user.is_super_admin),
        "refresh_token": new_refresh,
        "token_type": "bearer",
    }


@router.get("/me")
def me(principal: Principal = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.get(User, principal.user_id)
    memberships = list(db.scalars(select(OrganizationMember).where(OrganizationMember.user_id == principal.user_id)))
    orgs = []
    for m in memberships:
        o = db.get(Organization, m.organization_id)
        if o:
            orgs.append({"id": o.id, "name": o.name, "slug": o.slug, "plan": o.plan, "role": m.role})
    return {
        "user": {"id": user.id, "username": user.username, "email": user.email, "full_name": user.full_name,
                 "email_verified": user.email_verified, "onboarding_completed": bool(user.onboarding_completed),
                 "is_super_admin": user.is_super_admin},
        "active_organization_id": principal.organization_id,
        "role": principal.role,
        "organizations": orgs,
    }


@router.patch("/me")
def update_me(req: UpdateProfileRequest, principal: Principal = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.get(User, principal.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if req.full_name is not None:
        user.full_name = req.full_name.strip()
    if req.onboarding_completed is not None:
        user.onboarding_completed = req.onboarding_completed
    audit(db, user.username, "user.profile_updated", "user", str(user.id), organization_id=principal.organization_id)
    db.commit()
    return {
        "user": {"id": user.id, "username": user.username, "email": user.email, "full_name": user.full_name,
                 "email_verified": user.email_verified, "onboarding_completed": bool(user.onboarding_completed),
                 "is_super_admin": user.is_super_admin},
    }


@router.post("/change-password")
def change_password(req: ChangePasswordRequest, principal: Principal = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.get(User, principal.user_id)
    if not user or not user.password_hash or not verify_password(req.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    user.password_hash = hash_password(req.new_password)
    audit(db, user.username, "user.password_changed", "user", str(user.id), organization_id=principal.organization_id)
    db.commit()
    return {"status": "password_updated"}
