"""PHYSICAL INVESTIGATION AGENT (Cyberwave module).

1. Receives physical anomalies linked to the incident.
2. Identifies the affected asset(s) and its cooling unit.
3. Collects physical telemetry (labelled simulated / twin-state / real).
4. Correlates with software incidents on services hosted in the rack.
5. Decides whether a robot inspection may help.
6. Prepares a Cyberwave inspection plan — NEVER dispatches; a human must approve.
7. Folds completed inspection evidence (twin telemetry, camera frames) into the investigation.
"""
from __future__ import annotations

from sqlalchemy import select

from app.agents.common import record_evidence, set_stage
from app.agents.state import InvestigationState
from app.core.config import get_settings
from app.database.models import (
    Incident,
    InspectionEvidence,
    InspectionMission,
    PhysicalAnomaly,
    PhysicalAsset,
    RobotInspection,
)
from app.database.session import session_scope
from app.monitoring.physical_simulator import ASSETS

AGENT = "physical_investigation_agent"


def applies(state: InvestigationState) -> bool:
    with session_scope() as db:
        inc = db.get(Incident, state["incident_id"])
        return bool(inc and inc.category.startswith("physical"))


def _observation_label(source: str) -> str:
    return {"simulated_generator": "simulated_sensor_observation", "cyberwave_twin_state": "simulated_observation",
            "real_sensor": "actual_sensor_observation"}.get(source, "simulated_sensor_observation")


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "physical_investigation", 35, "Collecting physical telemetry and inspection evidence", AGENT)
    evidence: list[dict] = []
    notes: list[str] = []
    with session_scope() as db:
        anoms = list(db.scalars(select(PhysicalAnomaly).where(PhysicalAnomaly.incident_id == incident_id)))
        asset_ids = sorted({a.asset_id for a in anoms})
        assets = [db.get(PhysicalAsset, i) for i in asset_ids]
        cooling_keys = {ASSETS[a.asset_key].cooled_by for a in assets if a.asset_key in ASSETS and ASSETS[a.asset_key].cooled_by}
        assets += list(db.scalars(select(PhysicalAsset).where(PhysicalAsset.asset_key.in_(cooling_keys))))
        from app.services.physical_service import asset_window

        rows = []
        for a in assets:
            win = asset_window(db, a.id)
            if not win:
                continue
            last = win[-5:]
            stats = {}
            out_of_range = []
            for f in ("temperature", "humidity", "vibration"):
                vals = [getattr(t, f) for t in last if getattr(t, f) is not None]
                if not vals:
                    continue
                avg = round(sum(vals) / len(vals), 2)
                lo, hi = (a.thresholds or {}).get(f, [None, None])
                stats[f] = {"recent_avg": avg, "expected_min": lo, "expected_max": hi}
                if (lo is not None and avg < lo) or (hi is not None and avg > hi):
                    out_of_range.append(f)
            rows.append((a.asset_key, a.name, a.kind, stats, out_of_range, last[-1].equipment_status, last[-1].source,
                         last[-1].timestamp, a.hosted_services))
        missions = list(db.scalars(select(InspectionMission).where(InspectionMission.incident_id == incident_id)
                                   .order_by(InspectionMission.created_at)))
        mission_rows = []
        for m in missions:
            ri = db.scalar(select(RobotInspection).where(RobotInspection.mission_id == m.id))
            evs = list(db.scalars(select(InspectionEvidence).where(InspectionEvidence.mission_id == m.id)))
            mission_rows.append((m.id, m.status, m.mode, ri.summary if ri else None, ri.motion_verified if ri else None,
                                 [(e.kind, e.observation_type, e.title, e.content, e.file_path) for e in evs]))

    for key, name, kind, stats, oor, eq, source, ts, hosted in rows:
        label = _observation_label(source)
        content = "; ".join(f"{f}: {v['recent_avg']} (expected {v['expected_min']}–{v['expected_max']})" for f, v in stats.items())
        content += f"; equipment status: {eq}. [{label.replace('_', ' ')}]"
        evidence.append(record_evidence(incident_id, "confirmed_evidence", "physical_telemetry", f"physical:{key}",
                                        f"{name} environmental telemetry", content,
                                        data={"asset": key, "kind": kind, "stats": stats, "out_of_range": oor,
                                              "equipment_status": eq, "observation_type": label, "source": source,
                                              "hosted_services": hosted}, observed_at=ts, service="dc1-facility").model_dump())
    hosted = sorted({s for r in rows for s in r[8]})
    if hosted:
        notes.append(f"Rack hosts software services {', '.join(hosted)}; their logs/metrics are in scope for correlation.")

    # Inspection evidence from completed missions (never invented: only stored mission evidence)
    for mid, status, mode, summary, verified, evs in mission_rows:
        if status not in ("completed", "failed"):
            continue
        for kind, otype, title, content, path in evs:
            if kind in ("robot_state", "camera_frame", "action_status"):
                evidence.append(record_evidence(
                    incident_id, "confirmed_evidence", "inspection",
                    f"cyberwave:mission-{mid}", f"Mission #{mid}: {title}", content,
                    data={"mission_id": mid, "observation_type": otype, "mode": mode, "file_path": path,
                          "motion_verified": verified}, service="dc1-facility").model_dump())

    # Decide whether a robot inspection helps, and prepare (not dispatch) one.
    hot = [r for r in rows if r[2] == "server_rack" and "temperature" in r[4]]
    s = get_settings()
    if hot and not missions:
        if not s.cyberwave_configured:
            notes.append("Robot inspection would help (rack temperature out of range) but CYBERWAVE_API_KEY is not "
                         "configured; no inspection was planned.")
        else:
            from app.integrations.cyberwave.inspection import MissionError, plan_mission
            from app.integrations.cyberwave.client import CyberwaveError

            try:
                mid = plan_mission(hot[0][0], incident_id, AGENT, distance_m=min(1.0, s.cyberwave_max_move_m))
                notes.append(f"Inspection mission #{mid} prepared for {hot[0][1]}; it requires human approval before dispatch.")
            except (MissionError, CyberwaveError) as exc:
                notes.append(f"Inspection could not be planned: {exc}")
    elif missions:
        notes.append(f"{len(missions)} inspection mission(s) on record: " +
                     ", ".join(f"#{m[0]} {m[1]}" for m in mission_rows))
    return {"evidence": [*state.get("evidence", []), *evidence], "notes": notes or ["Physical agent finished."]}
