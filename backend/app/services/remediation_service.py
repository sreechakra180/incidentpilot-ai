"""Safe remediation framework.

* Only actions in ACTION_CATALOG can be proposed or executed (allow-list).
* Parameters are validated; targets must be SIMULATED demo services (or, for facility actions, the
  simulated demo facility — IncidentPilot controls no real cooling hardware).
* Execution requires an `approved` ApprovalRecord from a human.
* No shell commands; nothing produced by an LLM is ever executed.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.database.models import ApprovalRecord, Deployment, Incident, RemediationAction, Service, User
from app.database.session import session_scope
from app.monitoring.metrics_collector import REMEDIATIONS_TOTAL
from app.services.audit_service import audit
from app.services.registry import simulator

log = get_logger(__name__)

ACTION_CATALOG: dict[str, dict] = {
    "restart_service": {
        "title": "Restart {service}", "risk_level": "medium", "mutating": True,
        "impact": "Rolling restart of all replicas. In-flight requests on a restarting replica may fail; "
                  "capacity is reduced for ~30s. Releases leaked connections/memory but does not fix the underlying bug.",
        "params": {},
    },
    "scale_service": {
        "title": "Scale {service} to {replicas} replicas", "risk_level": "medium", "mutating": True,
        "impact": "Adds capacity and spreads load; increases infrastructure cost. Ineffective if the bottleneck is downstream.",
        "params": {"replicas": {"type": int, "min": 1, "max": 10}},
    },
    "rollback_deployment": {
        "title": "Roll back {service} to the previous release", "risk_level": "high", "mutating": True,
        "impact": "Reverts all changes in the current release, including unrelated fixes. Database migrations are NOT reverted.",
        "params": {},
    },
    "inspect_db_connection_settings": {
        "title": "Inspect DB connection settings for {service}", "risk_level": "low", "mutating": False,
        "impact": "Read-only: reports pool configuration and current usage. No change to the system.",
        "params": {},
    },
    "restore_cooling": {
        "title": "Restore cooling in {service} (simulated CRAC unit)", "risk_level": "medium", "mutating": True,
        "target_kind": "facility",
        "impact": "SIMULATED: returns the demo CRAC unit to normal output in the physical-telemetry simulator. "
                  "In a real data centre this is an on-site technician task; no real hardware is controlled.",
        "params": {},
    },
    "config_recommendation": {
        "title": "Record configuration recommendation for {service}", "risk_level": "low", "mutating": False,
        "impact": "No change is applied. The recommendation is recorded for the service owners to review.",
        "params": {"recommendation": {"type": str, "max_len": 1000}},
    },
}


class RemediationError(ValueError):
    pass


def _target(db: Session, incident: Incident, name: str) -> Service | None:
    """Service names repeat across tenants, so a target is always resolved inside the incident's own project."""
    return db.scalar(select(Service).where(Service.project_id == incident.project_id, Service.name == name))


def validate_action(db: Session, incident: Incident, action_type: str, target: str, params: dict) -> dict:
    spec = ACTION_CATALOG.get(action_type)
    if not spec:
        raise RemediationError(f"action '{action_type}' is not in the allow-list")
    svc = _target(db, incident, target)
    if not svc:
        raise RemediationError(f"unknown service '{target}'")
    if spec["mutating"] and not svc.is_simulated:
        raise RemediationError(f"'{target}' is a real service; automated changes are only allowed on simulated demo services")
    if spec.get("target_kind"):
        if svc.kind != spec["target_kind"]:
            raise RemediationError(f"'{action_type}' applies only to a simulated {spec['target_kind']}")
    elif spec["mutating"] and target not in simulator.services:
        raise RemediationError(f"'{target}' is not a deployable workload; '{action_type}' does not apply to it")
    clean = {}
    for name, rule in spec["params"].items():
        if name not in params:
            raise RemediationError(f"missing parameter '{name}'")
        val = params[name]
        if not isinstance(val, rule["type"]):
            raise RemediationError(f"parameter '{name}' must be {rule['type'].__name__}")
        if "min" in rule and not (rule["min"] <= val <= rule["max"]):
            raise RemediationError(f"parameter '{name}' must be between {rule['min']} and {rule['max']}")
        if "max_len" in rule and len(val) > rule["max_len"]:
            raise RemediationError(f"parameter '{name}' too long")
        clean[name] = val
    unknown = set(params) - set(spec["params"])
    if unknown:
        raise RemediationError(f"unexpected parameters: {sorted(unknown)}")
    if action_type == "rollback_deployment" and not simulator.services[target].previous_versions:
        raise RemediationError(f"'{target}' has no previous release to roll back to")
    return clean


def propose(db: Session, incident: Incident, action_type: str, target: str, params: dict, reason: str,
            rank: int, hypothesis_id: str | None, actor: str = "remediation_agent") -> RemediationAction:
    clean = validate_action(db, incident, action_type, target, params)
    spec = ACTION_CATALOG[action_type]
    existing = db.scalar(select(RemediationAction).where(
        RemediationAction.incident_id == incident.id, RemediationAction.action_type == action_type,
        RemediationAction.target_service == target, RemediationAction.status == "proposed"))
    if existing:
        return existing
    action = RemediationAction(
        incident_id=incident.id, action_type=action_type, target_service=target, parameters=clean,
        title=spec["title"].format(service=target, **clean), reason=reason, potential_impact=spec["impact"],
        risk_level=spec["risk_level"], rank=rank, hypothesis_id=hypothesis_id, requires_approval=True,
    )
    db.add(action)
    db.flush()
    audit(db, actor, "remediation.proposed", "remediation_action", action.id, incident_id=incident.id,
          action_type=action_type, target=target, risk=spec["risk_level"])
    return action


def decide(action_id: int, approver: str, decision: str, comment: str = "") -> RemediationAction:
    if decision not in ("approved", "rejected"):
        raise RemediationError("decision must be 'approved' or 'rejected'")
    with session_scope() as db:
        action = db.get(RemediationAction, action_id)
        if not action:
            raise RemediationError("action not found")
        if action.status != "proposed":
            raise RemediationError(f"action is '{action.status}', only 'proposed' actions can be decided")
        user = db.scalar(select(User).where(User.username == approver))
        db.add(ApprovalRecord(action_id=action.id, user_id=user.id if user else None, approver=approver,
                              decision=decision, comment=comment))
        action.status = decision
        inc = db.get(Incident, action.incident_id)
        if decision == "approved":
            inc.status = "remediating"
        audit(db, approver, f"remediation.{decision}", "remediation_action", action.id, incident_id=action.incident_id,
              comment=comment, action_type=action.action_type, target=action.target_service)
        return action


def execute(action_id: int, actor: str) -> dict:
    """Execute an APPROVED allow-listed action against the demo environment."""
    with session_scope() as db:
        action = db.get(RemediationAction, action_id)
        if not action:
            raise RemediationError("action not found")
        approval = db.scalar(select(ApprovalRecord).where(ApprovalRecord.action_id == action_id,
                                                          ApprovalRecord.decision == "approved"))
        if action.status != "approved" or not approval:
            raise RemediationError("action has not been approved by a human; refusing to execute")
        validate_action(db, action.incident, action.action_type, action.target_service, action.parameters)  # re-validate at execution time
        action.status = "executing"
        audit(db, actor, "remediation.executing", "remediation_action", action.id, incident_id=action.incident_id,
              approved_by=approval.approver)
        atype, target, params, incident_id = action.action_type, action.target_service, dict(action.parameters), action.incident_id

    try:
        result = _apply(incident_id, atype, target, params)
        status = "succeeded"
    except Exception as exc:  # recorded, never re-raised into the caller's request
        result, status = {"error": str(exc)}, "failed"
    REMEDIATIONS_TOTAL.labels(atype, status).inc()

    with session_scope() as db:
        action = db.get(RemediationAction, action_id)
        action.status = status
        action.result = result
        action.executed_at = datetime.now(timezone.utc)
        inc = db.get(Incident, incident_id)
        inc.status = "verifying" if status == "succeeded" else "remediation_failed"
        audit(db, actor, f"remediation.{status}", "remediation_action", action.id, incident_id=incident_id, result=result)
    return {"action_id": action_id, "status": status, "result": result}


def _apply(incident_id: int, atype: str, target: str, params: dict) -> dict:
    with session_scope() as db:
        svc = _target(db, db.get(Incident, incident_id), target)
        if atype == "restart_service":
            res = simulator.restart_service(target)
        elif atype == "scale_service":
            res = simulator.scale_service(target, params["replicas"])
            svc.replicas = params["replicas"]
        elif atype == "rollback_deployment":
            res = simulator.rollback_deployment(target)
            if res.get("rolled_back"):
                svc.version = res["to_version"]
                for d in db.scalars(select(Deployment).where(Deployment.service_id == svc.id, Deployment.status == "active",
                                                             Deployment.version == res["from_version"])):
                    d.status = "rolled_back"
                db.add(Deployment(service_id=svc.id, version=res["to_version"], previous_version=res["from_version"],
                                  deployed_by="incidentpilot-rollback", change_summary="Rollback approved via IncidentPilot",
                                  status="active"))
        elif atype == "inspect_db_connection_settings":
            cfg = dict(svc.config or {})
            db_cfg = {}
            for dep in svc.dependencies or []:
                d = _target(db, db.get(Incident, incident_id), dep)
                if d and d.kind == "database":
                    db_cfg[dep] = d.config
            pool = cfg.get("pool_size", 0) + cfg.get("max_overflow", 0)
            res = {"service_pool": {k: cfg.get(k) for k in ("pool_size", "max_overflow", "pool_timeout_s")},
                   "replicas": svc.replicas, "max_app_connections": pool * svc.replicas, "databases": db_cfg,
                   "note": "Read-only inspection; no change applied."}
        elif atype == "restore_cooling":
            from app.services.physical_service import physical_collector

            res = {"cooling_restored": physical_collector.restore(), "simulated": True,
                   "note": "Simulated CRAC unit restored in the demo physical simulator; no real hardware controlled."}
        elif atype == "config_recommendation":
            res = {"recorded": True, "recommendation": params["recommendation"], "note": "No change applied."}
        else:  # unreachable: validated against the allow-list
            raise RemediationError(atype)
        return res
