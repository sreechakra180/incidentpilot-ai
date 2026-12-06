"""Shared API dependencies."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app.core.logging import get_logger
from app.core.security import require_api_key  # noqa: F401  (re-exported for routers)
from app.database.session import get_db  # noqa: F401

log = get_logger(__name__)


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")


def since(minutes: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=minutes)


def background(fn, *args, **kwargs) -> None:
    """Run long agent / remediation / robot work off the request thread (shared agent pool)."""
    from app.services.monitoring_engine import monitoring_engine

    def _run():
        try:
            fn(*args, **kwargs)
        except Exception:
            log.exception("background task %s failed", getattr(fn, "__name__", fn))

    monitoring_engine.executor.submit(_run)
