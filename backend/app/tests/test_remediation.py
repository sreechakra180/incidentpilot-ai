"""Safe remediation: allow-list, validation, approval gate, execution against the simulator."""
import pytest
from sqlalchemy import select

from app.database.models import Incident, RemediationAction, Service
from app.database.session import session_scope
from app.services import incident_service, remediation_service
from app.services.remediation_service import RemediationError


@pytest.fixture
def incident(client, fresh_sim):
    with session_scope() as db:
        svc = db.scalar(select(Service).where(Service.name == "orders-service"))
        inc = incident_service.create_incident(db, svc, "test", "test", "high", "test", actor="pytest")
        return inc.id


def _propose(incident_id, action_type, target, params=None):
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        return remediation_service.propose(db, inc, action_type, target, params or {}, "test", 1, None).id


def test_rejects_action_outside_allow_list(incident):
    with pytest.raises(RemediationError, match="allow-list"):
        _propose(incident, "rm -rf /", "orders-service")


def test_rejects_mutation_on_real_service(incident):
    with pytest.raises(RemediationError, match="real service"):
        _propose(incident, "restart_service", "incidentpilot-backend")


def test_rejects_mutation_on_non_workload(incident):
    with pytest.raises(RemediationError, match="not a deployable workload"):
        _propose(incident, "scale_service", "dc1-facility", {"replicas": 3})


@pytest.mark.parametrize("params", [{"replicas": 0}, {"replicas": 11}, {"replicas": "3"}, {}, {"replicas": 3, "x": 1}])
def test_parameter_validation(incident, params):
    with pytest.raises(RemediationError):
        _propose(incident, "scale_service", "orders-service", params)


def test_execute_requires_human_approval(incident):
    aid = _propose(incident, "restart_service", "orders-service")
    with pytest.raises(RemediationError):
        remediation_service.execute(aid, "pytest")


def test_rejected_action_cannot_execute(incident):
    aid = _propose(incident, "restart_service", "orders-service")
    remediation_service.decide(aid, "oncall", "rejected", "no")
    with pytest.raises(RemediationError):
        remediation_service.execute(aid, "pytest")


def test_approved_restart_resolves_memory_leak(incident, fresh_sim):
    fresh_sim.inject("memory_leak")
    target = __import__("app.monitoring.simulator", fromlist=["SCENARIOS"]).SCENARIOS["memory_leak"].primary_service
    aid = _propose(incident, "restart_service", target)
    remediation_service.decide(aid, "oncall", "approved", "go")
    res = remediation_service.execute(aid, "oncall")
    assert "memory_leak" in str(res)
    assert "memory_leak" not in fresh_sim.active
    with session_scope() as db:
        assert db.get(RemediationAction, aid).status == "succeeded"


def test_double_decision_refused(incident):
    aid = _propose(incident, "inspect_db_connection_settings", "orders-service")
    remediation_service.decide(aid, "oncall", "approved")
    with pytest.raises(RemediationError):
        remediation_service.decide(aid, "oncall", "approved")
