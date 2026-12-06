"""Physical infrastructure: assets, telemetry, anomalies, physical incidents and their software correlation."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, not_found, require_api_key, since
from app.database.models import Incident, InspectionMission, PhysicalAnomaly, PhysicalAsset, PhysicalTelemetry, Service
from app.schemas import row
from app.services.audit_service import audit
from app.services.physical_service import physical_collector

router = APIRouter(prefix="/api/physical", tags=["physical"])
TELEMETRY_FIELDS = ("temperature", "humidity", "vibration", "equipment_status", "battery_level", "robot_status",
                    "sensor_connected")


@router.get("/assets")
def assets(db: Session = Depends(get_db)):
    out = []
    for a in db.scalars(select(PhysicalAsset).order_by(PhysicalAsset.kind.desc(), PhysicalAsset.asset_key)):
        t = db.scalar(select(PhysicalTelemetry).where(PhysicalTelemetry.asset_id == a.id)
                      .order_by(PhysicalTelemetry.timestamp.desc()).limit(1))
        out.append({**row(a), "latest": row(t, ("asset_id",))})
    return out


@router.get("/telemetry")
def telemetry(asset: str, minutes: int = Query(30, ge=1, le=1440), db: Session = Depends(get_db)):
    a = db.scalar(select(PhysicalAsset).where(PhysicalAsset.asset_key == asset))
    if not a:
        raise not_found("asset")
    rows = db.scalars(select(PhysicalTelemetry).where(PhysicalTelemetry.asset_id == a.id,
                                                      PhysicalTelemetry.timestamp >= since(minutes))
                      .order_by(PhysicalTelemetry.timestamp).limit(2000))
    return {"asset": row(a), "series": [{"timestamp": t.timestamp, "source": t.source,
                                         **{f: getattr(t, f) for f in TELEMETRY_FIELDS}} for t in rows]}


@router.get("/anomalies")
def anomalies(asset: str | None = None, minutes: int = Query(60, ge=1, le=1440), limit: int = Query(200, ge=1, le=2000),
              db: Session = Depends(get_db)):
    names = {a.id: (a.asset_key, a.name) for a in db.scalars(select(PhysicalAsset))}
    stmt = select(PhysicalAnomaly).where(PhysicalAnomaly.timestamp >= since(minutes))
    if asset:
        aid = next((i for i, (k, _) in names.items() if k == asset), None)
        if aid is None:
            raise not_found("asset")
        stmt = stmt.where(PhysicalAnomaly.asset_id == aid)
    return [{**row(x), "asset_key": names[x.asset_id][0], "asset": names[x.asset_id][1]}
            for x in db.scalars(stmt.order_by(PhysicalAnomaly.timestamp.desc()).limit(limit))]


@router.get("/incidents")
def incidents(db: Session = Depends(get_db)):
    """Physical incidents with the affected assets and overlapping incidents of services hosted on them."""
    svc = {s.id: s.name for s in db.scalars(select(Service))}
    out = []
    for inc in db.scalars(select(Incident).where(Incident.category.startswith("physical")).order_by(Incident.detected_at.desc())):
        aids = set(db.scalars(select(PhysicalAnomaly.asset_id).where(PhysicalAnomaly.incident_id == inc.id)))
        alist = [db.get(PhysicalAsset, i) for i in aids]
        hosted = sorted({h for a in alist for h in (a.hosted_services or [])})
        hosted_ids = [i for i, n in svc.items() if n in hosted]
        lo, hi = inc.detected_at - timedelta(minutes=15), (inc.resolved_at or inc.detected_at) + timedelta(minutes=30)
        related = list(db.scalars(select(Incident).where(Incident.service_id.in_(hosted_ids), Incident.id != inc.id,
                                                         Incident.detected_at >= lo, Incident.detected_at <= hi)))
        missions = list(db.scalars(select(InspectionMission).where(InspectionMission.incident_id == inc.id)))
        out.append({**row(inc, ("stage_log",)), "service": svc.get(inc.service_id),
                    "assets": [{"asset_key": a.asset_key, "name": a.name, "status": a.status} for a in alist],
                    "hosted_services": hosted,
                    "related_software_incidents": [{**row(r, ("stage_log", "description")), "service": svc.get(r.service_id)}
                                                   for r in related],
                    "inspection_missions": [{"id": m.id, "status": m.status, "mode": m.mode} for m in missions]})
    return out


@router.post("/cooling/restore", dependencies=[Depends(require_api_key)])
def restore_cooling(db: Session = Depends(get_db)):
    """Demo control: restore simulated CRAC-02 airflow (clears the simulated overheating fault)."""
    was_active = physical_collector.restore()
    audit(db, "oncall", "simulation.cooling_restored", "physical_asset", "crac-02", simulated=True, was_active=was_active)
    db.commit()
    return {"restored": was_active, "note": "Simulated environment only."}
