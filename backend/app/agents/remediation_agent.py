"""AGENT 6 — Remediation agent: maps hypotheses to ALLOW-LISTED actions only.
Nothing is executed here; every proposal waits for human approval."""
from __future__ import annotations

from app.agents.common import record_evidence, set_stage
from app.agents.state import InvestigationState, Recommendation
from app.database.models import Incident, Service
from app.database.session import session_scope
from app.services.registry import simulator
from app.services.remediation_service import RemediationError, propose

AGENT = "remediation_agent"


def _plan_for(h: dict, primary: str) -> list[tuple[str, str, dict, str]]:
    """(action_type, target, params, reason) per hypothesis — deterministic mapping."""
    t = h["target_service"]
    ev = ", ".join(f"E{i}" for i in h["supporting_evidence_ids"][:6])
    hid = h["id"]
    if hid == "connection_leak_after_deploy":
        d = h["deployment"]
        return [("rollback_deployment", d["service"], {},
                 f"Connection usage rose after release {d['version']} ({ev}); rolling back removes the suspected leak."),
                ("restart_service", d["service"], {}, f"Restart releases leaked connections immediately ({ev}); temporary relief only.")]
    if hid == "db_pool_exhaustion":
        out = []
        if h.get("deployment"):
            d = h["deployment"]
            out.append(("rollback_deployment", d["service"], {},
                        f"Pool exhaustion began after release {d['version']} ({ev})."))
        out += [("restart_service", t, {}, f"Recycle the exhausted pool on {t} ({ev}); temporary relief only."),
                ("inspect_db_connection_settings", t, {}, "Confirm pool_size × replicas against PostgreSQL max_connections."),
                ("config_recommendation", t, {"recommendation":
                    "Keep replicas × (pool_size + max_overflow) below PostgreSQL max_connections minus reserved slots; "
                    "ensure sessions are closed (context managers) and set pool_pre_ping / pool_recycle."},
                 "Prevents recurrence; based on the configuration evidence and official pool documentation.")]
        return out
    if hid == "memory_leak":
        return [("restart_service", t, {}, f"Restart clears leaked memory ({ev}); the leak itself still needs a code fix."),
                ("config_recommendation", t, {"recommendation":
                    "Capture a heap profile before the next restart and set a memory limit alert at 80%."}, "Prevents recurrence.")]
    if hid == "cpu_saturation":
        replicas = min(10, simulator.services[t].replicas + 2) if t in simulator.services else 4
        return [("scale_service", t, {"replicas": replicas}, f"CPU and latency elevated on {t} ({ev}); add capacity."),
                ("config_recommendation", t, {"recommendation":
                    "Inspect hot endpoints/workers and increase horizontal replica count or CPU limits."},
                 "Safe read-only recommendation when automated scaling is gated.")]
    if hid == "deployment_regression":
        d = h["deployment"]
        return [("rollback_deployment", d["service"], {}, f"Errors began after release {d['version']} ({ev})."),
                ("config_recommendation", primary, {"recommendation":
                    f"Review release {d['version']} diff and roll back if error rates persist."},
                 "Safe read-only recommendation.")]
    if hid == "downstream_dependency":
        return [("config_recommendation", primary, {"recommendation":
                 "Remediate the failing dependency first; consider a circuit breaker / timeout budget on this service."},
                 "This service is a victim of a downstream failure; fix the dependency incident.")]
    if hid == "rack_overheating":
        return [("restore_cooling", t, {},
                 f"Rack inlet temperature out of range while the CRAC unit reports degraded output ({ev}); "
                 "restoring cooling addresses the cause. Simulated facility only."),
                ("config_recommendation", t, {"recommendation":
                 "Dispatch an on-site check of the CRAC unit and rack airflow (blanking panels, blocked vents); "
                 "consider migrating workloads off the affected rack until inlet temperature is back in range."},
                 f"Physical temperature out of range ({ev}); software actions cannot fix cooling.")]
    return []


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "remediation_planning", 85, "Mapping hypotheses to allow-listed actions", AGENT)
    recs: list[dict] = []
    errors: list[str] = []
    rank = 1
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        for h in state.get("hypotheses", []):
            if h["confidence"] < 0.2:
                continue
            for atype, target, params, reason in _plan_for(h, state["service"]):
                try:
                    a = propose(db, inc, atype, target, params, f"[{h['title']}] {reason}", rank, h["id"])
                    recs.append(Recommendation(action_id=a.id, action_type=atype, target_service=target,
                                               risk_level=a.risk_level, hypothesis_id=h["id"]).model_dump())
                    rank += 1
                except RemediationError as exc:
                    errors.append(f"{atype} on {target} rejected by validation: {exc}")
        if not recs and state.get("hypotheses"):
            top = state["hypotheses"][0]
            try:
                a = propose(
                    db, inc, "config_recommendation", state["service"],
                    {"recommendation": f"Investigate '{top['title']}' on {state['service']}: inspect recent errors, resource limits, and dependencies."},
                    f"[{top['title']}] Safe advisory remediation generated from confirmed incident signals.",
                    rank, top["id"],
                )
                recs.append(Recommendation(action_id=a.id, action_type="config_recommendation",
                                           target_service=state["service"], risk_level=a.risk_level,
                                           hypothesis_id=top["id"]).model_dump())
            except RemediationError as exc:
                errors.append(f"fallback config_recommendation rejected: {exc}")
        inc.status = "awaiting_approval" if recs else "investigated"
        titles = {a.id: a.title for a in inc.actions}
    for r in recs:
        record_evidence(incident_id, "recommended_action", "action", "remediation_agent", titles.get(r["action_id"], r["action_type"]),
                        f"Risk {r['risk_level']}; requires human approval.", data=r, service=r["target_service"])
    set_stage(incident_id, "awaiting_approval" if recs else "investigated", 100,
              f"{len(recs)} action(s) proposed; awaiting human approval" if recs else "No safe action to propose", AGENT)
    return {"recommendations": recs, "errors": errors, "notes": [f"Remediation agent proposed {len(recs)} action(s)."]}
