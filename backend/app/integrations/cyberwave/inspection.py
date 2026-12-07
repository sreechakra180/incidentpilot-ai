"""AI-assisted, simulation-first robot inspection workflow.

plan    → templated instruction (allow-listed, bounded distance) + numeric target computed by IncidentPilot
          (current twin position ± distance on x) → cw.agents.control.resolve_route("navigation", inputs={"position"})
          (deterministic, no LLM, never executes) → only a bounded `goto` action is kept → `awaiting_approval`
approve → human decision recorded (approval_status, approved_by) → audit
execute → re-check safety → record twin position → cw.control.dispatch(ONE action, confirmed=True, mode)
          → cw.actions.wait → record twin position again → motion verified only if the measured
          displacement is non-trivial → camera frame if available → evidence + RobotInspection
cancel  → stops IncidentPilot tracking; A2A tasks get CancelTask. The control API in SDK 0.7.x
          exposes no emergency stop, which is reported as unavailable.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import (
    InspectionEvidence,
    InspectionMission,
    PhysicalAsset,
    RobotInspection,
)
from app.database.session import session_scope
from app.integrations.cyberwave import a2a, camera, simulation, telemetry, twin_manager
from app.integrations.cyberwave.client import CyberwaveError, SafetyViolation, cyberwave
from app.services.audit_service import audit

log = get_logger(__name__)

# Allow-listed mission templates. Only these instructions can ever be sent to Cyberwave.
MISSION_TEMPLATES = {
    "walk_to_inspection_point": "Walk forward {distance:.1f} meters toward the {asset} inspection point, then stop.",
}
ALLOWED_ACTION_KINDS_HINT = ("move", "navigation", "locomotion", "relative", "walk", "route", "pose")
MIN_VERIFIED_DISPLACEMENT_M = 0.1


class MissionError(ValueError):
    pass


def _hist(m: InspectionMission, event: str, **data) -> None:
    m.history = [*(m.history or []), {"at": datetime.now(timezone.utc).isoformat(), "event": event, **data}]


def _evidence(db, m: InspectionMission, kind: str, otype: str, title: str, content: str = "", **kw) -> None:
    db.add(InspectionEvidence(mission_id=m.id, kind=kind, observation_type=otype, title=title, content=content, **kw))


def plan_mission(asset_key: str, incident_id: int | None, actor: str, distance_m: float = 1.0,
                 channel: str = "control_agent") -> int:
    s = get_settings()
    if not 0 < distance_m <= s.cyberwave_max_move_m:
        raise MissionError(f"distance must be within (0, {s.cyberwave_max_move_m}] m")
    if channel not in ("control_agent", "a2a"):
        raise MissionError("channel must be control_agent or a2a")
    if channel == "a2a" and not s.cyberwave_a2a_enabled:
        raise MissionError("A2A dispatch is disabled (CYBERWAVE_A2A_ENABLED=false)")
    mode = simulation.enforce_mode(s.cyberwave_control_mode)
    with session_scope() as db:
        asset = db.query(PhysicalAsset).filter(PhysicalAsset.asset_key == asset_key).first()
        if not asset:
            raise MissionError(f"unknown asset '{asset_key}'")
        instruction = MISSION_TEMPLATES["walk_to_inspection_point"].format(distance=distance_m, asset=asset.name)
        m = InspectionMission(incident_id=incident_id, asset_id=asset.id, instruction=instruction, distance_m=distance_m,
                              mode=mode, channel=channel, status="planned", approval_status="pending")
        db.add(m)
        db.flush()
        _hist(m, "created", actor=actor)
        audit(db, actor, "inspection.planned", "inspection_mission", m.id, incident_id=incident_id, asset=asset_key)
        mission_id = m.id

    # Discover targets and ask Cyberwave's control agent for a plan (does not execute anything).
    try:
        disc = twin_manager.discover()
        if not disc.get("connected"):
            raise CyberwaveError(disc.get("message") or "Cyberwave not connected")
        targets = twin_manager.select_targets(disc)
        if not targets["ready"]:
            return _block(mission_id, "No compatible robot twin available", {"instructions": targets.get("instructions")})
        env, robot, cam = targets["environment"], targets["robot"], targets["camera"]
        ready = simulation.readiness(env["uuid"], robot["uuid"])
        plan = {"readiness": ready}
        if channel == "control_agent":
            start = telemetry.twin_state(robot["uuid"])["position"]
            target = bounded_target(start, distance_m)
            cw_plan = cyberwave.call("control.resolve_route", lambda cw: cw.agents.control.resolve_route(
                env["uuid"], "navigation", robot["uuid"], inputs={"position": target}, mode=mode))
            offered = cw_plan.get("dispatchable_actions") or []
            actions = [a for a in offered if is_bounded_goto(a, start, distance_m)]
            plan.update({"planner": "cyberwave_route_resolver (deterministic, no LLM)",
                         "summary": f"Navigate robot twin from ({start['x']:.2f}, {start['y']:.2f}) to "
                                    f"({target[0]:.2f}, {target[1]:.2f}): {distance_m:.1f} m straight line.",
                         "start_position": start, "target_position": target,
                         "warnings": cw_plan.get("warnings", []),
                         "missing_requirements": cw_plan.get("missing_requirements", []),
                         "requires_confirmation": cw_plan.get("requires_confirmation"),
                         "readiness_reported": cw_plan.get("readiness"), "plan_id": cw_plan.get("plan_id"),
                         "dispatchable_actions": actions[:1],  # IncidentPilot dispatches at most ONE action
                         "actions_offered": len(offered)})
        else:
            plan.update({"summary": "A2A task: Cyberwave plans and dispatches after approval.",
                         "store_id": (env.get("slug") or env["uuid"]).split("/")[-1]})
    except (CyberwaveError, SafetyViolation) as exc:
        return _block(mission_id, str(exc), {})

    with session_scope() as db:
        m = db.get(InspectionMission, mission_id)
        m.environment_uuid, m.robot_twin_uuid = env["uuid"], robot["uuid"]
        m.camera_twin_uuid = cam["uuid"] if cam else None
        m.plan = plan
        blocked = channel == "control_agent" and (not plan["dispatchable_actions"] or plan["missing_requirements"])
        m.status = "blocked" if blocked else "awaiting_approval"
        if blocked:
            m.error = "Cyberwave plan has no dispatchable action or reports missing requirements"
        _hist(m, "planned", status=m.status, environment=env["name"], robot=robot["name"])
        _evidence(db, m, "plan", "platform_response", "Cyberwave navigation route plan" if channel == "control_agent" else "A2A plan",
                  str(plan.get("summary") or ""), data={k: v for k, v in plan.items() if k != "readiness"})
        audit(db, "cyberwave", "inspection.plan_ready" if not blocked else "inspection.blocked", "inspection_mission", m.id,
              incident_id=m.incident_id)
    return mission_id


def bounded_target(start: dict, distance_m: float) -> list[float]:
    """Target on the x axis, moving back toward the origin so repeated demos stay in a small area."""
    x, y, z = (float(start.get(k) or 0.0) for k in ("x", "y", "z"))
    return [x - distance_m if x > distance_m / 2 else x + distance_m, y, z]


def is_bounded_goto(action: dict, start: dict, distance_m: float) -> bool:
    """Accept only a navigation `goto` whose target lies within distance_m of the start position."""
    payload = action.get("payload") or {}
    pos = payload.get("position")
    if action.get("kind") != "navigation_command" or payload.get("command") != "goto" or not isinstance(pos, list) or len(pos) < 2:
        return False
    d = telemetry.distance(start, {"x": pos[0], "y": pos[1], "z": pos[2] if len(pos) > 2 else start.get("z")})
    return d is not None and d <= distance_m + 0.01


def _block(mission_id: int, reason: str, data: dict) -> int:
    with session_scope() as db:
        m = db.get(InspectionMission, mission_id)
        m.status, m.error = "blocked", reason
        m.plan = {**(m.plan or {}), **data}
        _hist(m, "blocked", reason=reason)
        _evidence(db, m, "note", "unavailable", "Inspection cannot be planned", reason, data=data)
        audit(db, "cyberwave", "inspection.blocked", "inspection_mission", m.id, incident_id=m.incident_id, reason=reason)
    return mission_id


def decide(mission_id: int, approver: str, decision: str, comment: str = "") -> InspectionMission:
    if decision not in ("approved", "rejected"):
        raise MissionError("decision must be approved or rejected")
    with session_scope() as db:
        m = db.get(InspectionMission, mission_id)
        if not m:
            raise MissionError("mission not found")
        if m.status != "awaiting_approval":
            raise MissionError(f"mission is '{m.status}'; only awaiting_approval missions can be decided")
        m.approval_status = decision
        m.status = decision
        m.approved_by, m.approved_at = approver, datetime.now(timezone.utc)
        _hist(m, f"human_{decision}", approver=approver, comment=comment)
        audit(db, approver, f"inspection.{decision}", "inspection_mission", m.id, incident_id=m.incident_id, comment=comment)
        return m


def execute(mission_id: int, actor: str) -> dict:
    s = get_settings()
    with session_scope() as db:
        m = db.get(InspectionMission, mission_id)
        if not m or m.status != "approved" or m.approval_status != "approved" or not m.approved_by:
            raise MissionError("mission is not approved by a human; refusing to dispatch")
        simulation.enforce_mode(m.mode)  # re-check at dispatch time
        m.status = "dispatching"
        _hist(m, "dispatching", actor=actor, mode=m.mode)
        audit(db, actor, "inspection.dispatching", "inspection_mission", m.id, incident_id=m.incident_id, mode=m.mode)
        snap = {k: getattr(m, k) for k in ("environment_uuid", "robot_twin_uuid", "camera_twin_uuid", "mode", "channel",
                                           "instruction", "plan")}
    started = time.monotonic()
    before = after = None
    outcome: dict = {}
    try:
        before = telemetry.twin_state(snap["robot_twin_uuid"])
        if snap["channel"] == "a2a":
            res = a2a.send_task(snap["instruction"], snap["plan"]["store_id"], timeout_s=s.cyberwave_mission_timeout_s,
                                message_id=f"incidentpilot-mission-{mission_id}")
            _set_ref(mission_id, res.get("task_id"), "running")
            ok = res.get("state") == "TASK_STATE_COMPLETED"
            outcome = {"platform_status": res.get("state"), "summary": res.get("summary"), "robots": res.get("robots")}
        else:
            action = snap["plan"]["dispatchable_actions"][0]
            disp = cyberwave.call("control.dispatch", lambda cw: cw.control.dispatch(
                snap["environment_uuid"], action, confirmed=True, mode=snap["mode"], plan_id=snap["plan"].get("plan_id")))
            action_id = disp.get("action_id")
            _set_ref(mission_id, action_id, "running")
            final = cyberwave.call("actions.wait", lambda cw: cw.actions.wait(
                action_id, twin_uuid=snap["robot_twin_uuid"], timeout=s.cyberwave_mission_timeout_s,
                raise_on_failure=False)) if action_id else {"status": "no_action_id", "dispatch": disp}
            ok = final.get("status") == "completed"
            outcome = {"platform_status": final.get("status"), "message": final.get("message"), "dispatch": disp}
        time.sleep(1.0)
        after = telemetry.twin_state(snap["robot_twin_uuid"])
    except (CyberwaveError, SafetyViolation, KeyError, IndexError) as exc:
        ok, outcome = False, {"error": str(exc)}
    elapsed = time.monotonic() - started
    simulation.usage.record(snap["mode"], elapsed)

    disp_m = telemetry.distance(before and before["position"], after and after["position"])
    motion_verified = disp_m is not None and disp_m >= MIN_VERIFIED_DISPLACEMENT_M
    cam = camera.capture(snap["camera_twin_uuid"], mission_id)
    with session_scope() as db:
        m = db.get(InspectionMission, mission_id)
        if m.status == "cancelled":
            ok = False
        m.status = "completed" if ok else ("cancelled" if m.status == "cancelled" else "failed")
        if not ok and not m.error:
            m.error = outcome.get("error") or f"platform status: {outcome.get('platform_status')}"
        _hist(m, m.status, platform=outcome.get("platform_status"), displacement_m=disp_m, motion_verified=motion_verified)
        _evidence(db, m, "action_status", "platform_response", f"Cyberwave reported: {outcome.get('platform_status')}",
                  str(outcome.get("message") or outcome.get("summary") or outcome.get("error") or ""), data=outcome)
        sim_label = "simulated_observation"  # preview/simulation twin state is never a real-world observation
        _evidence(db, m, "robot_state", sim_label, "Robot twin position before/after",
                  f"Measured displacement {disp_m} m ({'verified motion' if motion_verified else 'motion NOT verified'}). "
                  "A successful command response alone is not treated as proof of movement.",
                  asset_ref=snap["robot_twin_uuid"], captured_at=datetime.now(timezone.utc),
                  data={"before": before, "after": after, "displacement_m": disp_m})
        if cam["available"]:
            # Frames come from a simulated camera twin, so they are simulated observations by definition.
            _evidence(db, m, "camera_frame", "simulated_observation", "Camera frame from simulated camera twin",
                      cam["note"], file_path=cam["file_path"], asset_ref=cam["camera_twin_uuid"],
                      captured_at=cam["captured_at"], data={k: v for k, v in cam.items() if k not in ("captured_at",)})
        else:
            _evidence(db, m, "camera_frame", "unavailable", "Camera observation unavailable", cam["reason"])
        summary = (f"Mission {m.status} in Cyberwave '{m.mode}' mode. Twin displacement {disp_m} m "
                   f"({'motion verified from twin telemetry' if motion_verified else 'motion not verified'}). "
                   f"Camera: {'frame captured' if cam['available'] else 'unavailable'}. All observations are from the "
                   f"digital twin in simulation, not from a physical robot.")
        db.add(RobotInspection(mission_id=m.id, position_before=before and before["position"],
                               position_after=after and after["position"], displacement_m=disp_m,
                               motion_verified=motion_verified, camera_available=cam["available"], summary=summary))
        audit(db, actor, f"inspection.{m.status}", "inspection_mission", m.id, incident_id=m.incident_id,
              motion_verified=motion_verified, displacement_m=disp_m)
        incident_id = m.incident_id
        status = m.status
    if incident_id:
        from app.services.monitoring_engine import monitoring_engine

        monitoring_engine.dispatch_investigation(incident_id)  # fold inspection evidence into the report
    return {"mission_id": mission_id, "status": status, "motion_verified": motion_verified, "displacement_m": disp_m,
            "camera_available": cam["available"]}


def _set_ref(mission_id: int, ref: str | None, status: str) -> None:
    with session_scope() as db:
        m = db.get(InspectionMission, mission_id)
        if m.status == "cancelled":
            return
        m.external_ref, m.status = ref, status
        _hist(m, "dispatched", external_ref=ref)


def cancel(mission_id: int, actor: str) -> dict:
    with session_scope() as db:
        m = db.get(InspectionMission, mission_id)
        if not m:
            raise MissionError("mission not found")
        if m.status in ("completed", "failed", "cancelled", "rejected"):
            raise MissionError(f"mission already {m.status}")
        prev, ref, channel = m.status, m.external_ref, m.channel
        m.status = "cancelled"
        _hist(m, "cancelled", actor=actor, previous=prev)
        audit(db, actor, "inspection.cancelled", "inspection_mission", m.id, incident_id=m.incident_id)
    note = "Cancelled before dispatch." if prev in ("planned", "awaiting_approval", "approved", "blocked") else None
    if not note and channel == "a2a" and ref:
        try:
            a2a.cancel_task(ref)
            note = "A2A CancelTask sent."
        except CyberwaveError as exc:
            note = f"A2A cancel failed: {exc}"
    elif not note:
        note = ("Tracking stopped. The Cyberwave control API (SDK 0.7.x) exposes no cancel/emergency-stop for a "
                "dispatched action; the bounded action may still finish in simulation.")
    return {"mission_id": mission_id, "status": "cancelled", "note": note}
