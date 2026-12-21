"""Health, metrics, services, logs, dashboard overview, audit, settings, demo scenarios."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, not_found, require_api_key, since
from app.core.config import get_settings
from app.core.security import Principal, get_principal
from app.database.models import (
    Anomaly,
    AuditLog,
    Deployment,
    Incident,
    InspectionMission,
    LogRecord,
    MetricSample,
    OlostepResearch,
    PhysicalAnomaly,
    PhysicalAsset,
    PhysicalTelemetry,
    RemediationAction,
    Service,
)
from app.monitoring.health_checker import dependency_health
from app.monitoring.log_collector import query_logs
from app.monitoring.metrics_collector import REAL_SERVICE_NAME
from app.monitoring.simulator import FEATURES, SCENARIOS
from app.schemas import ScenarioRequest, row
from app.services.audit_service import audit
from app.services.incident_service import OPEN_STATUSES
from app.services.monitoring_engine import monitoring_engine
from app.services.physical_service import physical_collector
from app.services.registry import model_for, simulator

router = APIRouter(prefix="/api", tags=["monitoring"])
APP_VERSION = "1.0.0"
PHYSICAL_SCENARIO = "rack_overheating"


@router.get("/health")
def health():
    deps = dependency_health()
    eng = monitoring_engine
    return {"status": "ok" if deps["database"] == "up" else "degraded", "version": APP_VERSION,
            "environment": get_settings().environment, "dependencies": deps,
            "monitoring": {"running": eng.running, "ticks": eng.ticks,
                           "last_tick": eng.last_tick.isoformat() if eng.last_tick else None}}


def _latest_sample(db: Session, service_id: int) -> MetricSample | None:
    return db.scalar(select(MetricSample).where(MetricSample.service_id == service_id)
                     .order_by(MetricSample.timestamp.desc()).limit(1))


def _data_source(sv: Service) -> str:
    if sv.is_simulated:
        return "simulated"
    if sv.name == REAL_SERVICE_NAME:
        return "real_host_psutil"
    return (sv.config or {}).get("data_source", "ingest_api")


@router.get("/services")
def services(project_id: int | None = None, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    out = []
    svc_stmt = select(Service).where(Service.organization_id == principal.organization_id).order_by(Service.name)
    if project_id is not None:
        svc_stmt = svc_stmt.where(Service.project_id == project_id)
    org_svcs = list(db.scalars(svc_stmt))
    org_svc_ids = [sv.id for sv in org_svcs]
    open_counts = dict(db.execute(select(Incident.service_id, func.count()).where(
        Incident.status.in_(OPEN_STATUSES), Incident.service_id.in_(org_svc_ids or [-1]))
                                  .group_by(Incident.service_id)).all())
    for sv in org_svcs:
        latest = _latest_sample(db, sv.id)
        model = model_for(sv)
        out.append({**row(sv), "latest_metrics": row(latest, ("id", "service_id")),
                    "open_incidents": open_counts.get(sv.id, 0),
                    "model": {"trained": bool(model), "source": model.source if model else None},
                    "data_source": _data_source(sv)})
    return out


@router.get("/services/{name}")
def service_detail(name: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    sv = db.scalar(select(Service).where(Service.name == name, Service.organization_id == principal.organization_id))
    if not sv:
        raise not_found("service")
    deps = list(db.scalars(select(Deployment).where(Deployment.service_id == sv.id).order_by(Deployment.deployed_at.desc()).limit(10)))
    model = model_for(sv)
    return {**row(sv), "latest_metrics": row(_latest_sample(db, sv.id), ("id", "service_id")),
            "deployments": [row(d) for d in deps], "model": model.summary() if model else None}


@router.get("/metrics")
def metrics(service: str | None = None, project_id: int | None = None, minutes: int = Query(30, ge=1, le=1440),
            limit: int = Query(720, ge=1, le=5000), principal: Principal = Depends(get_principal),
            db: Session = Depends(get_db)):
    """Time series per service, strictly scoped to the caller's organization."""
    svc_stmt = select(Service).where(Service.organization_id == principal.organization_id)
    if project_id is not None:
        svc_stmt = svc_stmt.where(Service.project_id == project_id)
    names = {sv.id: sv.name for sv in db.scalars(svc_stmt)}
    if not names:
        return {"features": FEATURES, "minutes": minutes, "series": {}}
    stmt = select(MetricSample).where(MetricSample.timestamp >= since(minutes), MetricSample.service_id.in_(list(names.keys())))
    if service:
        sid = next((i for i, n in names.items() if n == service), None)
        if sid is None:
            raise not_found("service")
        stmt = stmt.where(MetricSample.service_id == sid)
    rows = list(db.scalars(stmt.order_by(MetricSample.timestamp.desc()).limit(limit)))
    flagged = set(db.scalars(select(Anomaly.metric_sample_id).where(Anomaly.metric_sample_id.in_([r.id for r in rows]))))
    series: dict[str, list] = {}
    for r in reversed(rows):
        series.setdefault(names[r.service_id], []).append(
            {"timestamp": r.timestamp, "is_simulated": r.is_simulated, "anomaly": r.id in flagged,
             **{f: getattr(r, f) for f in FEATURES}})
    return {"features": FEATURES, "minutes": minutes, "series": series}


@router.get("/logs")
def logs(service: str | None = None, project_id: int | None = None, level: str | None = None,
         minutes: int = Query(60, ge=1, le=1440), limit: int = Query(200, ge=1, le=2000),
         principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    svc_stmt = select(Service).where(Service.organization_id == principal.organization_id)
    if project_id is not None:
        svc_stmt = svc_stmt.where(Service.project_id == project_id)
    names = {sv.id: sv.name for sv in db.scalars(svc_stmt)}
    if not names:
        return []
    ids = [i for i, n in names.items() if n == service] if service else list(names.keys())
    if service and not ids:
        raise not_found("service")
    recs = query_logs(db, ids, since(minutes), tuple(level.upper().split(",")) if level else None, limit)
    return [{**row(r), "service": names.get(r.service_id)} for r in recs]


@router.get("/dashboard/overview")
def overview(project_id: int | None = None, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    svc_stmt = select(Service).where(Service.organization_id == principal.organization_id)
    if project_id is not None:
        svc_stmt = svc_stmt.where(Service.project_id == project_id)
    svcs = list(db.scalars(svc_stmt))
    svc_ids = [sv.id for sv in svcs] or [-1]
    status_counts: dict[str, int] = {}
    for sv in svcs:
        status_counts[sv.status] = status_counts.get(sv.status, 0) + 1
    inc_filter = [Incident.organization_id == principal.organization_id]
    if project_id is not None:
        inc_filter.append(Incident.project_id == project_id)
    open_inc = list(db.scalars(select(Incident).where(*inc_filter, Incident.status.in_(OPEN_STATUSES))
                               .order_by(Incident.detected_at.desc())))
    recent = list(db.scalars(select(Incident).where(*inc_filter).order_by(Incident.detected_at.desc()).limit(8)))
    resolved = list(db.scalars(select(Incident).where(*inc_filter, Incident.resolved_at.is_not(None))))
    durations = [(i.resolved_at - i.detected_at).total_seconds() for i in resolved if i.detected_at]
    anoms_hour = db.scalar(select(func.count()).select_from(Anomaly).where(
        Anomaly.service_id.in_(svc_ids), Anomaly.timestamp >= since(60))) or 0
    phys_hour = db.scalar(select(func.count()).select_from(PhysicalAnomaly).where(PhysicalAnomaly.timestamp >= since(60))) or 0
    inc_ids = [i.id for i in open_inc] or [-1]
    pending = db.scalar(select(func.count()).select_from(RemediationAction).where(
        RemediationAction.incident_id.in_(inc_ids), RemediationAction.status == "proposed")) or 0
    research = db.scalar(select(func.count()).select_from(OlostepResearch).where(OlostepResearch.status == "success")) or 0
    missions_waiting = db.scalar(select(func.count()).select_from(InspectionMission)
                                 .where(InspectionMission.status == "awaiting_approval")) or 0
    assets = list(db.scalars(select(PhysicalAsset)))
    rack_samples = [
        db.scalar(select(PhysicalTelemetry).where(PhysicalTelemetry.asset_id == a.id)
                  .order_by(PhysicalTelemetry.timestamp.desc()).limit(1))
        for a in assets if a.kind == "server_rack"
    ]
    rack_temps = [t.temperature for t in rack_samples if t and t.temperature is not None]
    latest_samples = [s for sv in svcs if (s := _latest_sample(db, sv.id)) is not None]
    cpus = [s.cpu for s in latest_samples if s.cpu is not None]
    mems = [s.memory for s in latest_samples if s.memory is not None]
    lats = [s.latency_ms for s in latest_samples if s.latency_ms is not None]
    errs = [s.error_rate for s in latest_samples if s.error_rate is not None]
    avg_cpu = round(sum(cpus) / len(cpus), 1) if cpus else None
    avg_mem = round(sum(mems) / len(mems), 1) if mems else None
    avg_lat = round(sum(lats) / len(lats), 1) if lats else None
    avg_err = round(sum(errs) / len(errs), 2) if errs else None
    names = {sv.id: sv.name for sv in svcs}
    buckets: dict[str, int] = {}
    for ts in db.scalars(select(Anomaly.timestamp).where(Anomaly.timestamp >= since(60))):
        k = ts.strftime("%Y-%m-%dT%H:%M")
        buckets[k] = buckets.get(k, 0) + 1
    deps = dependency_health()
    s = get_settings()
    return {
        "generated_at": datetime.now(timezone.utc),
        "services": {"total": len(svcs), "by_status": status_counts,
                     "simulated": sum(sv.is_simulated for sv in svcs), "real": sum(not sv.is_simulated for sv in svcs)},
        "incidents": {"open": len(open_inc), "critical_open": sum(i.severity == "critical" for i in open_inc),
                      "resolved": len(resolved),
                      "mttr_seconds": round(sum(durations) / len(durations)) if durations else None,
                      "recent": [{**row(i, ("stage_log", "description")), "service": names.get(i.service_id)} for i in recent]},
        "anomalies": {"last_hour": anoms_hour, "physical_last_hour": phys_hour,
                      "timeline": [{"minute": m, "count": c} for m, c in sorted(buckets.items())]},
        "remediation": {"awaiting_approval": pending},
        "olostep": {"successful_research_calls": research, "configured": s.olostep_configured},
        "physical": {"assets": len(assets), "critical": sum(a.status == "critical" for a in assets),
                     "degraded": sum(a.status == "degraded" for a in assets), "missions_awaiting_approval": missions_waiting,
                     "cooling_fault_active": physical_collector.sim.active},
        "active_scenarios": simulator.snapshot()["active_scenarios"],
        "telemetry": {
            "avg_cpu_pct": avg_cpu,
            "avg_memory_pct": avg_mem,
            "avg_latency_ms": avg_lat,
            "avg_error_rate_pct": avg_err,
            "rack_temperature_c": round(max(rack_temps), 1) if rack_temps else None,
        },
        "data_sources": [
            {"name": "Simulated service telemetry", "type": "simulated", "status": "active" if s.demo_mode else "off"},
            {"name": "Real host metrics (psutil, incidentpilot-backend)", "type": "real", "status": "active"},
            {"name": "Application logs (simulated services)", "type": "simulated", "status": "active" if s.demo_mode else "off"},
            {"name": "Prometheus /metrics exporter", "type": "real", "status": "active"},
            {"name": "ML anomaly detection (Isolation Forest + z-score)", "type": "ml",
             "status": f"{sum(1 for sv in svcs if model_for(sv))} models loaded"},
            {"name": "Olostep web research", "type": "external", "status": deps["olostep"]},
            {"name": "Cyberwave digital twins", "type": "external", "status": deps["cyberwave"]},
            {"name": "Simulated environmental sensors (DC1)", "type": "simulated",
             "status": "active" if s.physical_sim_enabled else "off"},
            {"name": "LLM report writer", "type": "external", "status": deps["llm"]},
        ],
        "dependencies": deps,
    }


@router.get("/audit")
def audit_log(incident_id: int | None = None, limit: int = Query(100, ge=1, le=1000),
              principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    stmt = select(AuditLog).where(
        (AuditLog.organization_id == principal.organization_id) | (AuditLog.organization_id.is_(None))
        if not principal.authenticated else AuditLog.organization_id == principal.organization_id
    ).order_by(AuditLog.timestamp.desc()).limit(limit)
    if incident_id:
        stmt = stmt.where(AuditLog.incident_id == incident_id)
    return [row(a) for a in db.scalars(stmt)]


@router.get("/settings")
def settings_view():
    """Non-secret configuration. Credentials are reported only as configured / not configured."""
    s = get_settings()
    return {
        "environment": s.environment, "demo_mode": s.demo_mode, "tick_seconds": s.tick_seconds,
        "incident_rules": {"min_anomalies": s.incident_min_anomalies, "window": s.incident_window,
                           "verification_ticks": s.verification_ticks},
        "integrations": {"olostep": {"configured": s.olostep_configured, "base_url": s.olostep_base_url,
                                     "research_enabled": s.olostep_research_enabled},
                         "cyberwave": {"configured": s.cyberwave_configured, "base_url": s.cyberwave_base_url,
                                       "control_mode": s.cyberwave_control_mode,
                                       "billable_simulation_allowed": s.cyberwave_allow_billable_simulation,
                                       "live_hardware_allowed": False, "a2a_enabled": s.cyberwave_a2a_enabled,
                                       "max_move_m": s.cyberwave_max_move_m,
                                       "robot_registry_id": s.cyberwave_robot_registry_id,
                                       "camera_registry_id": s.cyberwave_camera_registry_id},
                         "llm": {"configured": s.llm_configured, "model": s.llm_model}},
        "physical_thresholds": {"temperature_c": [s.rack_temp_min_c, s.rack_temp_max_c],
                                "humidity_pct": [s.humidity_min_pct, s.humidity_max_pct],
                                "vibration_max_mm_s": s.vibration_max_mm_s,
                                "note": "Configurable demo thresholds, not universal safety standards."},
        "api_key_required_for_actions": bool(s.app_api_key),
        "observability": {"loki": bool(s.loki_url), "otlp": bool(s.otel_exporter_otlp_endpoint)},
    }


@router.get("/simulation/scenarios")
def scenarios():
    items = [{"key": k, "title": d.title, "description": d.description, "primary_service": d.primary_service,
              "resolved_by": d.resolved_by} for k, d in SCENARIOS.items() if k != "rack_thermal_throttling"]
    items.append({"key": PHYSICAL_SCENARIO, "title": "Server Rack 04 overheating (CRAC-02 airflow fault)",
                  "description": "Simulated cooling degradation: Rack 04 inlet rises to ~38°C; payments-service on that "
                                 "rack shows CPU thermal throttling. Cleared by restoring cooling.",
                  "primary_service": "dc1-facility", "resolved_by": ["restore_cooling (physical)"]})
    return {"scenarios": items, "state": simulator.snapshot(), "physical_fault_active": physical_collector.sim.active}


@router.post("/simulation/inject", dependencies=[Depends(require_api_key)])
def inject(req: ScenarioRequest, db: Session = Depends(get_db)):
    if req.scenario == PHYSICAL_SCENARIO:
        physical_collector.inject()
    elif req.scenario in SCENARIOS:
        simulator.inject(req.scenario)
    else:
        raise HTTPException(400, f"unknown scenario '{req.scenario}'")
    audit(db, req.requested_by, "simulation.fault_injected", "scenario", req.scenario, simulated=True)
    db.commit()
    return {"injected": req.scenario, "state": simulator.snapshot()}


@router.post("/simulation/start-demo", dependencies=[Depends(require_api_key)])
def start_demo(req: ScenarioRequest | None = None, db: Session = Depends(get_db)):
    """Inject the Rack 04 overheating demo scenario and immediately advance ticks so the incident opens."""
    actor = req.requested_by if req else "oncall"
    physical_collector.inject()
    audit(db, actor, "simulation.demo_started", "scenario", PHYSICAL_SCENARIO, simulated=True)
    db.commit()
    opened: list[int] = []
    ticks_needed = max(1, get_settings().incident_min_anomalies)
    for _ in range(ticks_needed):
        res = monitoring_engine.tick()
        opened.extend(res.get("incidents_opened", []))
    return {"status": "demo_started", "scenario": PHYSICAL_SCENARIO, "ticks_run": ticks_needed,
            "opened_incidents": opened, "state": simulator.snapshot()}


@router.post("/simulation/clear", dependencies=[Depends(require_api_key)])
def clear(req: dict | None = Body(default=None), db: Session = Depends(get_db)):
    key = (req or {}).get("scenario")
    actor = (req or {}).get("requested_by") or "oncall"
    cleared = []
    if key in (None, PHYSICAL_SCENARIO) and physical_collector.restore():
        cleared.append(PHYSICAL_SCENARIO)
    if key != PHYSICAL_SCENARIO:
        cleared += simulator.clear(key)
    audit(db, actor, "simulation.cleared", "scenario", key or "all", cleared=cleared)
    db.commit()
    return {"cleared": cleared, "state": simulator.snapshot()}


@router.get("/events")
def events(limit: int = Query(50, ge=1, le=500), principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Recent WARN/ERROR logs across the organization's services."""
    names = {sv.id: (sv.name, sv.is_simulated) for sv in db.scalars(
        select(Service).where(Service.organization_id == principal.organization_id))}
    if not names:
        return []
    recs = db.scalars(select(LogRecord).where(
        LogRecord.service_id.in_(list(names.keys())),
        LogRecord.level.in_(("WARN", "ERROR", "FATAL")),
    ).order_by(LogRecord.timestamp.desc()).limit(limit))
    return [{**row(r), "service": names.get(r.service_id, ("?", True))[0]} for r in recs]
