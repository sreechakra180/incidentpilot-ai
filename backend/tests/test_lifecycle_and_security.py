"""Tests for agent lifecycle, telemetry ingestion, anomaly detection, investigation, remediation, recovery, and SSRF."""
from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest

from app.core.ssrf import SSRFError, _is_forbidden_ip, validate_public_url
from tests.conftest import register_org


def test_ssrf_protection():
    assert _is_forbidden_ip("127.0.0.1") is True
    assert _is_forbidden_ip("10.0.0.5") is True
    assert _is_forbidden_ip("169.254.169.254") is True
    assert _is_forbidden_ip("::1") is True
    assert _is_forbidden_ip("64:ff9b::127.0.0.1") is True
    assert _is_forbidden_ip("64:ff9b::169.254.169.254") is True
    assert _is_forbidden_ip("8.8.8.8") is False

    for bad in ("file:///etc/passwd", "http://localhost:8000/api/health", "http://127.0.0.1/admin", "http://169.254.169.254/latest/meta-data/"):
        with pytest.raises(SSRFError):
            validate_public_url(bad)


def test_full_agent_and_incident_lifecycle(client):
    org = register_org(client, "life1")
    hdr = {"Authorization": f"Bearer {org['access_token']}"}
    proj_id = org["default_project"]["id"]

    # 1. Agent one-time enrollment
    enr = client.post(
        f"/api/projects/{proj_id}/agent-enrollment",
        json={"label": "pytest-agent", "application_name": "checkout-svc"},
        headers=hdr,
    )
    assert enr.status_code == 201
    enr_token = enr.json()["enrollment_token"]

    enrolled = client.post(
        "/api/agent/enroll",
        json={
            "enrollment_token": enr_token,
            "application_name": "checkout-svc",
            "hostname": "pytest-node-1",
            "os_platform": "linux",
            "runtime": "python",
        },
    )
    assert enrolled.status_code == 201, enrolled.text
    agent_id = enrolled.json()["agent_id"]
    agent_refresh = enrolled.json()["refresh_token"]

    # Enrollment token cannot be reused
    reuse = client.post(
        "/api/agent/enroll",
        json={
            "enrollment_token": enr_token,
            "application_name": "checkout-svc",
            "hostname": "pytest-node-2",
            "os_platform": "linux",
        },
    )
    assert reuse.status_code == 401

    # Agent refresh
    ref = client.post("/api/agent/refresh", json={"refresh_token": agent_refresh})
    assert ref.status_code == 200
    agent_hdr = {"Authorization": f"Bearer {ref.json()['access_token']}"}

    # 2. Telemetry ingestion: 30 baseline + 5 spike samples + ERROR logs
    now = time.time()
    baseline = [
        {
            "service_name": "checkout-svc",
            "timestamp": datetime.fromtimestamp(now - (30 - i) * 10, tz=timezone.utc).isoformat(),
            "cpu": 25.0 + (i % 3),
            "memory": 40.0 + (i % 2),
            "latency_ms": 45.0 + (i % 5),
            "error_rate": 0.1,
            "db_connections": 10.0,
            "disk_io": 15.0,
            "network": 20.0,
        }
        for i in range(30)
    ]
    b_res = client.post("/api/ingest/metrics", json={"metrics": baseline}, headers=agent_hdr)
    assert b_res.status_code == 202, b_res.text

    spike = [
        {
            "service_name": "checkout-svc",
            "timestamp": datetime.fromtimestamp(now - (5 - i), tz=timezone.utc).isoformat(),
            "cpu": 97.5,
            "memory": 94.0,
            "latency_ms": 2400.0,
            "error_rate": 28.0,
            "db_connections": 190.0,
            "disk_io": 88.0,
            "network": 95.0,
        }
        for i in range(5)
    ]
    s_res = client.post("/api/ingest/metrics", json={"metrics": spike}, headers=agent_hdr)
    assert s_res.status_code == 202, s_res.text
    s_body = s_res.json()
    assert s_body["anomalies_detected"] >= 3
    assert len(s_body["opened_incidents"]) >= 1
    inc_id = s_body["opened_incidents"][0]

    l_res = client.post(
        "/api/ingest/logs",
        json={
            "logs": [
                {"service_name": "checkout-svc", "level": "ERROR", "message": "OutOfMemoryError: heap space exhausted"},
                {"service_name": "checkout-svc", "level": "ERROR", "message": "HTTP 500 Internal Server Error"},
            ]
        },
        headers=agent_hdr,
    )
    assert l_res.status_code == 202

    # 3. AI investigation (deterministic fallback when ANTHROPIC_API_KEY is unset/unfunded)
    inv = client.post(f"/api/incidents/{inc_id}/investigate", json={}, headers=hdr)
    assert inv.status_code == 202

    detail = None
    for _ in range(30):
        time.sleep(0.25)
        r = client.get(f"/api/incidents/{inc_id}", headers=hdr)
        assert r.status_code == 200
        d = r.json()
        if d.get("report") and d.get("actions"):
            detail = d
            break
    assert detail is not None, "Investigation did not produce report and proposed actions"
    assert detail["report"]["llm_used"] is False  # deterministic fallback, never fabricated LLM output
    action_id = detail["actions"][0]["id"]

    # 4. Approve remediation (sets executed_at), then ingest fresh healthy telemetry
    app_res = client.post(
        f"/api/incidents/{inc_id}/approve",
        json={
            "action_id": action_id,
            "approver": "pytest-sre",
            "decision": "approved",
            "comment": "Approved in pytest",
            "execute": True,
        },
        headers=hdr,
    )
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["action"]["status"] in ("approved", "executing", "succeeded")

    time.sleep(0.3)
    after_ts = time.time()
    healthy = [
        {
            "service_name": "checkout-svc",
            "timestamp": datetime.fromtimestamp(after_ts + 1 + i, tz=timezone.utc).isoformat(),
            "cpu": 25.0,
            "memory": 40.0,
            "latency_ms": 46.0,
            "error_rate": 0.1,
            "db_connections": 10.0,
            "disk_io": 15.0,
            "network": 20.0,
        }
        for i in range(5)
    ]
    h_res = client.post("/api/ingest/metrics", json={"metrics": healthy}, headers=agent_hdr)
    assert h_res.status_code == 202

    # 5. Wait for automatic recovery verification triggered by remediation
    vers = []
    for _ in range(60):
        time.sleep(0.5)
        vr = client.get(f"/api/incidents/{inc_id}/verify", headers=hdr)
        assert vr.status_code == 200
        vers = vr.json()
        if vers:
            break
    assert len(vers) >= 1, "Expected automatic recovery verification after remediation"
    assert vers[0]["recovered"] is True, vers[0]

    # 6. Agent revocation
    rev = client.post(f"/api/projects/{proj_id}/agents/{agent_id}/revoke", json={}, headers=hdr)
    assert rev.status_code == 200
    rejected = client.post("/api/ingest/metrics", json={"metrics": healthy[:1]}, headers=agent_hdr)
    assert rejected.status_code == 401
