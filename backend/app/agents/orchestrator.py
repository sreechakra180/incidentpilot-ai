"""LangGraph orchestration.

Investigation graph:
  monitoring → investigation → [physical_investigation] → root_cause → olostep_research
  → security → correlation_report → remediation → END (awaiting human approval)

Remediation graph (only after a human approval record exists):
  approval_gate → execute → verify → END
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.agents import (
    detection_agent,
    investigation_agent,
    physical_agent,
    rca_agent,
    remediation_agent,
    research_agent,
    security_agent,
    verification_agent,
)
from app.agents import llm
from app.agents.common import record_evidence, set_stage
from app.agents.state import InvestigationState, RemediationState
from app.core.tracing import tracer
from app.database.models import ApprovalRecord, Incident, InvestigationReport
from app.database.session import session_scope
from app.services import remediation_service


def _traced(name: str, fn):
    def node(state):
        with tracer.start_as_current_span(f"agent.{name}") as span:
            span.set_attribute("incident.id", state.get("incident_id", 0))
            return fn(state)
    return node


def correlation_report(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "correlation", 75, "Correlating internal evidence with external documentation", "correlation_agent")
    hyps = state.get("hypotheses", [])
    corrs = [c.model_dump() for c in rca_agent.correlate(hyps, state.get("external_docs", []), state.get("answers", []))]
    for h in hyps:
        hc = [c for c in corrs if c["hypothesis_id"] == h["id"]]
        h["external_support"] = {v: sum(c["verdict"] == v for c in hc) for v in ("supports", "inconclusive", "does_not_support")}

    top = hyps[0] if hyps else None
    ev = state.get("evidence", [])
    phys = [e for e in ev if e["kind"] == "physical_telemetry"]
    det = (f"Confirmed evidence: {sum(e['kind'] == 'log' for e in ev)} log groups, {sum(e['kind'] == 'metric' for e in ev)} "
           f"metric records, {sum(e['kind'] == 'deployment' for e in ev)} deployments, {sum(e['kind'] == 'kubernetes' for e in ev)} Kubernetes workloads"
           + (f", {len(phys)} physical telemetry records" if phys else "") + ". ")
    if top:
        s = (f"Most likely cause: {top['title']} (confidence {top['confidence']:.2f}, {top['confidence_label']}), "
             f"supported by evidence {', '.join('E%d' % i for i in top['supporting_evidence_ids'][:6])}. ")
        sup = top["external_support"]["supports"]
        s += (f"{sup} external source(s) describe this failure mechanism; they explain it in general and do not prove "
              f"this incident's cause." if sup else "No retrieved external source specifically supports this hypothesis.")
    else:
        s = "No service in scope changed significantly; the root cause is undetermined."
    summary = det + s
    llm_used, model_name = False, None
    llm_out = llm.write_report({
        "evidence": [{k: e[k] for k in ("id", "kind", "service", "title", "content")} for e in ev],
        "hypotheses": [{k: h[k] for k in ("id", "title", "confidence", "supporting_evidence_ids", "missing_signals")} for h in hyps],
        "external_documentation": [{k: d[k] for k in ("hypothesis_id", "url", "credibility", "excerpt")} for d in state.get("external_docs", [])],
        "correlations": corrs,
    }) if hyps else None
    if llm_out:
        summary, llm_used, model_name = llm_out["summary"], True, llm_out["model"]
        for h in hyps:
            if h["id"] in llm_out["reasoning"]:
                h["reasoning"] = llm_out["reasoning"][h["id"]]
    with session_scope() as db:
        db.add(InvestigationReport(
            incident_id=incident_id, summary=summary, root_cause=top["title"] if top else None,
            confidence=top["confidence"] if top else 0.0, hypotheses=hyps, correlations=corrs,
            security_findings=state.get("security_findings", []), llm_used=llm_used, llm_model=model_name,
            notes=[*state.get("notes", []), *[f"error: {e}" for e in state.get("errors", [])]]))
    return {"hypotheses": hyps, "correlations": corrs, "summary": summary, "llm_used": llm_used,
            "notes": [f"Correlation produced {len(corrs)} hypothesis↔source assessments."]}


def build_investigation_graph():
    g = StateGraph(InvestigationState)
    g.add_node("monitoring", _traced("monitoring", detection_agent.run))
    g.add_node("investigation", _traced("investigation", investigation_agent.run))
    g.add_node("physical_investigation", _traced("physical_investigation", physical_agent.run))
    g.add_node("root_cause", _traced("root_cause", rca_agent.run))
    g.add_node("olostep_research", _traced("olostep_research", research_agent.run))
    g.add_node("security", _traced("security", security_agent.run))
    g.add_node("correlation_report", _traced("correlation_report", correlation_report))
    g.add_node("remediation", _traced("remediation", remediation_agent.run))
    g.add_edge(START, "monitoring")
    g.add_edge("monitoring", "investigation")
    g.add_conditional_edges("investigation", physical_agent.applies,
                            {True: "physical_investigation", False: "root_cause"})
    g.add_edge("physical_investigation", "root_cause")
    g.add_edge("root_cause", "olostep_research")
    g.add_edge("olostep_research", "security")
    g.add_edge("security", "correlation_report")
    g.add_edge("correlation_report", "remediation")
    g.add_edge("remediation", END)
    return g.compile()


# ------------------------------ remediation graph ------------------------------

def approval_gate(state: RemediationState) -> RemediationState:
    with session_scope() as db:
        ok = db.query(ApprovalRecord).filter(ApprovalRecord.action_id == state["action_id"],
                                             ApprovalRecord.decision == "approved").first() is not None
    return {"approved": ok, "notes": ["approval verified" if ok else "no human approval on record — execution blocked"]}


def execute(state: RemediationState) -> RemediationState:
    set_stage(state["incident_id"], "executing", -1, f"Executing approved action #{state['action_id']}", "remediation_executor")
    try:
        result = remediation_service.execute(state["action_id"], state.get("actor", "remediation_executor"))
    except remediation_service.RemediationError as exc:
        return {"execution": {"status": "blocked", "error": str(exc)}, "errors": [str(exc)]}
    return {"execution": result}


def build_remediation_graph():
    g = StateGraph(RemediationState)
    g.add_node("approval_gate", approval_gate)
    g.add_node("execute", _traced("execute", execute))
    g.add_node("verify", _traced("verify", verification_agent.run))
    g.add_edge(START, "approval_gate")
    g.add_conditional_edges("approval_gate", lambda s: s["approved"], {True: "execute", False: END})
    g.add_edge("execute", "verify")
    g.add_edge("verify", END)
    return g.compile()


investigation_graph = build_investigation_graph()
remediation_graph = build_remediation_graph()


def add_manual_evidence_note(incident_id: int, text: str) -> None:
    record_evidence(incident_id, "confirmed_evidence", "note", "operator", "Operator note", text)


def incident_exists(incident_id: int) -> bool:
    with session_scope() as db:
        return db.get(Incident, incident_id) is not None
