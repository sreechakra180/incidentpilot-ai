"""Robot/twin telemetry from Cyberwave, normalised for IncidentPilot.

Reads the twin record (`cw.twins.get_raw`) for position and `cw.twins.sensor_status` for sensor
connectivity. In preview/simulation mode this is DIGITAL-TWIN state, stored with
source="cyberwave_twin_state" — it is not a physical sensor reading.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from app.integrations.cyberwave.client import CyberwaveError, cyberwave


def twin_state(twin_uuid: str, retries: int = 2) -> dict:
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            t = cyberwave.call("twins.get_raw", lambda cw: cw.twins.get_raw(twin_uuid))
            break
        except CyberwaveError as exc:  # reconnect once and retry
            last_exc = exc
            cyberwave.reset()
            time.sleep(0.5 * (attempt + 1))
    else:
        raise last_exc  # type: ignore[misc]
    joints = getattr(t, "joint_states", None)
    return {
        "twin_uuid": twin_uuid,
        "name": getattr(t, "name", None),
        "position": {"x": getattr(t, "position_x", None), "y": getattr(t, "position_y", None), "z": getattr(t, "position_z", None)},
        "rotation": {k: getattr(t, f"rotation_{k}", None) for k in ("w", "x", "y", "z")},
        "joint_count": len(joints) if isinstance(joints, (list, dict)) else None,
        "updated_at": str(getattr(t, "updated_at", "") or ""),
        "read_at": datetime.now(timezone.utc).isoformat(),
        "source": "cyberwave_twin_state",
    }


def sensor_status(twin_uuid: str) -> dict | None:
    try:
        return cyberwave.call("twins.sensor_status", lambda cw: cw.twins.sensor_status(twin_uuid))
    except CyberwaveError:
        return None


def normalize(state: dict, sensors: dict | None) -> dict:
    """Map twin state to the PhysicalTelemetry columns. Fields Cyberwave did not report stay None."""
    battery = None
    status = "reachable"
    if isinstance(sensors, dict):
        battery = sensors.get("battery", {}).get("percent") if isinstance(sensors.get("battery"), dict) else None
        status = sensors.get("status") or status
    return {"battery_level": battery, "robot_status": status, "sensor_connected": sensors is not None,
            "data": {"position": state["position"], "rotation": state["rotation"], "sensor_status": sensors,
                     "twin_updated_at": state["updated_at"]}}


def distance(a: dict | None, b: dict | None) -> float | None:
    if not a or not b or any(a.get(k) is None or b.get(k) is None for k in ("x", "y")):
        return None
    return round(((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 + ((a.get("z") or 0) - (b.get("z") or 0)) ** 2) ** 0.5, 3)
