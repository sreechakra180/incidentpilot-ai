"""Incidents: list/detail, investigate, research, remediation proposals, approval, verification."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import background, get_db, not_found, require_api_key
from app.core.security import Principal, get_principal, require_role
from app.database.models import (
    Anomaly,
    ApprovalRecord,
    EvidenceRecord,
    Incident,
    InspectionMission,
    InvestigationReport,
    OlostepResearch,
    PhysicalAnomaly,
    RecoveryVerification,
    RemediationAction,
    Service,
)
from app.schemas import ApprovalRequest, InvestigateRequest, ProposeActionRequest, ResearchRequest, VerifyRequest, row
from app.services import analysis_service, recovery_service, remediation_service
from app.services.audit_service import audit

router = APIRouter(prefix="/api", tags=["incidents"])


def _incident(db: Session, incident_id: int, org_id: int | None = None) -> Incident:
    inc = db.get(Incident, incident_id)
    if not inc or (org_id is not None and inc.organization_id is not None and inc.organization_id != org_id):
        raise not_found("incident")
    return inc


def _action_dict(db: Session, a: RemediationAction) -> dict:
    appr = list(db.scalars(select(ApprovalRecord).where(ApprovalRecord.action_id == a.id).order_by(ApprovalRecord.created_at)))
    return {**row(a), "approvals": [row(x) for x in appr]}


@router.get("/incidents")
def list_incidents(status: str | None = None, severity: str | None = None, category: str | None = None,
                   project_id: int | None = None, limit: int = Query(100, ge=1, le=500),
                   principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    stmt = select(Incident).where(Incident.organization_id == principal.organization_id).order_by(Incident.detected_at.desc()).limit(limit)
    if project_id is not None:
        stmt = stmt.where(Incident.project_id == project_id)
    if status:
        stmt = stmt.where(Incident.status.in_(status.split(",")))
    if severity:
        stmt = stmt.where(Incident.severity.in_(severity.split(",")))
    if category:
        stmt = stmt.where(Incident.category.startswith(category))
    names = {sv.id: sv.name for sv in db.scalars(select(Service).where(Service.organization_id == principal.organization_id))}
    return [{**row(i, ("stage_log",)), "service": names.get(i.service_id)} for i in db.scalars(stmt)]


@router.get("/incidents/{incident_id}")
def incident_detail(incident_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    inc = _incident(db, incident_id, principal.organization_id)
    names = {sv.id: sv.name for sv in db.scalars(select(Service))}
    anoms = list(db.scalars(select(Anomaly).where(Anomaly.incident_id == inc.id).order_by(Anomaly.timestamp).limit(200)))
    evidence = list(db.scalars(select(EvidenceRecord).where(EvidenceRecord.incident_id == inc.id).order_by(EvidenceRecord.id)))
    reports = list(db.scalars(select(InvestigationReport).where(InvestigationReport.incident_id == inc.id)
                              .order_by(InvestigationReport.created_at.desc())))
    latest = reports[0] if reports else None
    # evidence gathered since the previous report = the latest run (older runs stay in the DB / audit trail)
    if len(reports) > 1:
        evidence = [e for e in evidence if e.created_at > reports[1].created_at] or evidence
    research = list(db.scalars(select(OlostepResearch).where(OlostepResearch.incident_id == inc.id)
                               .order_by(OlostepResearch.created_at.desc()).limit(50)))
    actions = list(db.scalars(select(RemediationAction).where(RemediationAction.incident_id == inc.id)
                              .order_by(RemediationAction.created_at.desc(), RemediationAction.rank)))
    verifs = list(db.scalars(select(RecoveryVerification).where(RecoveryVerification.incident_id == inc.id)
                             .order_by(RecoveryVerification.created_at.desc())))
    phys = list(db.scalars(select(PhysicalAnomaly).where(PhysicalAnomaly.incident_id == inc.id)
                           .order_by(PhysicalAnomaly.timestamp).limit(200)))
    missions = list(db.scalars(select(InspectionMission).where(InspectionMission.incident_id == inc.id)
                               .order_by(InspectionMission.created_at.desc())))
    return {
        **row(inc), "service": names.get(inc.service_id),
        "anomalies": [{**row(a), "service": names.get(a.service_id)} for a in anoms],
        "evidence": [row(e) for e in evidence],
        "report": row(latest), "report_count": len(reports),
        "research": [row(r) for r in research],
        "actions": [_action_dict(db, a) for a in actions],
        "verifications": [row(v) for v in verifs],
        "physical_anomalies": [row(p) for p in phys],
        "inspection_missions": [row(m) for m in missions],
    }


@router.post("/incidents/{incident_id}/investigate", status_code=202,
             dependencies=[Depends(require_api_key), Depends(require_role("sre_engineer"))])
def investigate(incident_id: int, req: InvestigateRequest | None = None,
                principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    inc = _incident(db, incident_id, principal.organization_id)
    audit(db, req.requested_by if req else principal.username, "investigation.requested", "incident", inc.key,
          incident_id=inc.id, organization_id=inc.organization_id, project_id=inc.project_id)
    db.commit()
    background(analysis_service.run_investigation, incident_id)
    return {"incident_id": incident_id, "status": "investigation_started"}


@router.get("/incidents/{incident_id}/research")
def research_history(incident_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _incident(db, incident_id, principal.organization_id)
    return [row(r) for r in db.scalars(select(OlostepResearch).where(OlostepResearch.incident_id == incident_id)
                                       .order_by(OlostepResearch.created_at.desc()))]


def _run_research(incident_id: int, hyp: dict, deep: bool) -> None:
    from app.agents.common import record_evidence
    from app.agents.research_agent import research_hypothesis
    from app.integrations.olostep.client import OlostepClient

    docs, _, _ = research_hypothesis(OlostepClient(), incident_id, hyp, deep)
    for d in docs:
        record_evidence(incident_id, "external_documentation", "document", f"olostep:{d['operation']}", d["title"],
                        d["excerpt"] or "(no excerpt)",
                        data={"url": d["url"], "credibility": d["credibility"], "hypothesis_id": hyp["id"],
                              "research_id": d["research_id"]})


@router.post("/incidents/{incident_id}/research", status_code=202,
             dependencies=[Depends(require_api_key), Depends(require_role("sre_engineer"))])
def research(incident_id: int, req: ResearchRequest | None = None,
             principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Re-run Olostep research for one hypothesis of the latest report (external docs ≠ proof)."""
    from app.core.config import get_settings

    if not get_settings().olostep_configured:
        raise HTTPException(503, "OLOSTEP_API_KEY is not configured on the server")
    _incident(db, incident_id, principal.organization_id)
    rep = db.scalar(select(InvestigationReport).where(InvestigationReport.incident_id == incident_id)
                    .order_by(InvestigationReport.created_at.desc()))
    hyps = (rep.hypotheses if rep else None) or []
    req = req or ResearchRequest()
    hyp = next((h for h in hyps if h["id"] == req.hypothesis_id), None) if req.hypothesis_id else (hyps[0] if hyps else None)
    if not hyp:
        raise HTTPException(409, "No hypothesis available yet; run an investigation first")
    background(_run_research, incident_id, hyp, req.deep)
    return {"incident_id": incident_id, "hypothesis_id": hyp["id"], "query": hyp["research_query"], "status": "research_started"}


@router.get("/incidents/{incident_id}/remediation")
def remediation_actions(incident_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _incident(db, incident_id, principal.organization_id)
    acts = db.scalars(select(RemediationAction).where(RemediationAction.incident_id == incident_id)
                      .order_by(RemediationAction.created_at.desc(), RemediationAction.rank))
    return [_action_dict(db, a) for a in acts]


@router.post("/incidents/{incident_id}/remediation", status_code=201,
             dependencies=[Depends(require_api_key), Depends(require_role("sre_engineer"))])
def propose_action(incident_id: int, req: ProposeActionRequest,
                   principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Propose an allow-listed action manually. It still requires human approval before execution."""
    inc = _incident(db, incident_id, principal.organization_id)
    a = remediation_service.propose(db, inc, req.action_type, req.target_service, req.parameters, req.reason,
                                    rank=99, hypothesis_id=None, actor=req.requested_by)
    db.commit()
    return _action_dict(db, a)


@router.post("/incidents/{incident_id}/approve",
             dependencies=[Depends(require_api_key), Depends(require_role("sre_engineer"))])
def approve(incident_id: int, req: ApprovalRequest, principal: Principal = Depends(get_principal),
            db: Session = Depends(get_db)):
    _incident(db, incident_id, principal.organization_id)
    action = db.get(RemediationAction, req.action_id)
    if not action or action.incident_id != incident_id:
        raise not_found("remediation action for this incident")
    remediation_service.decide(req.action_id, req.approver, req.decision, req.comment)
    started = req.decision == "approved" and req.execute
    if started:
        background(analysis_service.run_remediation, incident_id, req.action_id, req.approver)
    db.expire_all()
    return {"action": _action_dict(db, db.get(RemediationAction, req.action_id)), "execution_started": started}


@router.get("/incidents/{incident_id}/verify")
def verifications(incident_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _incident(db, incident_id, principal.organization_id)
    return [row(v) for v in db.scalars(select(RecoveryVerification).where(RecoveryVerification.incident_id == incident_id)
                                       .order_by(RecoveryVerification.created_at.desc()))]


@router.post("/incidents/{incident_id}/verify", status_code=202,
             dependencies=[Depends(require_api_key), Depends(require_role("sre_engineer"))])
def verify(incident_id: int, req: VerifyRequest | None = None,
           principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _incident(db, incident_id, principal.organization_id)
    req = req or VerifyRequest()
    background(recovery_service.verify, incident_id, req.action_id, req.requested_by, True)
    return {"incident_id": incident_id, "status": "verification_started"}


@router.get("/remediation/catalog")
def catalog():
    return [{"action_type": k, "title": v["title"], "risk_level": v["risk_level"], "mutating": v["mutating"],
             "potential_impact": v["impact"],
             "parameters": {p: {kk: (vv.__name__ if isinstance(vv, type) else vv) for kk, vv in spec.items()}
                            for p, spec in v["params"].items()}}
            for k, v in remediation_service.ACTION_CATALOG.items()]


@router.get("/remediation/actions")
def all_actions(status: str | None = None, limit: int = Query(100, ge=1, le=500),
                principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    keys = {i.id: i.key for i in db.scalars(select(Incident).where(Incident.organization_id == principal.organization_id))}
    if not keys:
        return []
    stmt = select(RemediationAction).where(RemediationAction.incident_id.in_(list(keys.keys()))).order_by(
        RemediationAction.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(RemediationAction.status.in_(status.split(",")))
    return [{**_action_dict(db, a), "incident_key": keys.get(a.incident_id)} for a in db.scalars(stmt)]


@router.get("/verifications")
def all_verifications(limit: int = Query(50, ge=1, le=500), principal: Principal = Depends(get_principal),
                      db: Session = Depends(get_db)):
    keys = {i.id: i.key for i in db.scalars(select(Incident).where(Incident.organization_id == principal.organization_id))}
    if not keys:
        return []
    return [{**row(v), "incident_key": keys.get(v.incident_id)}
            for v in db.scalars(select(RecoveryVerification).where(RecoveryVerification.incident_id.in_(list(keys.keys())))
                                .order_by(RecoveryVerification.created_at.desc()).limit(limit))]


@router.post("/incidents/{incident_id}/acknowledge", dependencies=[Depends(require_role("sre_engineer"))])
def acknowledge_incident(incident_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    inc = _incident(db, incident_id, principal.organization_id)
    audit(db, principal.username, "incident.acknowledged", "incident", inc.key,
          incident_id=inc.id, organization_id=inc.organization_id, project_id=inc.project_id)
    db.commit()
    return {"incident_id": inc.id, "acknowledged_by": principal.username, "status": inc.status}


@router.post("/incidents/{incident_id}/resolve", dependencies=[Depends(require_role("sre_engineer"))])
def resolve_incident(incident_id: int, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from datetime import datetime, timezone
    from app.services.incident_service import refresh_open_gauge

    inc = _incident(db, incident_id, principal.organization_id)
    inc.status = "resolved"
    inc.resolved_at = datetime.now(timezone.utc)
    inc.current_stage = "resolved"
    inc.investigation_progress = 100
    audit(db, principal.username, "incident.resolved", "incident", inc.key,
          incident_id=inc.id, organization_id=inc.organization_id, project_id=inc.project_id)
    refresh_open_gauge(db)
    db.commit()
    return {"incident_id": inc.id, "status": inc.status, "resolved_at": inc.resolved_at}
