"""Discovery of workspaces, environments, digital twins and catalog assets.

Discovery is read-only: it never calls `cw.twin(...)` (which can create twins or a
Quickstart Environment). Twins are created only via `provision_missing`, on explicit request,
after checking that a compatible twin does not already exist.
"""
from __future__ import annotations

from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import CyberwaveEnvironment, utcnow
from app.database.session import session_scope
from app.integrations.cyberwave.client import CyberwaveError, SafetyViolation, cyberwave


def _twin_dict(t, registry_by_asset: dict[str, str]) -> dict:
    asset_uuid = str(getattr(t, "asset_uuid", "") or "")
    return {
        "uuid": str(t.uuid), "name": t.name, "slug": getattr(t, "slug", None), "asset_uuid": asset_uuid,
        "registry_id": registry_by_asset.get(asset_uuid),
        "environment_uuid": str(getattr(t, "environment_uuid", "") or ""),
        "position": {"x": getattr(t, "position_x", None), "y": getattr(t, "position_y", None), "z": getattr(t, "position_z", None)},
        "supported_simulation_backends": getattr(t, "supported_simulation_backends", None),
        "capabilities": getattr(t, "capabilities", None),
    }


def resolve_assets() -> dict[str, dict | None]:
    """Look up the robot and camera assets in the catalog by registry id (read-only)."""
    s = get_settings()
    out = {}
    for role, reg in (("robot", s.cyberwave_robot_registry_id), ("camera", s.cyberwave_camera_registry_id)):
        a = cyberwave.call("assets.get_by_registry_id", lambda cw, r=reg: cw.assets.get_by_registry_id(r))
        out[role] = {"uuid": str(a.uuid), "name": a.name, "registry_id": reg} if a else None
    return out


def discover() -> dict:
    """Workspaces → environments → twins. Persists a snapshot in cyberwave_environments."""
    s = get_settings()
    conn = cyberwave.check_connection()
    if not conn.get("connected"):
        return {"connected": False, **conn, "environments": []}
    assets = resolve_assets()
    registry_by_asset = {v["uuid"]: v["registry_id"] for v in assets.values() if v}
    envs = cyberwave.call("environments.list", lambda cw: cw.environments.list())
    # environments.list() also returns public/shared environments of OTHER workspaces; only the
    # caller's own workspaces (from workspaces.list) are eligible for planning, dispatch or provisioning.
    own_ws = {w["uuid"] for w in conn.get("workspaces") or []}
    if s.cyberwave_environment_id:
        envs = [e for e in envs if str(e.uuid) == s.cyberwave_environment_id or getattr(e, "slug", None) == s.cyberwave_environment_id] or envs
    result = []
    for e in envs:
        try:
            twins = cyberwave.call("twins.list", lambda cw, eid=str(e.uuid): cw.twins.list(environment_id=eid))
        except CyberwaveError as exc:
            twins, err = [], str(exc)
        else:
            err = None
        td = [_twin_dict(t, registry_by_asset) for t in twins]
        env = {"uuid": str(e.uuid), "name": e.name, "slug": getattr(e, "slug", None),
               "workspace_uuid": str(getattr(e, "workspace_uuid", "") or ""),
               "has_running_simulation": getattr(e, "has_running_simulation", None),
               "control_plane_access": getattr(e, "control_plane_access", None), "twins": td, "error": err}
        env["own"] = env["workspace_uuid"] in own_ws
        result.append(env)
        with session_scope() as db:
            row = db.scalar(select(CyberwaveEnvironment).where(CyberwaveEnvironment.environment_uuid == env["uuid"]))
            if not row:
                row = CyberwaveEnvironment(environment_uuid=env["uuid"], name=env["name"])
                db.add(row)
            row.name, row.slug, row.workspace_uuid = env["name"], env["slug"], env["workspace_uuid"]
            row.has_running_simulation, row.twins, row.discovered_at = env["has_running_simulation"], td, utcnow()
    return {"connected": True, "workspace": conn.get("workspace"), "workspaces": conn.get("workspaces"),
            "catalog_assets": assets, "environments": result}


def select_targets(discovery: dict) -> dict:
    """Choose the environment + robot twin + camera twin to use, reusing existing twins only."""
    assets = discovery.get("catalog_assets") or {}
    robot_asset = (assets.get("robot") or {}).get("uuid")
    cam_asset = (assets.get("camera") or {}).get("uuid")
    own_envs = [e for e in discovery.get("environments", []) if e.get("own")]
    for env in own_envs:
        robot = next((t for t in env["twins"] if robot_asset and t["asset_uuid"] == robot_asset), None)
        if robot:
            camera = next((t for t in env["twins"] if cam_asset and t["asset_uuid"] == cam_asset), None)
            return {"environment": env, "robot": robot, "camera": camera, "ready": True}
    s = get_settings()
    return {"environment": (own_envs or [None])[0], "robot": None, "camera": None, "ready": False,
            "instructions": [
                f"No twin of '{s.cyberwave_robot_registry_id}' exists in an environment of your own workspace "
                "(twins in other users' shared/public environments are never used).",
                "Option A (dashboard): open your Cyberwave workspace → create or open an environment (e.g. "
                "'IncidentPilot Data Centre') → Add twin → search the catalog for 'Unitree Go2' and "
                f"'{s.cyberwave_camera_registry_id}' → save. Optionally add boxes named 'Server Rack 04' / 'CRAC 02'.",
                "Option B (API): POST /api/cyberwave/twins/provision with {\"confirm\": true} to create the missing "
                "twins in CYBERWAVE_ENVIRONMENT_ID (checks for existing twins first).",
                "Then set CYBERWAVE_ENVIRONMENT_ID in backend/.env and reload the Cyberwave Overview page."]}


def provision_missing(environment_uuid: str) -> dict:
    """Create the robot/camera twins in an existing environment, only if they are missing."""
    disc = discover()
    env = next((e for e in disc.get("environments", []) if e["uuid"] == environment_uuid), None)
    if not env:
        raise CyberwaveError(f"environment {environment_uuid} not found or not accessible")
    if not env.get("own"):
        raise SafetyViolation("refusing to create twins in an environment outside your own workspace")
    created, reused = [], []
    for role, asset in (disc.get("catalog_assets") or {}).items():
        if not asset:
            continue
        existing = next((t for t in env["twins"] if t["asset_uuid"] == asset["uuid"]), None)
        if existing:
            reused.append({"role": role, "twin_uuid": existing["uuid"]})
            continue
        t = cyberwave.call("twins.create", lambda cw, a=asset["uuid"]: cw.twins.create(asset_id=a, environment_id=environment_uuid))
        created.append({"role": role, "twin_uuid": str(t.uuid), "registry_id": asset["registry_id"]})
    return {"created": created, "reused": reused}
