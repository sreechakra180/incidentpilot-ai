"""AGENT 3 — Root cause analysis agent + evidence correlation.

Hypotheses come from a signature library matched against CONFIRMED evidence only.
Each hypothesis cites the evidence ids that matched; signals that were expected but not
observed are listed as `missing_signals`. Correlation compares external documentation with
each hypothesis and states explicitly whether it supports it — never treating it as proof.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.agents.common import record_evidence, set_stage
from app.agents.state import Correlation, Hypothesis, InvestigationState

AGENT = "root_cause_agent"


@dataclass
class Signature:
    id: str
    title: str
    category: str
    component: str
    description: str
    log_patterns: list[str]
    metric_features: list[str]
    research_query: str
    doc_domains: list[str]
    keywords: list[str]
    needs_deployment: bool = False
    deployment_bonus: bool = False
    dependency_signal: bool = False
    physical_features: list[str] = field(default_factory=list)
    reference_url: str | None = None  # curated official page: one low-cost scrape instead of a search


SIGNATURES: list[Signature] = [
    Signature(
        "db_pool_exhaustion", "Database connection pool exhaustion", "database",
        "PostgreSQL / SQLAlchemy connection pool",
        "Application connection pools and PostgreSQL connection slots are exhausted, so requests wait for a "
        "connection and time out.",
        [r"QueuePool limit", r"too many clients", r"connection slots are reserved", r"could not acquire database connection"],
        ["db_connections", "latency_ms", "error_rate"],
        "PostgreSQL \"sorry, too many clients already\" SQLAlchemy QueuePool limit overflow connection timed out",
        ["postgresql.org", "docs.sqlalchemy.org"],
        ["max_connections", "pool_size", "max_overflow", "pool_timeout", "too many clients", "connection pool", "queuepool", "timeout"],
        deployment_bonus=True,
    ),
    Signature(
        "connection_leak_after_deploy", "Connection leak introduced by a recent deployment", "deployment",
        "Application release / DB session handling",
        "Connection usage rose after a new release; sessions are likely not returned to the pool.",
        [r"QueuePool limit", r"too many clients"],
        ["db_connections"],
        "SQLAlchemy session not closed connection leak QueuePool overflow best practices",
        ["docs.sqlalchemy.org", "postgresql.org"],
        ["session", "close", "leak", "checked out", "context manager", "pool", "return"],
        needs_deployment=True,
    ),
    Signature(
        "memory_leak", "Memory leak causing OOM kills", "memory",
        "Application worker process memory / container OOM",
        "Memory grows until workers are OOM-killed, increasing latency and errors.",
        [r"OOMKilled", r"heap usage", r"GC overhead", r"OutOfMemory"],
        ["memory", "latency_ms"],
        "container OOMKilled exit code 137 memory limit troubleshooting",
        ["kubernetes.io", "docs.docker.com"],
        ["oomkilled", "memory limit", "137", "out of memory", "leak", "restart"],
    ),
    Signature(
        "cpu_saturation", "CPU / worker saturation under load", "compute",
        "NGINX gateway workers",
        "Gateway workers are saturated; requests queue and upstream calls time out.",
        [r"thread pool saturated", r"upstream request timeout", r"queueing requests"],
        ["cpu", "latency_ms"],
        "NGINX upstream timed out worker_connections high CPU scaling",
        ["nginx.org", "kubernetes.io"],
        ["worker_processes", "worker_connections", "upstream timed out", "cpu", "scale", "load"],
    ),
    Signature(
        "deployment_regression", "Code regression in a recent deployment", "deployment",
        "Application release",
        "Error rate rose right after a release and errors come from application code paths.",
        [r"500 Internal Server Error", r"AttributeError", r"Unhandled exception", r"Traceback"],
        ["error_rate"],
        "Python AttributeError 'NoneType' object has no attribute production regression rollback",
        ["docs.python.org"],
        ["attributeerror", "nonetype", "none", "exception", "rollback"],
        needs_deployment=True,
    ),
    Signature(
        "downstream_dependency", "Failure propagated from a downstream dependency", "dependency",
        "Service dependency chain",
        "This service's errors/latency follow anomalies in a service it depends on.",
        [r"upstream .* responded 5\d\d", r"upstream request timeout"],
        ["latency_ms", "error_rate"],
        "microservices cascading failure upstream 503 timeout circuit breaker",
        ["learn.microsoft.com", "docs.aws.amazon.com"],
        ["upstream", "cascading", "circuit breaker", "timeout", "503", "dependency"],
        dependency_signal=True,
    ),
    Signature(
        "rack_overheating", "Rack overheating from cooling degradation", "physical",
        "Data-centre cooling (CRAC unit / airflow)",
        "Rack inlet temperature is above its expected range while cooling equipment reports degraded output; "
        "server CPU throttling and fan-speed increases can follow.",
        [r"inlet temperature", r"thermal", r"CRAC", r"cooling", r"fan speed"],
        [],
        "data center server rack high inlet temperature CRAC cooling failure troubleshooting ASHRAE recommended range",
        ["ashrae.org", "dell.com", "hpe.com", "schneider-electric.com", "vertiv.com"],
        ["inlet", "temperature", "cooling", "crac", "airflow", "thermal", "fan", "ashrae", "throttl"],
        physical_features=["temperature"],
        # US EPA ENERGY STAR guidance citing the ASHRAE recommended server-inlet range.
        reference_url="https://www.energystar.gov/products/data_center_equipment/"
                      "5-simple-ways-avoid-energy-waste-your-data-center/raise-temperature",
    ),
]


def _label(c: float) -> str:
    return "high" if c >= 0.75 else "medium" if c >= 0.5 else "low"


def _match(sig: Signature, evidence: list[dict], primary: str, now: datetime) -> Hypothesis | None:
    logs = [e for e in evidence if e["kind"] == "log"]
    metrics = [e for e in evidence if e["kind"] == "metric"]
    deploys = [e for e in evidence if e["kind"] == "deployment" and e["data"].get("status") == "active"]
    physical = [e for e in evidence if e["kind"] == "physical_telemetry"]

    matched_patterns: set[str] = set()
    support: list[int] = []
    target = primary
    sw_services: dict[str, int] = {}  # service -> matched software evidence count
    for e in logs:
        for p in sig.log_patterns:
            if re.search(p, e["content"], re.I):
                matched_patterns.add(p)
                support.append(e["id"])
                sw_services[e["service"]] = sw_services.get(e["service"], 0) + 1
                if sig.id in ("db_pool_exhaustion", "connection_leak_after_deploy") and "QueuePool" in e["content"]:
                    target = e["service"] or target
    matched_metrics: set[str] = set()
    dep_services: set[str] = set()
    for e in metrics:
        hits = [f for f in sig.metric_features if f in e["data"].get("elevated", [])]
        if hits:
            matched_metrics.update(hits)
            support.append(e["id"])
            sw_services[e["service"]] = sw_services.get(e["service"], 0) + 1
            if e["service"] != primary:
                dep_services.add(e["service"])
    matched_physical: set[str] = set()
    for e in physical:
        hits = [f for f in sig.physical_features if f in e["data"].get("out_of_range", [])]
        if hits:
            matched_physical.update(hits)
            support.append(e["id"])

    log_score = min(1.0, len(matched_patterns) / 2) if sig.log_patterns else 0.0
    metric_score = len(matched_metrics) / len(sig.metric_features) if sig.metric_features else 0.0
    physical_score = len(matched_physical) / len(sig.physical_features) if sig.physical_features else 0.0

    deployment = None
    if (sig.needs_deployment or sig.deployment_bonus) and deploys:
        d = deploys[0]
        deployment = {"service": d["service"], **{k: d["data"].get(k) for k in ("version", "previous_version", "deployed_at")}}
        support.append(d["id"])
    if sig.needs_deployment and not deployment:
        return None
    if sig.dependency_signal and not dep_services:
        return None
    if sig.physical_features:
        if not matched_physical:
            return None
        confidence = 0.55 * physical_score + 0.3 * log_score + (0.15 if metric_score else 0)
    else:
        if log_score == 0 and metric_score < 0.5:
            return None
        confidence = 0.45 * log_score + 0.4 * metric_score
        if deployment:
            confidence += 0.15
        if sig.dependency_signal:
            confidence = min(confidence, 0.6)
    if not sig.physical_features and target == primary and primary not in sw_services and sw_services:
        # e.g. a physical (facility) incident: act on the service the software evidence came from
        target = max(sw_services, key=sw_services.get) or primary
    missing = [f"log pattern /{p}/ not observed" for p in sig.log_patterns if p not in matched_patterns][:2]
    missing += [f"{f} not elevated" for f in sig.metric_features if f not in matched_metrics]
    title = sig.title
    if deployment:
        title += f" ({deployment['service']} {deployment.get('previous_version')} → {deployment.get('version')})"
        if sig.needs_deployment:
            target = deployment["service"]
    if sig.dependency_signal:
        title += f" ({', '.join(sorted(dep_services))})"
    return Hypothesis(
        id=sig.id, title=title, category=sig.category, description=sig.description, component=sig.component,
        confidence=round(min(confidence, 0.95), 2), confidence_label=_label(confidence),
        supporting_evidence_ids=sorted(set(support)), missing_signals=missing,
        research_query=sig.research_query, doc_domains=sig.doc_domains, keywords=sig.keywords,
        reference_url=sig.reference_url,
        target_service=target, deployment=deployment,
    )


def generate_hypotheses(evidence: list[dict], primary: str) -> list[Hypothesis]:
    now = datetime.utcnow()
    out = [h for s in SIGNATURES if (h := _match(s, evidence, primary, now))]
    return sorted(out, key=lambda h: -h.confidence)


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "root_cause_analysis", 45, "Correlating evidence against failure signatures", AGENT)
    hyps = generate_hypotheses(state.get("evidence", []), state["service"])
    out = []
    for h in hyps:
        rec = record_evidence(
            incident_id, "hypothesis", "hypothesis", f"rca:{h.id}", h.title,
            f"{h.description} Confidence {h.confidence:.2f} ({h.confidence_label}). "
            f"Supported by evidence {', '.join(f'E{i}' for i in h.supporting_evidence_ids)}.",
            data=h.model_dump(), service=h.target_service)
        h.evidence_record_id = rec.id
        out.append(h.model_dump())
    note = f"RCA agent produced {len(out)} hypothesis(es)." if out else \
        "RCA agent found no signature matching the confirmed evidence; no root cause is asserted."
    return {"hypotheses": out, "notes": [note]}


# ------------------------- correlation (evidence ↔ external docs) -------------------------

def correlate(hypotheses: list[dict], docs: list[dict], answers: list[dict]) -> list[Correlation]:
    out: list[Correlation] = []
    for h in hypotheses:
        kws = [k.lower() for k in h.get("keywords", [])]
        for d in [x for x in docs if x["hypothesis_id"] == h["id"]]:
            text = f"{d.get('title', '')} {d.get('excerpt', '')}".lower()
            matched = [k for k in kws if k in text]
            if len(matched) >= 2:
                verdict = "supports"
                why = (f"The {d['credibility']} source describes the mechanism behind this hypothesis "
                       f"(mentions {', '.join(matched[:5])}). It explains how such failures occur in general; "
                       f"it does not prove that this is what happened here — the internal evidence does that.")
            elif len(matched) == 1:
                verdict = "inconclusive"
                why = f"The source only mentions '{matched[0]}'; it is related but does not describe this failure mode."
            else:
                verdict = "does_not_support"
                why = "The retrieved content does not discuss this failure mode; it neither supports nor refutes it."
            out.append(Correlation(hypothesis_id=h["id"], source_url=d["url"], verdict=verdict, matched_terms=matched, explanation=why))
        for a in [x for x in answers if x["hypothesis_id"] == h["id"]]:
            if a.get("fully_not_found"):
                out.append(Correlation(hypothesis_id=h["id"], source_url=(a.get("sources") or ["olostep:answers"])[0],
                                       verdict="inconclusive", matched_terms=[],
                                       explanation="Olostep Answers returned NOT_FOUND: no verifiable external answer."))
                continue
            text = str(a.get("answer", "")).lower()
            matched = [k for k in kws if k in text]
            out.append(Correlation(
                hypothesis_id=h["id"], source_url=(a.get("sources") or ["olostep:answers"])[0],
                verdict="supports" if len(matched) >= 2 else "inconclusive", matched_terms=matched,
                explanation=("Research answer lists causes consistent with this hypothesis; it is general guidance, not "
                             "evidence of this incident.") if len(matched) >= 2 else
                            "Research answer is only loosely related to this hypothesis."))
    return out
