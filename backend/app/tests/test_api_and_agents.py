"""API contract + end-to-end agent pipeline on the simulated environment (external services not configured)."""
import pytest
from sqlalchemy import select

from app.database.models import EvidenceRecord, Incident, InvestigationReport
from app.database.session import session_scope
from app.services import analysis_service
from app.services.monitoring_engine import monitoring_engine


@pytest.fixture
def no_auto_dispatch(monkeypatch):
    calls = []
    monkeypatch.setattr(monitoring_engine, "dispatch_investigation", lambda i: calls.append(i))
    return calls


def ticks(n):
    for _ in range(n):
        monitoring_engine.tick()


def test_health_and_services(client):
    h = client.get("/api/health").json()
    assert h["dependencies"]["database"] == "up"
    assert h["dependencies"]["olostep"] == "not_configured"
    names = {s["name"]: s for s in client.get("/api/services").json()}
    assert names["incidentpilot-backend"]["data_source"] == "real_host_psutil"
    assert names["orders-service"]["data_source"] == "simulated"


def test_settings_and_health_never_leak_secrets(client, settings_env):
    settings_env(OLOSTEP_API_KEY="olostep_TOPSECRET123", CYBERWAVE_API_KEY="cw_TOPSECRET456", LLM_API_KEY="sk-ant-TOPSECRET")
    for path in ("/api/settings", "/api/health", "/api/cyberwave/status", "/api/olostep/status", "/api/dashboard/overview"):
        assert "TOPSECRET" not in client.get(path).text, path


def test_structured_errors(client):
    r = client.get("/api/incidents/999999")
    assert r.status_code == 404
    r = client.post("/api/olostep/search", json={"query": "postgres too many clients"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "olostep_not_configured"
    assert client.post("/api/simulation/inject", json={"scenario": "nope"}).status_code == 400


def test_api_key_guards_mutations(client, settings_env, fresh_sim):
    settings_env(APP_API_KEY="letmein")
    assert client.post("/api/simulation/inject", json={"scenario": "memory_leak"}).status_code == 401
    r = client.post("/api/simulation/inject", json={"scenario": "memory_leak"}, headers={"X-API-Key": "letmein"})
    assert r.status_code == 200
    assert client.get("/api/incidents").status_code == 200  # reads stay open


def test_metrics_endpoint_and_prometheus(client):
    ticks(1)
    m = client.get("/api/metrics?minutes=5").json()
    assert "orders-service" in m["series"] and "incidentpilot-backend" in m["series"]
    assert m["series"]["incidentpilot-backend"][-1]["is_simulated"] is False
    assert "incidentpilot_service_metric" in client.get("/metrics").text


def test_db_pool_exhaustion_pipeline(client, fresh_sim, no_auto_dispatch):
    client.post("/api/simulation/inject", json={"scenario": "db_pool_exhaustion"})
    ticks(10)
    assert no_auto_dispatch, "an incident should have been opened by ML detection"
    with session_scope() as db:
        inc_ids = [i for i in no_auto_dispatch if db.get(Incident, i).service.name in ("orders-service", "postgres-primary", "api-gateway")]
    assert inc_ids
    inc_id = inc_ids[0]
    assert analysis_service.run_investigation(inc_id)["status"] == "completed"
    with session_scope() as db:
        rep = db.scalar(select(InvestigationReport).where(InvestigationReport.incident_id == inc_id))
        ev_ids = {e.id for e in db.scalars(select(EvidenceRecord).where(EvidenceRecord.incident_id == inc_id))}
        classes = {e.classification for e in db.scalars(select(EvidenceRecord).where(EvidenceRecord.incident_id == inc_id))}
    assert rep and rep.hypotheses
    top = rep.hypotheses[0]
    assert "pool" in top["title"].lower() or "connection" in top["title"].lower()
    for h in rep.hypotheses:  # hypotheses may cite only persisted evidence
        assert set(h["supporting_evidence_ids"]) <= ev_ids
    assert "external_documentation" not in classes  # Olostep not configured → nothing invented
    assert not rep.llm_used
    d = client.get(f"/api/incidents/{inc_id}").json()
    assert d["actions"] and all(a["status"] == "proposed" and a["requires_approval"] for a in d["actions"])

    # Human approves the top action; remediation graph executes and verifies.
    action = sorted(d["actions"], key=lambda a: a["rank"])[0]
    r = client.post(f"/api/incidents/{inc_id}/approve",
                    json={"action_id": action["id"], "approver": "oncall", "decision": "approved", "execute": False})
    assert r.status_code == 200 and r.json()["action"]["status"] == "approved"
    out = analysis_service.run_remediation(inc_id, action["id"], "oncall")
    assert out["execution"] and out["verification"] is not None
    assert client.get(f"/api/incidents/{inc_id}/verify").json()


def test_physical_overheat_pipeline(client, fresh_sim, no_auto_dispatch):
    r = client.post("/api/simulation/inject", json={"scenario": "rack_overheating"})
    assert r.status_code == 200
    ticks(10)
    phys = client.get("/api/physical/incidents").json()
    assert phys, "physical incident expected"
    p = phys[0]
    assert "Server Rack 04" in p["title"] and p["is_simulated"]
    assert "payments-service" in p["hosted_services"]
    assert analysis_service.run_investigation(p["id"])["status"] == "completed"
    d = client.get(f"/api/incidents/{p['id']}").json()
    assert "overheat" in d["report"]["root_cause"].lower()
    tele = [e for e in d["evidence"] if e["kind"] == "physical_telemetry"]
    assert tele and all(e["data"]["observation_type"] == "simulated_sensor_observation" for e in tele)
    assert any("CYBERWAVE_API_KEY is not configured" in n for n in d["report"]["notes"])
    # a facility is not a software workload: only the rack recommendation may target it
    assert all(a["action_type"] == "config_recommendation" for a in d["actions"] if a["target_service"] == "dc1-facility")
    top = sorted(d["actions"], key=lambda a: a["rank"])[0]
    assert top["action_type"] == "config_recommendation" and top["target_service"] == "dc1-facility"
    assert all(a["status"] == "proposed" for a in d["actions"])  # nothing executes without approval
    assert client.post("/api/physical/cooling/restore").json()["restored"] is True


def test_ml_endpoints(client):
    st = client.get("/api/ml/status").json()
    assert st["models"]["orders-service"]["source"] == "simulated_baseline"
    ev = client.get("/api/ml/evaluation?service=orders-service").json()
    assert ev["dataset"] == "synthetic_labelled_simulator" and "not production" in ev["disclaimer"]
    r = client.post("/api/ml/anomaly-detection", json={"service": "orders-service", "samples": [
        {"cpu": 30, "memory": 50, "disk": 40, "network": 10, "latency_ms": 5000, "error_rate": 40, "db_connections": 30}]})
    assert r.status_code == 200 and r.json()["detections"][0]["is_anomaly"]
    assert client.post("/api/ml/anomaly-detection", json={"service": "orders-service", "samples": [{"bogus": 1}]}).status_code == 422
