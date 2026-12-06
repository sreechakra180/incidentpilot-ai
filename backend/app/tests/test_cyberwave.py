"""Cyberwave integration tests with a fake SDK (no network, no credits, no hardware).

They cover IncidentPilot's own logic around the SDK; they do NOT prove the real platform behaves the same.
The live check (test_live_authentication) runs only with RUN_LIVE_TESTS=1 and CYBERWAVE_API_KEY.
"""
import os
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from app.database.models import CyberwaveEnvironment, InspectionEvidence, InspectionMission, RobotInspection
from app.database.session import session_scope
from app.integrations.cyberwave import a2a, camera, inspection, simulation, telemetry, twin_manager
from app.integrations.cyberwave.client import CyberwaveAuthError, SafetyViolation, classify_error, cyberwave
from app.integrations.cyberwave.inspection import MissionError

ROBOT_ASSET, CAM_ASSET = "asset-go2", "asset-cam"


class FakeCW:
    def __init__(self, with_go2=True, moves=True, wait_status="completed", auth_fail=False):
        self.dispatches, self.created, self.moved = [], [], False
        self.moves, self.wait_status, self.auth_fail = moves, wait_status, auth_fail
        twins = [NS(uuid="twin-go2", name="Go2", asset_uuid=ROBOT_ASSET), NS(uuid="twin-cam", name="Cam", asset_uuid=CAM_ASSET)]
        self._twins = twins if with_go2 else twins[1:]
        self.workspaces = NS(list=self._ws)
        self.assets = NS(get_by_registry_id=lambda r: NS(uuid=ROBOT_ASSET if "go2" in r else CAM_ASSET, name=r))
        self.environments = NS(list=lambda: [NS(uuid="env-1", name="IncidentPilot DC", slug="acme/incidentpilot-dc",
                                                workspace_uuid="ws-1", has_running_simulation=False)])
        self.twins = NS(list=lambda environment_id: self._twins, get_raw=self._raw,
                        sensor_status=lambda u: {"status": "online"}, list_devices=lambda u: [],
                        get_latest_frame=lambda u, sensor_id=None, return_headers=False: (b"\xff\xd8fake-jpeg", {"X-Frame-Pulled": "true"}),
                        create=self._create)
        self.agents = NS(control=NS(surfaces=lambda env, mode: [{"twin_uuid": "twin-go2",
                                                                  "controls": [{"label": "move", "available": True}]}],
                                    plan=self._plan))
        self.control = NS(dispatch=self._dispatch)
        self.actions = NS(wait=lambda aid, twin_uuid=None, timeout=None, raise_on_failure=False: {"status": self.wait_status})

    def _ws(self):
        if self.auth_fail:
            err = Exception("401 Unauthorized")
            err.status = 401
            raise err
        return [NS(uuid="ws-1", name="Workspace", slug="ws")]

    def _raw(self, uuid):
        x = 1.0 if (self.moved and self.moves) else 0.0
        return NS(name=uuid, position_x=x, position_y=0.0, position_z=0.0, rotation_w=1, rotation_x=0, rotation_y=0,
                  rotation_z=0, joint_states=[], updated_at="t")

    def _plan(self, env, message, twin_uuid=None, mode=None):
        self.last_plan = {"env": env, "message": message, "mode": mode}
        return {"summary": "Walk 1 m", "warnings": [], "missing_requirements": [], "requires_confirmation": True,
                "readiness": "ready", "plan_id": "plan-1", "dispatchable_actions": [{"kind": "move", "distance": 1.0}, {"kind": "extra"}]}

    def _dispatch(self, env, action, confirmed=False, mode=None, plan_id=None):
        self.dispatches.append({"env": env, "action": action, "confirmed": confirmed, "mode": mode})
        self.moved = True
        return {"action_id": "act-1"}

    def _create(self, asset_id, environment_id):
        self.created.append(asset_id)
        return NS(uuid=f"new-{asset_id}")

    def disconnect(self):
        pass


@pytest.fixture
def cw(client, settings_env, monkeypatch, tmp_path):
    settings_env(CYBERWAVE_API_KEY="cw-test-key", CYBERWAVE_CONTROL_MODE="preview")
    holder = {"fake": FakeCW()}
    monkeypatch.setattr(cyberwave, "_sdk_factory", lambda **kw: holder["fake"])
    monkeypatch.setattr(camera, "FRAME_DIR", tmp_path / "frames")
    monkeypatch.setattr(inspection.time, "sleep", lambda s: None)
    cyberwave.reset()
    from app.api.routes import cyberwave as cw_routes
    cw_routes._disc_cache["value"] = None
    yield holder
    cyberwave.reset()
    cw_routes._disc_cache["value"] = None


def _mission(mid):
    with session_scope() as db:
        return db.get(InspectionMission, mid)


# 1. missing credentials
def test_01_missing_credentials_reported(client):
    st = client.get("/api/cyberwave/status?refresh=true").json()
    assert st["configured"] is False and st["connection"]["status"] == "not_configured"
    assert client.get("/api/cyberwave/telemetry").json()["connected"] is False


# 2. plan without credentials is blocked, not faked
def test_02_plan_blocked_without_credentials(client):
    r = client.post("/api/cyberwave/inspection/plan", json={"asset_key": "rack-04"})
    assert r.status_code == 201 and r.json()["status"] == "blocked"
    assert "CYBERWAVE_API_KEY" in (r.json()["error"] or "")


# 3. authentication failure classification
def test_03_auth_failure(cw):
    cw["fake"] = FakeCW(auth_fail=True)
    res = cyberwave.check_connection()
    assert res["connected"] is False and res["status"] == "auth_error" or "auth" in res["status"]
    e = Exception("x"); e.status = 401
    assert isinstance(classify_error(e), CyberwaveAuthError)


# 4. connection + discovery persists environments, never creates twins
def test_04_discovery(cw, client):
    d = client.get("/api/cyberwave/environments?refresh=true").json()
    assert d["connected"] and d["environments"][0]["uuid"] == "env-1"
    assert cw["fake"].created == []
    with session_scope() as db:
        assert db.scalar(select(CyberwaveEnvironment).where(CyberwaveEnvironment.environment_uuid == "env-1"))


# 5. missing robot twin → instructions, mission blocked
def test_05_no_robot_twin_gives_instructions(cw, client):
    cw["fake"] = FakeCW(with_go2=False)
    t = client.get("/api/cyberwave/twins?refresh=true").json()
    assert t["selection"]["ready"] is False and t["selection"]["instructions"]
    mid = inspection.plan_mission("rack-04", None, "pytest")
    assert _mission(mid).status == "blocked"


# 6. live hardware and unapproved billable simulation refused
def test_06_mode_safety(cw, client, settings_env):
    with pytest.raises(SafetyViolation):
        simulation.enforce_mode("live")
    with pytest.raises(SafetyViolation):
        simulation.enforce_mode("simulation")
    assert simulation.enforce_mode("preview") == "preview"
    settings_env(CYBERWAVE_CONTROL_MODE="live")
    r = client.post("/api/cyberwave/inspection/plan", json={"asset_key": "rack-04"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "safety_violation"


# 7. planning does not dispatch; instruction comes from the allow-listed template; one action kept
def test_07_plan_awaits_approval(cw, client):
    r = client.post("/api/cyberwave/inspection/plan", json={"asset_key": "rack-04", "distance_m": 1.0}).json()
    assert r["status"] == "awaiting_approval" and r["mode"] == "preview"
    assert cw["fake"].dispatches == []
    assert r["instruction"] == inspection.MISSION_TEMPLATES["walk_to_inspection_point"].format(distance=1.0, asset="Server Rack 04")
    assert len(r["plan"]["dispatchable_actions"]) == 1 and r["plan"]["actions_offered"] == 2


# 8. execution refused without human approval
def test_08_execute_requires_approval(cw):
    mid = inspection.plan_mission("rack-04", None, "pytest")
    with pytest.raises(MissionError):
        inspection.execute(mid, "pytest")
    assert cw["fake"].dispatches == []


# 9. approved mission: exactly one dispatch, motion measured, evidence labelled simulated
def test_09_approved_execution(cw):
    mid = inspection.plan_mission("rack-04", None, "pytest")
    inspection.decide(mid, "oncall", "approved", "go")
    res = inspection.execute(mid, "oncall")
    assert len(cw["fake"].dispatches) == 1 and cw["fake"].dispatches[0]["mode"] == "preview"
    assert res["status"] == "completed" and res["motion_verified"] and res["displacement_m"] == 1.0
    with session_scope() as db:
        evs = list(db.scalars(select(InspectionEvidence).where(InspectionEvidence.mission_id == mid)))
    frame = next(e for e in evs if e.kind == "camera_frame")
    assert frame.observation_type == "simulated_observation" and camera.frame_path(frame.file_path)
    assert not any(e.observation_type in ("actual_sensor_observation", "verified_camera_observation") for e in evs)


# 10. platform success without movement is NOT treated as movement
def test_10_success_without_motion_not_verified(cw):
    cw["fake"] = FakeCW(moves=False)
    mid = inspection.plan_mission("rack-04", None, "pytest")
    inspection.decide(mid, "oncall", "approved")
    res = inspection.execute(mid, "oncall")
    assert res["status"] == "completed" and res["motion_verified"] is False
    with session_scope() as db:
        assert db.scalar(select(RobotInspection).where(RobotInspection.mission_id == mid)).motion_verified is False


# 11. rejection prevents dispatch; failed platform status recorded as failed
def test_11_rejection_and_failure(cw):
    mid = inspection.plan_mission("rack-04", None, "pytest")
    inspection.decide(mid, "oncall", "rejected", "not now")
    with pytest.raises(MissionError):
        inspection.execute(mid, "oncall")
    cw["fake"] = FakeCW(wait_status="failed")
    cyberwave.reset()  # SDK client is cached; pick up the new fake
    mid2 = inspection.plan_mission("rack-04", None, "pytest")
    inspection.decide(mid2, "oncall", "approved")
    assert inspection.execute(mid2, "oncall")["status"] == "failed"


# 12. A2A gated by config; SSE parsing
def test_12_a2a(cw, client):
    r = client.post("/api/cyberwave/inspection/plan", json={"asset_key": "rack-04", "channel": "a2a"})
    assert r.status_code == 400 and "A2A" in r.json()["error"]["message"]
    frames = list(a2a.iter_sse(["event: task", 'data: {"id": "t1"}', "", ": keep-alive", "event: final",
                                'data: {"state": "TASK_STATE_COMPLETED"}', ""]))
    assert frames == [("task", {"id": "t1"}), ("final", {"state": "TASK_STATE_COMPLETED"})]


# 13. bounds, telemetry normalisation, cancel, provisioning guard
def test_13_bounds_telemetry_cancel_provision(cw, client):
    assert client.post("/api/cyberwave/inspection/plan", json={"asset_key": "rack-04", "distance_m": 4.5}).status_code == 400
    n = telemetry.normalize({"position": {"x": 0}, "rotation": {}, "updated_at": ""}, {"status": "online"})
    assert n["battery_level"] is None  # unknown fields are not invented
    mid = inspection.plan_mission("rack-04", None, "pytest")
    assert inspection.cancel(mid, "oncall")["status"] == "cancelled"
    assert client.post("/api/cyberwave/twins/provision", json={"confirm": False}).status_code == 400
    res = client.post("/api/cyberwave/twins/provision", json={"confirm": True, "environment_uuid": "env-1"}).json()
    assert res["created"] == [] and len(res["reused"]) == 2  # existing twins reused, nothing duplicated


def test_live_authentication():
    from app.tests.conftest import REAL_CYBERWAVE_KEY

    if os.environ.get("RUN_LIVE_TESTS") != "1" or not REAL_CYBERWAVE_KEY:
        pytest.skip("live test: set RUN_LIVE_TESTS=1 with CYBERWAVE_API_KEY in backend/.env")
    os.environ["CYBERWAVE_API_KEY"] = REAL_CYBERWAVE_KEY
    from app.core.config import get_settings

    get_settings.cache_clear()
    cyberwave.reset()
    try:
        assert cyberwave.check_connection()["connected"]
    finally:
        os.environ["CYBERWAVE_API_KEY"] = ""
        cyberwave.reset()


# Safety: twins in other users' shared/public environments are never targeted.
def test_other_workspace_robot_is_never_selected(cw, client):
    fake = FakeCW(with_go2=False)
    other = NS(uuid="env-other", name="Someone else's lab", slug="other-ws/envs/lab", workspace_uuid="ws-OTHER",
               has_running_simulation=False)
    own = fake.environments.list()[0]
    fake.environments = NS(list=lambda: [other, own])
    fake.twins.list = lambda environment_id: ([NS(uuid="their-go2", name="Their Go2", asset_uuid=ROBOT_ASSET)]
                                              if environment_id == "env-other" else fake._twins)
    cw["fake"] = fake
    sel = client.get("/api/cyberwave/twins?refresh=true").json()["selection"]
    assert sel["ready"] is False and sel["robot"] is None
    envs = client.get("/api/cyberwave/environments").json()
    assert [e["uuid"] for e in envs["environments"]] == ["env-1"] and envs["shared_environments"][0]["slug"] == "other-ws/envs/lab"
    r = client.post("/api/cyberwave/twins/provision", json={"confirm": True, "environment_uuid": "env-other"})
    assert r.status_code == 403 and fake.created == []
