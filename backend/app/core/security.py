"""Security helpers: password hashing, HS256 JWT tokens, ingestion token hashing, and RBAC."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db

ROLE_RANK = {
    "viewer": 1,
    "developer": 2,
    "sre_engineer": 3,
    "org_admin": 4,
    "super_admin": 5,
}


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    candidate = hash_password(password, bytes.fromhex(salt_hex)).split("$")[2]
    return hmac.compare_digest(candidate, digest_hex)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_ingestion_token() -> tuple[str, str, str]:
    """Return (raw_token, token_prefix, token_hash). Raw token is shown once and never stored."""
    raw = "ip_" + secrets.token_urlsafe(32)
    return raw, raw[:10], hash_token(raw)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def create_jwt(payload: dict, ttl_seconds: int) -> str:
    now = int(time.time())
    body = {**payload, "iat": now, "exp": now + ttl_seconds}
    h = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = _b64url_encode(json.dumps(body, separators=(",", ":")).encode())
    sig = hmac.new(get_settings().jwt_secret.encode("utf-8"), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest()
    return f"{h}.{p}.{_b64url_encode(sig)}"


def decode_jwt(token: str) -> dict:
    try:
        h, p, s = token.split(".")
        expected = hmac.new(get_settings().jwt_secret.encode("utf-8"), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url_decode(s), expected):
            raise ValueError("bad signature")
        payload = json.loads(_b64url_decode(p))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("expired")
        return payload
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid token: {exc}") from exc


def create_access_token(user_id: int, username: str, org_id: int | None, role: str, is_super_admin: bool = False) -> str:
    s = get_settings()
    return create_jwt(
        {"sub": str(user_id), "username": username, "org_id": org_id, "role": role,
         "is_super_admin": is_super_admin, "type": "access"},
        s.jwt_access_minutes * 60,
    )


def create_refresh_token(user_id: int, org_id: int | None, jti: str | None = None) -> str:
    s = get_settings()
    token_jti = jti or secrets.token_hex(16)
    return create_jwt(
        {"sub": str(user_id), "org_id": org_id, "jti": token_jti, "type": "refresh"},
        s.jwt_refresh_days * 86400,
    )


def issue_refresh_token(db: Session, user_id: int, org_id: int | None, family_id: str | None = None) -> tuple[str, str]:
    """Create a stateful refresh JWT backed by RefreshToken table for rotation and revocation."""
    from datetime import datetime, timedelta, timezone
    from app.database.models import RefreshToken

    s = get_settings()
    jti = secrets.token_hex(16)
    fam = family_id or secrets.token_hex(16)
    expires = datetime.now(timezone.utc) + timedelta(days=s.jwt_refresh_days)
    db.add(RefreshToken(
        jti=jti,
        family_id=fam,
        user_id=user_id,
        organization_id=org_id,
        expires_at=expires,
    ))
    return create_refresh_token(user_id, org_id, jti=jti), jti


@dataclass
class Principal:
    user_id: int | None
    username: str
    organization_id: int
    role: str
    is_super_admin: bool = False
    authenticated: bool = False


def get_principal(
    authorization: str | None = Header(default=None),
    x_org_id: int | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    """Resolve authenticated JWT principal or fall back to demo org when AUTH_REQUIRED=false."""
    from app.database.models import Organization, OrganizationMember, User

    s = get_settings()
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        payload = decode_jwt(token)
        if payload.get("type") != "access":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token type")
        uid = int(payload["sub"])
        user = db.get(User, uid)
        if not user or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive or not found")
        org_id = x_org_id or payload.get("org_id")
        if user.is_super_admin and org_id:
            return Principal(user.id, user.username, int(org_id), "super_admin", True, True)
        if not org_id:
            mem = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == uid))
            if not mem:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User has no organization")
            return Principal(user.id, user.username, mem.organization_id, mem.role, user.is_super_admin, True)
        mem = db.scalar(select(OrganizationMember).where(
            OrganizationMember.user_id == uid, OrganizationMember.organization_id == int(org_id)))
        if not mem:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden: cross-organization access denied")
        return Principal(user.id, user.username, mem.organization_id, mem.role, user.is_super_admin, True)

    if s.auth_required:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    demo_org = db.scalar(select(Organization).where(Organization.slug == "demo"))
    return Principal(None, "oncall", demo_org.id if demo_org else 1, "org_admin", False, False)


def require_auth(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.authenticated:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bearer token required")
    return principal


def require_role(min_role: str):
    def _check(principal: Principal = Depends(get_principal)) -> Principal:
        if ROLE_RANK.get(principal.role, 0) < ROLE_RANK.get(min_role, 99):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Requires role '{min_role}' or higher")
        return principal
    return _check


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """If APP_API_KEY is set, mutating operations (approve / execute / inject) require it."""
    expected = get_settings().app_api_key
    if expected and not (x_api_key and hmac.compare_digest(x_api_key, expected)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing X-API-Key")
