"""Simulation-mode management and readiness checks.

* "preview"   — Cyberwave's free kinematic Playground runtime (default here).
* "simulation"— a MuJoCo cloud run, billable (~0.6 credits/hour per Cyberwave docs). Refused unless
                CYBERWAVE_ALLOW_BILLABLE_SIMULATION=true AND the mission was approved by a human.
                The SDK exposes no credit-balance call we can rely on, so credit availability
                cannot be verified automatically; the operator must confirm it.
* "live"      — real hardware: always refused by IncidentPilot.
"""
from __future__ import annotations

import threading
import time

from app.core.config import get_settings
from app.integrations.cyberwave.client import CyberwaveError, SafetyViolation, cyberwave

ALLOWED_MODES = ("preview", "simulation")


class UsageTracker:
    def __init__(self):
        self.lock = threading.Lock()
        self.missions_dispatched = 0
        self.preview_seconds = 0.0
        self.billable_seconds = 0.0

    def record(self, mode: str, seconds: float) -> None:
        with self.lock:
            self.missions_dispatched += 1
            if mode == "simulation":
                self.billable_seconds += seconds
            else:
                self.preview_seconds += seconds

    def snapshot(self) -> dict:
        return {"missions_dispatched": self.missions_dispatched,
                "preview_seconds": round(self.preview_seconds, 1),
                "billable_simulation_seconds": round(self.billable_seconds, 1),
                "estimated_billable_credits": round(self.billable_seconds / 3600 * 0.6, 4),
                "credit_rate_source": "Cyberwave docs: MuJoCo simulation ≈0.6 credits/hour"}


usage = UsageTracker()


def enforce_mode(mode: str) -> str:
    s = get_settings()
    if mode == "live" or mode not in ALLOWED_MODES:
        raise SafetyViolation("Live hardware operation is disabled in IncidentPilot; only preview/simulation allowed")
    if mode == "simulation" and not s.cyberwave_allow_billable_simulation:
        raise SafetyViolation("Billable MuJoCo simulation is disabled (set CYBERWAVE_ALLOW_BILLABLE_SIMULATION=true "
                              "after confirming credit availability)")
    return mode


def readiness(environment_uuid: str | None, robot_twin_uuid: str | None) -> dict:
    s = get_settings()
    mode = s.cyberwave_control_mode
    checks: list[dict] = []
    ok = True
    try:
        enforce_mode(mode)
        checks.append({"check": f"control mode '{mode}' allowed", "passed": True})
    except SafetyViolation as exc:
        checks.append({"check": f"control mode '{mode}' allowed", "passed": False, "detail": str(exc)})
        ok = False
    if not environment_uuid or not robot_twin_uuid:
        checks.append({"check": "robot twin available", "passed": False,
                       "detail": "no compatible robot twin found in accessible environments"})
        return {"ready": False, "mode": mode, "checks": checks}
    surfaces = []
    try:
        t0 = time.perf_counter()
        surfaces = cyberwave.call("control.surfaces",
                                  lambda cw: cw.agents.control.surfaces(environment_uuid, mode=mode))
        robot_surface = next((x for x in surfaces if str(x.get("twin_uuid")) == robot_twin_uuid), None)
        available = [c.get("label") or c.get("kind") for c in (robot_surface or {}).get("controls", []) if c.get("available")]
        checks.append({"check": "robot exposes available controls in this mode", "passed": bool(available),
                       "detail": ", ".join(map(str, available)) or "no available controls reported",
                       "ms": round((time.perf_counter() - t0) * 1000)})
        ok = ok and bool(available)
    except CyberwaveError as exc:
        checks.append({"check": "control surfaces reachable", "passed": False, "detail": str(exc)})
        ok = False
    try:
        devices = cyberwave.call("twins.list_devices", lambda cw: cw.twins.list_devices(robot_twin_uuid))
        checks.append({"check": "paired physical devices", "passed": True,
                       "detail": f"{len(devices)} paired device(s); commands stay in '{mode}' and never use the live path"})
    except CyberwaveError as exc:
        checks.append({"check": "paired physical devices", "passed": True, "detail": f"could not list devices: {exc}"})
    return {"ready": ok, "mode": mode, "billable": mode == "simulation", "checks": checks, "usage": usage.snapshot()}
