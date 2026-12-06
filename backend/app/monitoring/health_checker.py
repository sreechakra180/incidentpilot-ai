"""Health checks for backend dependencies and service status derivation."""
from __future__ import annotations

from app.core.config import get_settings
from app.database.session import check_db
from app.services.cache import cache


def dependency_health() -> dict:
    s = get_settings()
    return {
        "database": "up" if check_db() else "down",
        "redis": cache.status(),
        "olostep": "configured" if s.olostep_configured else "not_configured",
        "llm": "configured" if s.llm_configured else "not_configured",
        "cyberwave": "configured" if s.cyberwave_configured else "not_configured",
    }


def derive_status(recent_flags: list[bool]) -> str:
    """Service status from the most recent anomaly flags (newest last)."""
    if not recent_flags:
        return "healthy"
    tail = recent_flags[-5:]
    ratio = sum(tail) / len(tail)
    if ratio >= 0.8:
        return "down" if len(tail) >= 5 else "degraded"
    if ratio > 0:
        return "degraded"
    return "healthy"
