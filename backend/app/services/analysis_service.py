"""Runs the LangGraph pipelines and guards against concurrent runs per incident."""
from __future__ import annotations

import threading

from app.core.logging import get_logger
from app.database.models import Incident
from app.database.session import session_scope
from app.services.audit_service import audit

log = get_logger(__name__)
_running: set[int] = set()
_lock = threading.Lock()


def run_investigation(incident_id: int) -> dict:
    from app.agents.orchestrator import investigation_graph

    with _lock:
        if incident_id in _running:
            return {"status": "already_running"}
        _running.add(incident_id)
    try:
        with session_scope() as db:
            inc = db.get(Incident, incident_id)
            if not inc:
                return {"status": "not_found"}
            for a in inc.actions:  # a re-investigation supersedes stale proposals
                if a.status == "proposed":
                    a.status = "rejected"
                    a.result = {"note": "superseded by re-investigation"}
            audit(db, "orchestrator", "investigation.started", "incident", inc.key, incident_id=inc.id)
        final = investigation_graph.invoke({"incident_id": incident_id, "notes": [], "errors": []})
        return {"status": "completed", "hypotheses": len(final.get("hypotheses", [])),
                "recommendations": len(final.get("recommendations", [])), "errors": final.get("errors", [])}
    except Exception as exc:
        log.exception("investigation failed for incident %s", incident_id)
        with session_scope() as db:
            inc = db.get(Incident, incident_id)
            if inc:
                inc.current_stage = "investigation_failed"
                audit(db, "orchestrator", "investigation.failed", "incident", inc.key, incident_id=inc.id, error=str(exc))
        return {"status": "failed", "error": str(exc)}
    finally:
        with _lock:
            _running.discard(incident_id)


def run_remediation(incident_id: int, action_id: int, actor: str) -> dict:
    from app.agents.orchestrator import remediation_graph

    final = remediation_graph.invoke({"incident_id": incident_id, "action_id": action_id, "actor": actor,
                                      "notes": [], "errors": []})
    return {"approved": final.get("approved"), "execution": final.get("execution"),
            "verification": final.get("verification"), "errors": final.get("errors", [])}
