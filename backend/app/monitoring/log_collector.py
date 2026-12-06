"""Log collection and querying. Logs come from the simulator (labelled) or the real backend."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import LogRecord, Service

ERROR_LEVELS = ("ERROR", "FATAL", "CRITICAL")


def store_logs(db: Session, service: Service, entries: list[tuple[str, str]], ts: datetime, simulated: bool) -> None:
    for level, msg in entries:
        db.add(LogRecord(service_id=service.id, timestamp=ts, level=level, message=msg, is_simulated=simulated))


def query_logs(db: Session, service_ids: list[int] | None = None, since: datetime | None = None,
               levels: tuple[str, ...] | None = None, limit: int = 200) -> list[LogRecord]:
    stmt = select(LogRecord).order_by(LogRecord.timestamp.desc()).limit(limit)
    if service_ids:
        stmt = stmt.where(LogRecord.service_id.in_(service_ids))
    if since:
        stmt = stmt.where(LogRecord.timestamp >= since)
    if levels:
        stmt = stmt.where(LogRecord.level.in_(levels))
    return list(db.scalars(stmt))
