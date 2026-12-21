"""AGENT 6 — Remediation agent: maps hypotheses to ALLOW-LISTED actions only.
Nothing is executed here; every proposal waits for human approval."""
from __future__ import annotations

from sqlalchemy import select

from app.agents.common import record_evidence, set_stage
from app.agents.state import InvestigationState, Recommendation
from app.database.models import Incident, Service
from app.database.session import session_scope
from app.services.registry import simulator
from app.services.remediation_service import RemediationError, propose

AGENT = "remediation_agent"


ADVICE = {
    "database": "Keep replicas × (pool_size + max_overflow) below the database's max_connections minus reserved slots; "
                "ensure sessions are closed (context managers) and set pool_pre_ping / pool_recycle.",
    "memory": "Capture a heap profile before the next restart, compare usage with the container memory limit, and alert at 80%.",
    "compute": "Inspect hot endpoints/workers and increase horizontal replica count or CPU limits.",
    "disk": "Find what is growing (logs, temp files, table bloat), apply retention or rotation, and expand the volume if growth is legitimate.",
    "network": "Compare traffic by client and route; apply rate limits if it is unexpected, or add capacity if it is legitimate.",
    "application": "Inspect the new error messages and slow requests cited as evidence, and the code path they come from.",
    "dependency": "Remediate the failing dependency first; consider a circuit breaker / timeout budget on this service.",
    "image": "Check that the image tag exists and that the namespace has valid imagePullSecrets.",
    "configuration": "Check that every ConfigMap and Secret the pod references exists and has the expected keys.",
    "capacity": "Compare the pod's resource requests, node selectors and taints with free node capacity.",
}


def _plan_for(h: dict, can_act: bool) -> list[tuple[str, str, dict, str]]:
    """(action_type, target, params, reason) per hypothesis — deterministic mapping from the mechanism.
    `can_act`: simulated target and the most likely cause; everything else only gets a recommendation."""
    t, category, release = h["target_service"], h["category"], h.get("deployment")
    ev = ", ".join(f"E{i}" for i in h["supporting_evidence_ids"][:6])
    if category == "physical":
        return [("restore_cooling", t, {},
                 f"Rack telemetry is out of range ({ev}); restoring cooling addresses the cause. Simulated facility only."),
                ("config_recommendation", t, {"recommendation":
                 "Dispatch an on-site check of the CRAC unit and rack airflow (blanking panels, blocked vents); "
                 "consider migrating workloads off the affected rack until inlet temperature is back in range."},
                 f"Physical temperature out of range ({ev}); software actions cannot fix cooling.")]
    out: list[tuple[str, str, dict, str]] = []
    advice = ADVICE[category]
    if release:
        change = f"release {release['previous_version']} → {release['version']}"
        if can_act:
            out.append(("rollback_deployment", t, {}, f"The change began right after {change} ({ev})."))
        else:
            advice = f"Roll back {change}, the most recent change before the incident. {advice}"
    if can_act and category in ("database", "memory"):
        out.append(("restart_service", t, {}, f"Restart releases held connections/memory ({ev}); temporary relief only."))
    if can_act and category == "database":
        out.append(("inspect_db_connection_settings", t, {}, "Confirm pool_size × replicas against the database's max_connections."))
    if can_act and category == "compute":
        replicas = min(10, simulator.services[t].replicas + 2) if t in simulator.services else 4
        out.append(("scale_service", t, {"replicas": replicas}, f"CPU saturated on {t} ({ev}); add capacity."))
    out.append(("config_recommendation", t, {"recommendation": advice}, f"Read-only recommendation based on {ev}."))
    return out


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "remediation_planning", 85, "Mapping hypotheses to allow-listed actions", AGENT)
    recs: list[dict] = []
    errors: list[str] = []
    rank = 1
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        simulated = dict(db.execute(select(Service.name, Service.is_simulated).where(Service.project_id == inc.project_id)).all())
        for i, h in enumerate(state.get("hypotheses", [])):
            if h["confidence"] < 0.2:
                continue
            for atype, target, params, reason in _plan_for(h, i == 0 and simulated.get(h["target_service"], False)):
                try:
                    a = propose(db, inc, atype, target, params, f"[{h['title']}] {reason}", rank, h["id"])
                    recs.append(Recommendation(action_id=a.id, action_type=atype, target_service=target,
                                               risk_level=a.risk_level, hypothesis_id=h["id"]).model_dump())
                    rank += 1
                except RemediationError as exc:
                    errors.append(f"{atype} on {target} rejected by validation: {exc}")
        inc.status = "awaiting_approval" if recs else "investigated"
        titles = {a.id: a.title for a in inc.actions}
    for r in recs:
        record_evidence(incident_id, "recommended_action", "action", "remediation_agent", titles.get(r["action_id"], r["action_type"]),
                        f"Risk {r['risk_level']}; requires human approval.", data=r, service=r["target_service"])
    set_stage(incident_id, "awaiting_approval" if recs else "investigated", 100,
              f"{len(recs)} action(s) proposed; awaiting human approval" if recs else "No safe action to propose", AGENT)
    return {"recommendations": recs, "errors": errors, "notes": [f"Remediation agent proposed {len(recs)} action(s)."]}
