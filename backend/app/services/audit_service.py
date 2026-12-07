"""Audit trail: every agent step and human decision is recorded."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.database.models import AuditLog


def audit(db: Session, actor: str, action: str, entity_type: str, entity_id=None,
          incident_id: int | None = None, organization_id: int | None = None,
          project_id: int | None = None, **details) -> AuditLog:
    entry = AuditLog(actor=actor, action=action, entity_type=entity_type,
                     entity_id=None if entity_id is None else str(entity_id),
                     incident_id=incident_id, organization_id=organization_id,
                     project_id=project_id, details=details)
    db.add(entry)
    return entry
