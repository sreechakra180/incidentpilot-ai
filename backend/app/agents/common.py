"""Shared helpers for agents: evidence persistence and stage tracking."""
from __future__ import annotations

from datetime import datetime

from app.agents.state import Evidence
from app.database.models import EvidenceRecord, Incident, utcnow
from app.database.session import session_scope
from app.services.audit_service import audit


def record_evidence(incident_id: int, classification: str, kind: str, source: str, title: str,
                    content: str, data: dict | None = None, observed_at: datetime | None = None,
                    service: str | None = None) -> Evidence:
    with session_scope() as db:
        rec = EvidenceRecord(incident_id=incident_id, classification=classification, kind=kind, source=source,
                             title=title[:256], content=content, data={**(data or {}), "service": service},
                             observed_at=observed_at)
        db.add(rec)
        db.flush()
        return Evidence(id=rec.id, classification=classification, kind=kind, service=service, source=source,
                        title=rec.title, content=content,
                        observed_at=observed_at.isoformat() if observed_at else None, data=data or {})


def set_stage(incident_id: int, stage: str, progress: int, message: str, agent: str,
              status: str | None = None) -> None:
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        if not inc:
            return
        inc.current_stage = stage
        inc.investigation_progress = max(inc.investigation_progress or 0, progress) if progress >= 0 else inc.investigation_progress
        if status:
            inc.status = status
        inc.stage_log = [*(inc.stage_log or []),
                         {"stage": stage, "agent": agent, "message": message, "at": utcnow().isoformat()}]
        audit(db, agent, f"stage:{stage}", "incident", inc.key, incident_id=inc.id, message=message)
