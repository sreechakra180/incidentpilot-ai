"""Cyberwave Physical AI endpoints (simulation-first, approval-gated)."""
from __future__ import annotations

import time
from importlib import metadata

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import background, get_db, not_found, require_api_key
from app.core.config import get_settings
from app.database.models import CyberwaveEnvironment, InspectionEvidence, InspectionMission, PhysicalAsset, PhysicalTelemetry, RobotInspection
from app.integrations.cyberwave import camera, inspection, simulation, telemetry, twin_manager
from app.integrations.cyberwave.client import CyberwaveError, cyberwave
from app.schemas import InspectionDecisionRequest, InspectionPlanRequest, ProvisionRequest, row
from app.services.audit_service import audit

router = APIRouter(prefix="/api/cyberwave", tags=["cyberwave"])
_disc_cache: dict = {"at": 0.0, "value": None}
DISCOVERY_TTL_S = 30
ROBOT_ASSET_KEY = "robot-go2-01"


def _discovery(refresh: bool = False) -> dict:
    if refresh or not _disc_cache["value"] or time.time() - _disc_cache["at"] > DISCOVERY_TTL_S:
        _disc_cache["value"], _disc_cache["at"] = twin_manager.discover(), time.time()
    return _disc_cache["value"]


def _sdk_version() -> str | None:
    try:
        return metadata.version("cyberwave")
    except metadata.PackageNotFoundError:
        return None


@router.get("/status")
def status(refresh: bool = False):
    """Authentication check (read-only workspaces.list) + safety configuration. Never returns the token."""
    s = get_settings()
    conn = cyberwave.check_connection() if refresh or not cyberwave.last_check else cyberwave.last_check
    return {"configured": s.cyberwave_configured, "connection": conn, "sdk_version": _sdk_version(),
            "safety": {"control_mode": s.cyberwave_control_mode, "allowed_modes": list(simulation.ALLOWED_MODES),
                       "billable_simulation_allowed": s.cyberwave_allow_billable_simulation,
                       "live_hardware_allowed": False, "max_move_m": s.cyberwave_max_move_m,
                       "approval_required": True, "a2a_enabled": s.cyberwave_a2a_enabled},
            "usage": simulation.usage.snapshot()}


@router.get("/environments")
def environments(refresh: bool = False, db: Session = Depends(get_db)):
    if not get_settings().cyberwave_configured:
        stored = [row(e) for e in db.scalars(select(CyberwaveEnvironment))]
        return {"connected": False, "status": "not_configured", "message": "Set CYBERWAVE_API_KEY in backend/.env",
                "environments": [], "previously_discovered": stored}
    d = _discovery(refresh)
    if not d.get("connected"):
        return d
    envs = d["environments"]
    return {**d, "environments": [e for e in envs if e.get("own")],
            "shared_environments": [{"name": e["name"], "slug": e["slug"], "twins": len(e["twins"])} for e in envs if not e.get("own")],
            "note": "Only environments in your own workspace are used for inspections. Shared/public environments "
                    "of other workspaces are listed for reference and never receive commands."}


@router.get("/twins")
def twins(refresh: bool = False):
    disc = _discovery(refresh) if get_settings().cyberwave_configured else {"connected": False, "environments": []}
    if not disc.get("connected"):
        return {"connected": False, "twins": [], "selection": None,
                "message": disc.get("message") or "Cyberwave not connected"}
    sel = twin_manager.select_targets(disc)
    return {"connected": True,
            "twins": [{**t, "environment": e["name"], "environment_uuid": e["uuid"]}
                      for e in disc["environments"] if e.get("own") for t in e["twins"]],
            "selection": {"ready": sel["ready"], "environment": (sel.get("environment") or {}).get("name"),
                          "robot": sel.get("robot"), "camera": sel.get("camera"), "instructions": sel.get("instructions")}}


def _robot_asset(db: Session, twin_uuid: str, registry_id: str) -> PhysicalAsset:
    a = db.scalar(select(PhysicalAsset).where(PhysicalAsset.asset_key == ROBOT_ASSET_KEY))
    if not a:
        a = PhysicalAsset(asset_key=ROBOT_ASSET_KEY, name="Inspection robot (Unitree Go2 twin)", kind="robot",
                          zone="hall-b", is_simulated=True, thresholds={}, hosted_services=[])
        db.add(a)
    a.cyberwave_twin_uuid, a.cyberwave_registry_id = twin_uuid, registry_id
    return a


@router.get("/telemetry")
def robot_telemetry(db: Session = Depends(get_db)):
    """Robot twin state read from Cyberwave (stored as source=cyberwave_twin_state). Unknown fields stay null."""
    if not get_settings().cyberwave_configured:
        return {"connected": False, "robot": None, "message": "Set CYBERWAVE_API_KEY in backend/.env"}
    disc = _discovery()
    if not disc.get("connected"):
        return {"connected": False, "robot": None, "message": disc.get("message")}
    sel = twin_manager.select_targets(disc)
    if not sel["ready"]:
        return {"connected": True, "robot": None, "instructions": sel.get("instructions")}
    robot = sel["robot"]
    try:
        state = telemetry.twin_state(robot["uuid"])
    except CyberwaveError as exc:
        return {"connected": True, "robot": None, "error": str(exc)}
    norm = telemetry.normalize(state, telemetry.sensor_status(robot["uuid"]))
    asset = _robot_asset(db, robot["uuid"], get_settings().cyberwave_robot_registry_id)
    db.flush()
    db.add(PhysicalTelemetry(asset_id=asset.id, source="cyberwave_twin_state", battery_level=norm["battery_level"],
                             robot_status=norm["robot_status"], sensor_connected=norm["sensor_connected"],
                             data=norm["data"]))
    db.commit()
    return {"connected": True, "robot": {**robot, "state": state, **norm},
            "observation_type": "simulated_observation",
            "note": "Digital-twin state from Cyberwave in preview/simulation mode, not a real-world reading."}


@router.post("/inspection/plan", status_code=201, dependencies=[Depends(require_api_key)])
def plan(req: InspectionPlanRequest, db: Session = Depends(get_db)):
    """Prepare a mission. Nothing is dispatched; status becomes awaiting_approval or blocked (with reason)."""
    mid = inspection.plan_mission(req.asset_key, req.incident_id, req.requested_by, req.distance_m, req.channel)
    return _mission(db, mid)


@router.post("/inspection/approve", dependencies=[Depends(require_api_key)])
def approve(req: InspectionDecisionRequest, db: Session = Depends(get_db)):
    inspection.decide(req.mission_id, req.approver, req.decision, req.comment)
    if req.decision == "approved":
        background(inspection.execute, req.mission_id, req.approver)
    return _mission(db, req.mission_id)


@router.get("/inspection")
def missions(status: str | None = None, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    stmt = select(InspectionMission).order_by(InspectionMission.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(InspectionMission.status.in_(status.split(",")))
    assets = {a.id: a.name for a in db.scalars(select(PhysicalAsset))}
    return [{**row(m), "asset": assets.get(m.asset_id)} for m in db.scalars(stmt)]


def _mission(db: Session, mission_id: int) -> dict:
    db.expire_all()
    m = db.get(InspectionMission, mission_id)
    if not m:
        raise not_found("mission")
    ri = db.scalar(select(RobotInspection).where(RobotInspection.mission_id == m.id))
    asset = db.get(PhysicalAsset, m.asset_id) if m.asset_id else None
    return {**row(m), "asset": asset.name if asset else None, "inspection": row(ri)}


@router.get("/inspection/{mission_id}")
def mission(mission_id: int, db: Session = Depends(get_db)):
    return _mission(db, mission_id)


@router.get("/inspection/{mission_id}/evidence")
def mission_evidence(mission_id: int, db: Session = Depends(get_db)):
    if not db.get(InspectionMission, mission_id):
        raise not_found("mission")
    evs = db.scalars(select(InspectionEvidence).where(InspectionEvidence.mission_id == mission_id).order_by(InspectionEvidence.id))
    return [{**row(e, ("file_path",)), "has_file": bool(e.file_path),
             "frame_url": f"/api/cyberwave/inspection/{mission_id}/frame/{e.id}" if e.file_path else None} for e in evs]


@router.get("/inspection/{mission_id}/frame/{evidence_id}")
def mission_frame(mission_id: int, evidence_id: int, db: Session = Depends(get_db)):
    e = db.get(InspectionEvidence, evidence_id)
    path = camera.frame_path(e.file_path) if e and e.mission_id == mission_id else None
    if not path:
        raise not_found("frame")
    return FileResponse(path)


@router.post("/inspection/{mission_id}/cancel", dependencies=[Depends(require_api_key)])
def cancel(mission_id: int):
    return inspection.cancel(mission_id, "oncall")


@router.post("/twins/provision", dependencies=[Depends(require_api_key)])
def provision(req: ProvisionRequest, db: Session = Depends(get_db)):
    """Create the Go2 / camera twins in an existing environment only if missing. Needs explicit confirm=true."""
    if not req.confirm:
        raise HTTPException(400, "Set confirm=true to create twins in your Cyberwave environment")
    env = req.environment_uuid or get_settings().cyberwave_environment_id
    if not env:
        raise HTTPException(400, "environment_uuid (or CYBERWAVE_ENVIRONMENT_ID) is required")
    res = twin_manager.provision_missing(env)
    audit(db, "oncall", "cyberwave.twins_provisioned", "cyberwave_environment", env, **res)
    db.commit()
    _disc_cache["value"] = None
    return res
