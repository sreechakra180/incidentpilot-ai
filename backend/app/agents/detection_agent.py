"""AGENT 1 — Monitoring agent: confirms the abnormal behaviour behind an incident from stored
ML anomaly records (no anomalies are invented: it only aggregates what detection persisted)."""
from __future__ import annotations

from sqlalchemy import select

from app.agents.common import record_evidence, set_stage
from app.agents.state import InvestigationState
from app.database.models import Anomaly, Incident, Service
from app.database.session import session_scope

AGENT = "monitoring_agent"


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "monitoring", 10, "Reviewing ML anomaly records", AGENT, status="investigating")
    with session_scope() as db:
        inc = db.get(Incident, incident_id)
        svc = db.get(Service, inc.service_id)
        anomalies = list(db.scalars(select(Anomaly).where(Anomaly.incident_id == incident_id)
                                    .order_by(Anomaly.timestamp)))
        svc_names = {a.service_id: db.get(Service, a.service_id).name for a in anomalies}
        primary = svc.name
        physical = inc.category.startswith("physical")
        dependencies = list(svc.dependencies or [])
        dependents = [s.name for s in db.scalars(select(Service).where(Service.project_id == inc.project_id))
                      if primary in (s.dependencies or [])]
        rows = [{"service": svc_names[a.service_id], "ts": a.timestamp, "score": a.score, "category": a.category,
                 "contrib": a.contributing_features, "detector": a.detector, "model": a.model_version} for a in anomalies]

    scope = list(dict.fromkeys([primary, *dependencies, *dependents, *[r["service"] for r in rows]]))
    if not rows:
        return {"service": primary, "scope_services": scope, "abnormal_features": [], "evidence": [],
                "notes": ["Physical incident: environmental anomalies are reviewed by the physical investigation agent."
                          if physical else
                          "No software anomaly records are linked to this incident; continuing with telemetry review."]}

    evidence = []
    abnormal: list[dict] = []
    for service in dict.fromkeys(r["service"] for r in rows):
        srows = [r for r in rows if r["service"] == service]
        feats: dict[str, list[float]] = {}
        for r in srows:
            for f, z in r["contrib"].items():
                feats.setdefault(f, []).append(z)
        elevated = sorted(((f, max(zs)) for f, zs in feats.items() if max(zs) >= 3), key=lambda x: -x[1])
        for f, z in elevated:
            abnormal.append({"service": service, "feature": f, "max_z": round(z, 2)})
        content = (f"{len(srows)} anomalous samples between {srows[0]['ts'].isoformat()} and {srows[-1]['ts'].isoformat()}; "
                   f"max anomaly score {max(r['score'] for r in srows):.3f}; elevated features: "
                   + (", ".join(f"{f} (z={z:.1f})" for f, z in elevated) or "none above z=3")
                   + f"; categories: {', '.join(sorted({r['category'] for r in srows}))}")
        evidence.append(record_evidence(
            incident_id, "confirmed_evidence", "anomaly", f"ml:{srows[-1]['detector']}",
            f"Anomalies on {service}", content,
            data={"count": len(srows), "categories": sorted({r["category"] for r in srows}),
                  "model_version": srows[-1]["model"], "elevated": dict(elevated)},
            observed_at=srows[-1]["ts"], service=service).model_dump())
    return {"service": primary, "scope_services": scope, "abnormal_features": abnormal, "evidence": evidence,
            "notes": [f"Monitoring agent confirmed {len(rows)} anomalous samples across {len(evidence)} service(s)."]}
