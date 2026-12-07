"""Tests for authentication, email verification, refresh token rotation/revocation, and org/project/service isolation."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.models import Service
from app.database.session import session_scope
from tests.conftest import register_org


def test_register_verify_email_and_login(client):
    reg = register_org(client, "auth1")
    assert reg["access_token"]
    assert reg["refresh_token"]
    assert reg["user"]["email_verified"] is False
    assert "verification_token" in reg

    # Verify email
    v = client.post("/api/auth/verify-email", json={"token": reg["verification_token"]})
    assert v.status_code == 200
    assert v.json()["status"] == "verified"

    # Unauthenticated /me rejected when AUTH_REQUIRED=true
    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401

    # Login
    login = client.post(
        "/api/auth/login",
        json={"email_or_username": "user_auth1@example.com", "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200
    body = login.json()
    assert body["access_token"]
    assert body["refresh_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["user"]["email_verified"] is True


def test_refresh_rotation_replay_protection_and_logout_revocation(client):
    reg = register_org(client, "rot1")
    access = reg["access_token"]
    r1 = reg["refresh_token"]

    # First refresh succeeds and rotates r1 -> r2
    res1 = client.post("/api/auth/refresh", json={"refresh_token": r1})
    assert res1.status_code == 200, res1.text
    r2 = res1.json()["refresh_token"]
    assert r2 != r1

    # Replaying r1 must fail AND revoke the entire family (including r2)
    replay = client.post("/api/auth/refresh", json={"refresh_token": r1})
    assert replay.status_code == 401

    r2_after_replay = client.post("/api/auth/refresh", json={"refresh_token": r2})
    assert r2_after_replay.status_code == 401

    # Login fresh, then logout -> refresh token is revoked
    login = client.post(
        "/api/auth/login",
        json={"email_or_username": "user_rot1@example.com", "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200
    fresh_access = login.json()["access_token"]
    fresh_refresh = login.json()["refresh_token"]

    out = client.post(
        "/api/auth/logout",
        json={"refresh_token": fresh_refresh},
        headers={"Authorization": f"Bearer {fresh_access}"},
    )
    assert out.status_code == 200
    assert out.json()["status"] == "logged_out"

    after_logout = client.post("/api/auth/refresh", json={"refresh_token": fresh_refresh})
    assert after_logout.status_code == 401


def test_organization_project_and_service_isolation_with_shared_service_names(client):
    org_a = register_org(client, "iso_a")
    org_b = register_org(client, "iso_b")

    hdr_a = {"Authorization": f"Bearer {org_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {org_b['access_token']}"}
    proj_a_id = org_a["default_project"]["id"]
    proj_b_id = org_b["default_project"]["id"]

    # Cross-org project token access blocked
    cross_tok = client.get(f"/api/projects/{proj_a_id}/tokens", headers=hdr_b)
    assert cross_tok.status_code == 404

    # Cross-org X-Org-Id header spoofing blocked
    spoof = client.get("/api/projects", headers={**hdr_b, "X-Org-Id": str(org_a["organization"]["id"])})
    assert spoof.status_code == 403

    # Both orgs enroll an agent using the identical service name "local-app"
    enr_a = client.post(f"/api/projects/{proj_a_id}/agent-enrollment", json={"label": "a"}, headers=hdr_a).json()
    enr_b = client.post(f"/api/projects/{proj_b_id}/agent-enrollment", json={"label": "b"}, headers=hdr_b).json()

    res_a = client.post(
        "/api/agent/enroll",
        json={
            "enrollment_token": enr_a["enrollment_token"],
            "application_name": "local-app",
            "hostname": "host-a",
            "os_platform": "linux",
        },
    )
    assert res_a.status_code == 201, res_a.text

    res_b = client.post(
        "/api/agent/enroll",
        json={
            "enrollment_token": enr_b["enrollment_token"],
            "application_name": "local-app",
            "hostname": "host-b",
            "os_platform": "linux",
        },
    )
    assert res_b.status_code == 201, res_b.text

    # Verify each org only sees its own service
    svcs_a = client.get("/api/services", headers=hdr_a).json()
    svcs_b = client.get("/api/services", headers=hdr_b).json()
    assert len(svcs_a) == 1 and svcs_a[0]["project_id"] == proj_a_id
    assert len(svcs_b) == 1 and svcs_b[0]["project_id"] == proj_b_id

    # Verify composite (project_id, name) uniqueness is still enforced within the same project
    with session_scope() as db:
        existing = db.scalar(select(Service).where(Service.project_id == proj_a_id, Service.name == "local-app"))
        assert existing is not None
        try:
            db.add(
                Service(
                    organization_id=org_a["organization"]["id"],
                    project_id=proj_a_id,
                    name="local-app",
                    display_name="dup",
                    kind="api",
                )
            )
            db.flush()
            assert False, "Expected IntegrityError for duplicate (project_id, name)"
        except IntegrityError:
            db.rollback()
