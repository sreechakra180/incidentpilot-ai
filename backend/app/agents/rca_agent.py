"""AGENT 3 — Root cause analysis agent + evidence correlation.

There is no library of failure signatures. A hypothesis is assembled from what was measured:

* which service changed in a way its dependencies do not explain (ml/root_cause.py);
* what else points at that service: errors that are new since onset, a release that went out just
  before it, or a problem Kubernetes itself reports (OOMKilled, ImagePullBackOff, ...).

The mechanism is named after the metric or platform fact that drives it, so an unfamiliar failure
still gets a located, evidence-backed hypothesis. Each hypothesis cites the evidence ids it rests on;
what would strengthen it but was not observed is listed as `missing_signals`.

Correlation compares external documentation with each hypothesis and states explicitly whether it
supports it — never treating it as proof.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.agents.common import record_evidence, set_stage
from app.agents.state import Correlation, Hypothesis, InvestigationState
from app.ml.root_cause import MetricChange, rank_root_causes

AGENT = "root_cause_agent"
MAX_HYPOTHESES = 4
RELEASE_SLACK = timedelta(seconds=30)  # samples are seconds apart, so a fault can be seen just before its release is
RELEASE_WINDOW = timedelta(minutes=30)
# Added to a service's metric score (typically 1.5-5) when independent evidence also points at it.
LOG_WEIGHT, RELEASE_WEIGHT, PLATFORM_WEIGHT = 0.5, 1.0, 2.0


@dataclass(frozen=True)
class Mechanism:
    """How to describe a kind of change. Describes; never decides which service is at fault."""
    category: str
    up: str
    down: str
    component: str
    keywords: tuple[str, ...]


MECHANISMS: dict[str, Mechanism] = {
    "db_connections": Mechanism("database", "Database connection saturation", "Loss of database connections",
                                "Connection pool / database sessions",
                                ("connection pool", "max_connections", "pool_size", "session", "timeout", "leak")),
    "memory": Mechanism("memory", "Memory growth", "Memory drop (process restart)", "Process / container memory",
                        ("memory limit", "out of memory", "oomkilled", "leak", "heap", "restart")),
    "cpu": Mechanism("compute", "CPU saturation", "CPU drop (work stopped arriving)", "Compute / workers",
                     ("cpu", "scale", "load", "worker", "throttl", "limit")),
    "disk": Mechanism("disk", "Disk usage growth", "Disk usage drop", "Storage volume",
                      ("disk", "space", "retention", "volume", "inode", "log rotation")),
    "network": Mechanism("network", "Traffic surge", "Traffic drop", "Network / request volume",
                         ("traffic", "bandwidth", "rate limit", "load", "connection")),
    "latency_ms": Mechanism("application", "Slow responses originating in the service", "Latency drop",
                            "Application request path", ("latency", "timeout", "slow", "retry", "packet loss")),
    "error_rate": Mechanism("application", "Errors originating in the service", "Error-rate drop",
                            "Application code", ("exception", "error", "rollback", "500")),
    "logs": Mechanism("application", "New errors originating in the service", "", "Application code",
                      ("exception", "error", "rollback")),
}
# Reasons as reported by the Kubernetes API (container state / pod condition), not text matching.
PLATFORM_MECHANISMS: dict[str, Mechanism] = {
    "OOMKilled": Mechanism("memory", "Container killed for exceeding its memory limit", "", "Container memory limit",
                           ("oomkilled", "memory limit", "137", "out of memory", "leak")),
    "ImagePullBackOff": Mechanism("image", "Container image cannot be pulled", "", "Image reference / registry access",
                                  ("imagepullbackoff", "registry", "imagepullsecrets", "tag", "image")),
    "CreateContainerConfigError": Mechanism("configuration", "Container configuration is invalid", "",
                                            "ConfigMap / Secret reference", ("configmap", "secret", "environment")),
    "Unschedulable": Mechanism("capacity", "No node can schedule the pod", "", "Cluster capacity / scheduling rules",
                               ("insufficient", "node", "taint", "resource requests", "schedul")),
    "CrashLoopBackOff": Mechanism("application", "Container keeps crashing on start", "", "Application process",
                                  ("crashloopbackoff", "exit code", "restart", "logs --previous", "probe")),
}
PLATFORM_MECHANISMS["ErrImagePull"] = PLATFORM_MECHANISMS["InvalidImageName"] = PLATFORM_MECHANISMS["ImagePullBackOff"]
PLATFORM_OTHER = Mechanism("application", "Workload is unhealthy in Kubernetes", "", "Kubernetes workload",
                           ("kubernetes", "pod", "restart", "probe"))
PHYSICAL = Mechanism("physical", "Rack environment out of range", "", "Data-centre cooling (CRAC unit / airflow)",
                     ("inlet", "temperature", "cooling", "crac", "airflow", "thermal", "fan", "ashrae", "throttl"))
# US EPA ENERGY STAR guidance citing the ASHRAE recommended server-inlet range (one low-cost scrape).
PHYSICAL_REFERENCE = ("https://www.energystar.gov/products/data_center_equipment/"
                      "5-simple-ways-avoid-energy-waste-your-data-center/raise-temperature")
RUNTIME_DOCS = {"sqlalchemy": "docs.sqlalchemy.org", "postgres": "postgresql.org", "nginx": "nginx.org", "redis": "redis.io",
                "python": "docs.python.org", "fastapi": "fastapi.tiangolo.com", "kubernetes": "kubernetes.io"}
_EXCEPTION = re.compile(r"\b(?:[A-Za-z_]\w*\.)*[A-Z]\w*(?:Error|Exception)\b")


@dataclass
class _Case:
    """Everything known about one service during the incident."""
    service: str
    base: float = 0.0
    metric_score: float = 0.0
    driver: str | None = None
    ranked_on: str | None = None
    explained_by: list[str] = field(default_factory=list)
    changes: dict[str, MetricChange] = field(default_factory=dict)
    logs: list[dict] = field(default_factory=list)  # new or surging, and not about another service
    problems: list[dict] = field(default_factory=list)
    release: dict | None = None
    late_release: dict | None = None
    physical: list[str] = field(default_factory=list)
    support: list[int] = field(default_factory=list)


def _label(c: float) -> str:
    return "high" if c >= 0.75 else "medium" if c >= 0.5 else "low"


def _build_cases(evidence: list[dict]) -> tuple[dict[str, _Case], dict[str, dict]]:
    by_kind: dict[str, list[dict]] = {}
    for e in evidence:
        by_kind.setdefault(e["kind"], []).append(e)
    cases: dict[str, _Case] = {}

    def case(name: str) -> _Case:
        return cases.setdefault(name, _Case(name))

    configs = {e["service"]: e["data"] for e in by_kind.get("config", [])}
    dependencies = {svc: list(d.get("dependencies", [])) for svc, d in configs.items()}
    for e in by_kind.get("log", []):  # "upstream orders-service responded 503" reveals a dependency
        dependencies.setdefault(e["service"], []).extend(e["data"].get("mentions", []))
    for e in by_kind.get("physical_telemetry", []):  # a rack explains the services it hosts, not the reverse
        dependencies[e["service"]] = []
        for hosted in e["data"].get("hosted_services", []):
            dependencies.setdefault(hosted, []).append(e["service"])
        if e["data"].get("out_of_range"):
            c = case(e["service"])
            c.physical += e["data"]["out_of_range"]
            c.support.append(e["id"])

    for e in by_kind.get("metric", []):
        changes = {f: MetricChange(**d) for f, d in e["data"].get("changes", {}).items()}
        if changes:
            c = case(e["service"])
            c.changes = changes
            c.support.append(e["id"])
    for cand in rank_root_causes({s: c.changes for s, c in cases.items()}, dependencies):
        c = cases[cand.service]
        c.metric_score, c.driver, c.ranked_on, c.explained_by = cand.score, cand.driver, cand.feature, cand.explained_by

    for e in by_kind.get("log", []):
        if e["data"].get("novelty") != "ongoing" and not e["data"].get("mentions"):
            c = case(e["service"])
            c.logs.append(e)
            c.support.append(e["id"])
    for e in by_kind.get("kubernetes", []):
        if e["data"]["problems"]:
            c = case(e["service"])
            c.problems = e["data"]["problems"]
            c.support.append(e["id"])
    for e in by_kind.get("deployment", []):
        c = cases.get(e["service"])
        if c is None or e["data"].get("status") not in ("active", "failed"):
            continue
        released = datetime.fromisoformat(e["data"]["deployed_at"])
        starts = [x.onset for x in c.changes.values()] + \
                 [datetime.fromisoformat(p["since"]).timestamp() for p in c.problems if p.get("since")] + \
                 [_epoch(lg["data"]["first_seen"]) for lg in c.logs]
        gap = min(starts) - released.timestamp()
        info = {"service": e["service"], "gap_s": round(gap), "evidence_id": e["id"],
                **{k: e["data"].get(k) for k in ("version", "previous_version", "deployed_at")}}
        if -RELEASE_SLACK.total_seconds() <= gap <= RELEASE_WINDOW.total_seconds():
            if c.release is None or gap < c.release["gap_s"]:
                c.release = info
        elif gap < 0:
            c.late_release = info
    for c in cases.values():
        if c.release:
            c.support.append(c.release["evidence_id"])
        c.base = (c.metric_score + LOG_WEIGHT * bool(c.logs) + RELEASE_WEIGHT * bool(c.release)
                  + PLATFORM_WEIGHT * bool(c.problems or c.physical))
    return cases, configs


def _epoch(iso: str) -> float:
    ts = datetime.fromisoformat(iso)
    return (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)).timestamp()


def _confidence(c: _Case, others: list[_Case]) -> float:
    """How much independent evidence points at this service, reduced when another service looks similar.
    A heuristic score, not a probability."""
    doubt = 1.0
    doubt *= 1 - 0.55 * min(1.0, c.metric_score / 3)
    doubt *= 1 - 0.30 * bool(c.logs)
    doubt *= 1 - 0.35 * bool(c.release)
    doubt *= 1 - 0.60 * bool(c.problems or c.physical)
    rival = max((o.base for o in others), default=0.0)
    separation = 1 - 0.3 * rival / c.base if c.base >= rival else 0.7 * c.base / rival
    return round(min(0.95, (1 - doubt) * separation), 2)


def _hypothesis(c: _Case, others: list[_Case], config: dict) -> Hypothesis:
    inherited = bool(c.explained_by) and c.driver == c.ranked_on and not (c.problems or c.physical or c.release)
    reason = c.problems[0]["reason"] if c.problems else None
    driver = c.changes.get(c.driver) if c.driver else None
    if c.physical:
        key, mech, title = "physical", PHYSICAL, f"Rack {' and '.join(sorted(set(c.physical)))} out of range (cooling degradation)"
    elif reason:
        key, mech = reason.lower(), PLATFORM_MECHANISMS.get(reason, PLATFORM_OTHER)
        title = mech.up
    else:
        key = c.driver or "logs"
        mech = MECHANISMS[key]
        title = mech.down if driver and driver.direction == "down" else mech.up
    category = mech.category
    if inherited:
        key, category = "inherited", "dependency"
        title = f"Symptoms inherited from {c.explained_by[0]}"

    facts = []
    if driver:
        facts.append(f"{driver.feature} went from {driver.baseline:g} to {driver.current:g} "
                     f"({driver.score:g} times its normal spread).")
    if c.problems:
        facts.append("Kubernetes reports " + "; ".join(f"{p['reason']} on {p['object']}" for p in c.problems[:3]) + ".")
    if c.physical:
        facts.append(f"Physical telemetry is outside its expected range: {', '.join(sorted(set(c.physical)))}.")
    if c.logs:
        facts.append(f"{len(c.logs)} error message type(s) are new or surging since the incident began.")
    if c.release:
        when = f"{c.release['gap_s']} s after" if c.release["gap_s"] > 0 else "as"
        facts.append(f"It started {when} release {c.release['previous_version']} → {c.release['version']} went out.")
        title += f" after release {c.release['previous_version']} → {c.release['version']}"
    if inherited:
        facts.append(f"{', '.join(c.explained_by[:3])} changed at the same time and this service depends on it, "
                     "so its symptoms are explained by that dependency.")
    elif not c.physical:
        facts.append("No dependency explains this change." if not c.explained_by else
                     f"Part of its symptoms is explained by {c.explained_by[0]}.")

    missing = []
    if not c.logs and not c.physical:
        missing.append("no new error messages from this service")
    if c.late_release:
        missing.append(f"release {c.late_release['version']} went out after the change began, so it is not the trigger")
    elif not c.release and not c.physical:
        missing.append("no release shortly before the incident")
    if not c.changes and not c.physical:
        missing.append("no significant metric change")

    # Only exception class names leave the system in a web search, never log text.
    exceptions = list(dict.fromkeys(m.split(".")[-1] for lg in c.logs for m in _EXCEPTION.findall(lg["content"])))[:2]
    runtime = str((config.get("config") or {}).get("runtime", ""))
    if c.physical:
        query = "data center server rack high inlet temperature CRAC cooling failure troubleshooting ASHRAE recommended range"
    else:
        platform = f"Kubernetes {reason}" if reason else ""
        query = " ".join(x for x in (runtime, platform, *exceptions, title.split(" after release")[0] if not inherited else
                                     "cascading failure upstream timeout circuit breaker", "troubleshooting") if x)
    domains = [d for k, d in RUNTIME_DOCS.items() if k in f"{runtime} {'kubernetes' if reason else ''}".lower()]
    confidence = _confidence(c, others)
    return Hypothesis(
        id=f"{key}-{c.service}"[:64], title=f"{title} on {c.service}" if not c.physical else title, category=category,
        description=" ".join(facts), component=mech.component, confidence=confidence, confidence_label=_label(confidence),
        supporting_evidence_ids=sorted(set(c.support)), missing_signals=missing, research_query=query, doc_domains=domains,
        keywords=[*mech.keywords, *(x.lower() for x in exceptions)],
        reference_url=PHYSICAL_REFERENCE if c.physical else None, target_service=c.service,
        deployment={k: c.release[k] for k in ("service", "version", "previous_version", "deployed_at")} if c.release else None)


def generate_hypotheses(evidence: list[dict]) -> list[Hypothesis]:
    cases, configs = _build_cases(evidence)
    ranked = sorted((c for c in cases.values() if c.base > 0), key=lambda c: -c.base)
    return [_hypothesis(c, [o for o in ranked if o is not c], configs.get(c.service, {})) for c in ranked[:MAX_HYPOTHESES]]


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    set_stage(incident_id, "root_cause_analysis", 45, "Locating the change that dependencies do not explain", AGENT)
    out = []
    for h in generate_hypotheses(state.get("evidence", [])):
        rec = record_evidence(
            incident_id, "hypothesis", "hypothesis", f"rca:{h.id}", h.title,
            f"{h.description} Confidence {h.confidence:.2f} ({h.confidence_label}). "
            f"Supported by evidence {', '.join(f'E{i}' for i in h.supporting_evidence_ids)}.",
            data=h.model_dump(), service=h.target_service)
        h.evidence_record_id = rec.id
        out.append(h.model_dump())
    note = f"RCA agent ranked {len(out)} candidate cause(s) from measured changes." if out else \
        "RCA agent found no significant change in any service in scope; no root cause is asserted."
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
