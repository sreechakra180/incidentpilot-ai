"""AGENT 7 — Verification agent: checks whether the incident is resolved after an action."""
from __future__ import annotations

from app.agents.common import set_stage
from app.agents.state import RemediationState
from app.services import recovery_service

AGENT = "verification_agent"


def run(state: RemediationState) -> RemediationState:
    if state.get("execution", {}).get("status") != "succeeded":
        return {"verification": {"recovered": False, "details": "Action did not execute successfully; nothing to verify."}}
    set_stage(state["incident_id"], "verifying", -1, "Collecting post-remediation telemetry", AGENT)
    result = recovery_service.verify(state["incident_id"], state["action_id"], actor=AGENT)
    return {"verification": result, "notes": [result["details"]]}
