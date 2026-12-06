"""Camera observations via `cw.twins.get_latest_frame` (documented as
GET /api/v1/twins/{uuid}/latest-frame). Unavailability is reported, never faked.
In Playground/preview mode no camera frames are rendered (Cyberwave docs: frames need a MuJoCo
run or a live camera driver), so `unavailable` is the expected outcome there."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.core.config import BACKEND_DIR
from app.integrations.cyberwave.client import CyberwaveError, cyberwave

FRAME_DIR = BACKEND_DIR / "data" / "inspections"


def capture(camera_twin_uuid: str | None, mission_id: int, sensor_id: str | None = None) -> dict:
    if not camera_twin_uuid:
        return {"available": False, "reason": "No camera twin in the selected environment."}
    try:
        res = cyberwave.call("twins.get_latest_frame",
                             lambda cw: cw.twins.get_latest_frame(camera_twin_uuid, sensor_id=sensor_id, return_headers=True))
    except CyberwaveError as exc:
        return {"available": False, "reason": f"Camera frame unavailable: {exc}"}
    data, headers = res if isinstance(res, tuple) else (res, {})
    if not data:
        return {"available": False, "reason": "Cyberwave returned an empty frame."}
    FRAME_DIR.mkdir(parents=True, exist_ok=True)
    captured = datetime.now(timezone.utc)
    path = FRAME_DIR / f"mission-{mission_id}-{captured.strftime('%Y%m%dT%H%M%S')}.jpg"
    path.write_bytes(data)
    pulled = str({k.lower(): v for k, v in (headers or {}).items()}.get("x-frame-pulled", "unknown")).lower()
    return {"available": True, "file_path": str(path), "bytes": len(data), "captured_at": captured,
            "camera_twin_uuid": camera_twin_uuid, "sensor_id": sensor_id, "freshly_pulled": pulled,
            "note": "Frame returned by Cyberwave for the camera twin. Whether it shows the rack depends on the scene."}


def frame_path(p: str | None) -> Path | None:
    if not p:
        return None
    path = Path(p).resolve()
    return path if path.is_file() and FRAME_DIR.resolve() in path.parents else None
