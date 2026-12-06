"""Cyberwave SDK initialisation, authentication and connectivity checks.

* The key is read from backend configuration (CYBERWAVE_API_KEY) and never logged or returned.
* The SDK client is created with mode="simulation" (the SDK's own default is "live");
  live hardware is never targeted by IncidentPilot.
* Only documented SDK surfaces are used: cw.workspaces, cw.environments, cw.twins, cw.assets,
  cw.agents.control / cw.control, cw.actions.
"""
from __future__ import annotations

import threading
import time

from app.core.config import get_settings
from app.core.logging import get_logger, log_ctx

log = get_logger("cyberwave")


class CyberwaveError(Exception):
    code = "cyberwave_error"


class CyberwaveNotConfigured(CyberwaveError):
    code = "not_configured"


class CyberwaveAuthError(CyberwaveError):
    code = "auth_failed"


class CyberwaveUnavailable(CyberwaveError):
    code = "unavailable"


class SafetyViolation(CyberwaveError):
    code = "safety_violation"


def classify_error(exc: Exception) -> CyberwaveError:
    if isinstance(exc, CyberwaveError):
        return exc
    status = getattr(exc, "status", None) or getattr(exc, "status_code", None)
    text = f"{type(exc).__name__}: {exc}"
    if status in (401, 403) or "401" in text or "403" in text or "Unauthorized" in text or "Forbidden" in text:
        return CyberwaveAuthError("Cyberwave rejected the API key (check scope / workspace / A2A access)")
    if "workspace_required" in text:
        return CyberwaveAuthError("Key covers several workspaces: set CYBERWAVE_WORKSPACE_ID")
    return CyberwaveUnavailable(text[:300])


class CyberwaveService:
    """Lazily-initialised, thread-safe wrapper around one SDK client."""

    def __init__(self, sdk_factory=None):
        self._sdk_factory = sdk_factory  # injectable for tests
        self._cw = None
        self._lock = threading.Lock()
        self.last_check: dict | None = None

    @property
    def configured(self) -> bool:
        return get_settings().cyberwave_configured

    def sdk(self):
        if not self.configured:
            raise CyberwaveNotConfigured("CYBERWAVE_API_KEY is not configured on the server")
        with self._lock:
            if self._cw is None:
                s = get_settings()
                kwargs = dict(api_key=s.cyberwave_api_key, base_url=s.cyberwave_base_url, mode="simulation",
                              user_agent="incidentpilot-ai/1.0")
                if s.cyberwave_workspace_id:
                    kwargs["workspace_id"] = s.cyberwave_workspace_id
                if s.cyberwave_environment_id:
                    kwargs["environment_id"] = s.cyberwave_environment_id
                try:
                    if self._sdk_factory:
                        self._cw = self._sdk_factory(**kwargs)
                    else:
                        from cyberwave import Cyberwave

                        self._cw = Cyberwave(**kwargs)
                except Exception as exc:
                    raise classify_error(exc) from exc
            return self._cw

    def reset(self) -> None:
        with self._lock:
            if self._cw is not None:
                try:
                    self._cw.disconnect()
                except Exception:
                    pass
            self._cw = None

    def call(self, op: str, fn, *args, **kwargs):
        """Run an SDK call with timing, structured logging and error classification."""
        cw = self.sdk()
        t = time.perf_counter()
        try:
            res = fn(cw, *args, **kwargs)
            log_ctx(log, 20, "cyberwave call", op=op, ok=True, ms=round((time.perf_counter() - t) * 1000))
            return res
        except Exception as exc:
            err = classify_error(exc)
            log_ctx(log, 30, "cyberwave call failed", op=op, ok=False, error=err.code,
                    ms=round((time.perf_counter() - t) * 1000))
            raise err from exc

    def check_connection(self) -> dict:
        """Verify authentication + workspace access with a read-only call (cw.workspaces.list())."""
        s = get_settings()
        if not self.configured:
            self.last_check = {"connected": False, "status": "not_configured",
                               "message": "Set CYBERWAVE_API_KEY in backend/.env"}
            return self.last_check
        try:
            workspaces = self.call("workspaces.list", lambda cw: cw.workspaces.list())
            ws = [{"uuid": str(w.uuid), "name": w.name, "slug": getattr(w, "slug", None)} for w in workspaces]
            selected = next((w for w in ws if w["uuid"] == s.cyberwave_workspace_id), ws[0] if len(ws) == 1 else None)
            self.last_check = {"connected": True, "status": "connected", "workspaces": ws, "workspace": selected,
                               "checked_at": time.time()}
        except CyberwaveError as exc:
            self.last_check = {"connected": False, "status": exc.code, "message": str(exc), "checked_at": time.time()}
        return self.last_check


cyberwave = CyberwaveService()
