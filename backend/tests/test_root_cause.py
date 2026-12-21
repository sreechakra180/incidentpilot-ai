"""Root-cause analysis: located from measured change, with no failure signatures."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.agents import investigation_agent, rca_agent, remediation_agent
from app.agents.investigation_agent import log_template
from app.database.models import Deployment, Incident, LogRecord, MetricSample, Organization, Project, Service
from app.database.session import session_scope
from app.ml.root_cause import detect_change, rank_root_causes
from app.monitoring.simulator import PROFILES, TelemetrySimulator

TICK = timedelta(seconds=5)


def build_incident(slug: str, primary: str, fault=None, mutate=None, logs=None) -> tuple[int, list[str]]:
    """Play 5 healthy minutes and ~1 faulty minute of telemetry into a fresh project; returns (incident id, scope)."""
    sim = TelemetrySimulator(seed=5)
    start = datetime.now(timezone.utc) - timedelta(minutes=6)
    with session_scope() as db:
        org = Organization(name=slug, slug=slug)
        db.add(org)
        db.flush()
        proj = Project(organization_id=org.id, name="p", slug="default")
        db.add(proj)
        db.flush()
        svc = {n: Service(organization_id=org.id, project_id=proj.id, name=n, display_name=n, kind=p.kind, version=p.version,
                          config=p.config, dependencies=p.dependencies) for n, p in PROFILES.items()}
        db.add_all(svc.values())
        db.flush()
        for i in range(72):
            now = start + i * TICK
            faulty = i >= 60
            if i == 60 and fault:
                sim.inject(fault)
                for ev in sim.drain_events():
                    db.add(Deployment(service_id=svc[ev["service"]].id, version=ev["version"], deployed_at=now,
                                      previous_version=ev["previous_version"], change_summary=ev["summary"]))
            for item in sim.step(now):
                sample = item["sample"]
                if faulty and mutate:
                    mutate(item["service"], sample)
                db.add(MetricSample(service_id=svc[item["service"]].id, timestamp=now, **sample))
                for level, msg in item["logs"]:
                    db.add(LogRecord(service_id=svc[item["service"]].id, timestamp=now, level=level, message=msg))
            if faulty:
                for name, level, msg in logs or []:
                    db.add(LogRecord(service_id=svc[name].id, timestamp=now, level=level, message=msg.format(i=i)))
        inc = Incident(key=f"T-{slug}"[:32], title="t", severity="high", service_id=svc[primary].id, organization_id=org.id,
                       project_id=proj.id, detected_at=start + 61 * TICK)
        db.add(inc)
        db.flush()
        return inc.id, list(PROFILES)


def investigate(incident_id: int, primary: str, scope: list[str]) -> dict:
    state = {"incident_id": incident_id, "service": primary, "scope_services": scope, "evidence": []}
    state |= investigation_agent.run(state)
    state |= rca_agent.run(state)
    return state


@pytest.mark.parametrize("fault,detected_on,cause,category,release", [
    ("db_pool_exhaustion", "api-gateway", "orders-service", "database", "2.4.1"),
    ("memory_leak", "payments-service", "payments-service", "memory", None),
    ("cpu_saturation", "api-gateway", "api-gateway", "compute", None),
    ("bad_deployment", "api-gateway", "payments-service", "application", "3.1.0"),
])
def test_cause_is_located_even_when_the_alert_fires_elsewhere(client, fault, detected_on, cause, category, release):
    inc, scope = build_incident(f"rca-{fault}", detected_on, fault)
    top = investigate(inc, detected_on, scope)["hypotheses"][0]
    assert (top["target_service"], top["category"]) == (cause, category), top
    assert (top["deployment"] or {}).get("version") == release


def test_unfamiliar_failure_is_still_located(client):
    """Nothing in the codebase describes this failure: made-up log text and a metric no demo scenario touches."""
    def fill_disk(service, sample):
        if service == "redis-cache":
            sample["disk"] = 88.0
        if service == "orders-service":
            sample["latency_ms"] = 900.0

    inc, scope = build_incident("rca-novel", "orders-service", mutate=fill_disk,
                                logs=[("redis-cache", "ERROR", "frobnicator segment {i} refused to compact")])
    state = investigate(inc, "orders-service", scope)
    top = state["hypotheses"][0]
    assert (top["target_service"], top["category"]) == ("redis-cache", "disk")
    victim = next(h for h in state["hypotheses"] if h["target_service"] == "orders-service")
    assert victim["category"] == "dependency"
    group = [e for e in state["evidence"] if e["kind"] == "log"]
    assert len(group) == 1 and group[0]["data"]["novelty"] == "new"  # 12 distinct messages, one template


def test_healthy_system_asserts_no_cause(client):
    inc, scope = build_incident("rca-healthy", "orders-service")
    assert investigate(inc, "orders-service", scope)["hypotheses"] == []


def test_hypotheses_cite_only_recorded_evidence_and_queries_leak_no_log_text(client):
    inc, scope = build_incident("rca-cite", "payments-service", "bad_deployment",
                                logs=[("payments-service", "ERROR", "KeyError for customer jane@example.com card {i}")])
    state = investigate(inc, "payments-service", scope)
    known = {e["id"] for e in state["evidence"]}
    for h in state["hypotheses"]:
        assert h["supporting_evidence_ids"] and set(h["supporting_evidence_ids"]) <= known
        assert "jane" not in h["research_query"]
    assert "KeyError" in state["hypotheses"][0]["research_query"] or "AttributeError" in state["hypotheses"][0]["research_query"]


def test_evidence_and_actions_never_cross_projects(client):
    """Two tenants run identically named services; only one of them is failing."""
    healthy, scope = build_incident("rca-tenant-a", "payments-service")
    failing, _ = build_incident("rca-tenant-b", "payments-service", "memory_leak")
    assert investigate(healthy, "payments-service", scope)["hypotheses"] == []
    state = investigate(failing, "payments-service", scope)
    remediation_agent.run(state)
    with session_scope() as db:
        assert db.get(Incident, failing).actions and not db.get(Incident, healthy).actions


def test_blame_follows_the_dependency_graph():
    ts = list(range(0, 200, 5))
    flat, step = [10.0 + (i % 3) for i in range(40)], [10.0 + (i % 3) for i in range(20)] + [400.0] * 20
    small = [10.0 + (i % 3) for i in range(20)] + [60.0] * 20
    changes = {"web": {"latency_ms": detect_change("latency_ms", ts, step, 100)},
               "db": {"latency_ms": detect_change("latency_ms", ts, small, 100)}}
    assert detect_change("latency_ms", ts, flat, 100) is None
    assert rank_root_causes(changes, {})[0].service == "web"  # bigger shift wins without a graph
    ranked = rank_root_causes(changes, {"web": ["db"]})
    assert ranked[0].service == "db" and ranked[1].explained_by == ["db"]


def test_log_template_masks_variables():
    assert log_template("user 42 took 1.5ms id=0xdeadbeef") == log_template("user 7 took 20ms id=0x1f")


def test_evaluation_reports_real_and_synthetic_results_separately(client):
    body = client.get("/api/ml/evaluation").json()
    assert body["dataset"] == "synthetic_labelled_simulator"
    assert {(r["dataset"], r["role"], r["cases"]) for r in body["real"]["results"]} == {
        ("RE1-OB", "development", 125), ("RE1-SS", "held_out", 125)}


def test_a_release_is_compared_with_the_release_before_it():
    onset = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    ago = lambda minutes: onset - timedelta(minutes=minutes)  # noqa: E731
    period = investigation_agent.release_period
    # The baseline leaves out what an earlier, already replaced release did
    assert period([ago(2), ago(7), ago(12)], onset) == (ago(7), ago(2))
    assert period([ago(2), ago(500)], onset) == (ago(30), ago(2))
    assert period([ago(2)], onset) == period([ago(60), ago(90)], onset) == period([], onset) == (ago(30), onset)
