"""AGENT 5 — Security agent: runs only when appropriate (recent deployment, error spike or
security-looking log lines). Internal signals are confirmed log matches; external advisory
search results are recorded as *leads*, never as confirmed vulnerabilities."""
from __future__ import annotations

import re

from app.agents.common import record_evidence, set_stage
from app.agents.research_agent import credibility
from app.agents.state import InvestigationState, SecurityFinding
from app.core.config import get_settings
from app.database.models import OlostepResearch
from app.database.session import session_scope
from app.integrations.olostep import OlostepClient, OlostepError
from app.integrations.olostep.search import create_search

AGENT = "security_agent"
SECURITY_PATTERNS = [r"\b401\b", r"\b403\b", r"unauthori[sz]ed", r"forbidden", r"certificate", r"\bSSL\b",
                     r"injection", r"CVE-\d{4}-\d+", r"brute.?force"]
ADVISORY_DOMAINS = ["nvd.nist.gov", "github.com", "cve.org"]


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    evidence = state.get("evidence", [])
    deploys = [e for e in evidence if e["kind"] == "deployment"]
    sec_logs = [e for e in evidence if e["kind"] == "log" and any(re.search(p, e["content"], re.I) for p in SECURITY_PATTERNS)]
    error_spike = any(h["category"] in ("deployment",) for h in state.get("hypotheses", []))
    if not (deploys or sec_logs or error_spike):
        set_stage(incident_id, "security_review", 65, "Security review not applicable", AGENT)
        f = SecurityFinding(type="not_applicable", title="Security review not required",
                            detail="No deployment change, security-related log signal or regression hypothesis in scope.")
        return {"security_findings": [f.model_dump()], "notes": ["Security agent: not applicable for this incident."]}

    set_stage(incident_id, "security_review", 65, "Reviewing security signals and advisories", AGENT)
    findings: list[SecurityFinding] = []
    for e in sec_logs:
        findings.append(SecurityFinding(type="internal_log_signal", title=f"Security-relevant log on {e['service']}",
                                        detail=e["content"][:300], source=f"evidence:E{e['id']}", severity="medium"))
    client = OlostepClient()
    errors = []
    if deploys and client.configured and get_settings().olostep_research_enabled:
        cfg = {e["service"]: e["data"].get("config", {}) for e in evidence if e["kind"] == "config"}
        runtime = cfg.get(deploys[0]["service"], {}).get("runtime", deploys[0]["service"])
        query = f"{runtime} security advisory CVE"
        try:
            res = create_search(client, query, limit=5, include_domains=ADVISORY_DOMAINS)
            urls = [{"url": l.url, "title": l.title, "credibility": credibility(l.url)[0]} for l in res.links]
            with session_scope() as db:
                db.add(OlostepResearch(incident_id=incident_id, operation="search", query=query, olostep_id=res.id,
                                       status="success" if urls else "not_found", urls=urls,
                                       summary=f"{len(urls)} advisory leads", data={"purpose": "security"},
                                       credits_consumed=res.credits_consumed, latency_ms=res.latency_ms))
            for u in urls[:3]:
                findings.append(SecurityFinding(
                    type="external_advisory_lead", title=u["title"] or u["url"], source=u["url"], severity="info",
                    detail=f"Advisory search result for '{runtime}'. Lead only: it has not been verified that the "
                           f"deployed version is affected or that it relates to this incident."))
        except OlostepError as exc:
            errors.append(f"security advisory search failed: {exc}")
    if not findings:
        findings.append(SecurityFinding(type="not_applicable", title="No security signal found",
                                        detail="Deployment present but no security-related logs or advisory leads."))
    for f in findings:
        if f.type != "not_applicable":
            record_evidence(incident_id, "external_documentation" if f.type == "external_advisory_lead" else "confirmed_evidence",
                            "security", f"security:{f.type}", f.title, f.detail, data={"url": f.source, "severity": f.severity})
    return {"security_findings": [f.model_dump() for f in findings], "errors": errors,
            "notes": [f"Security agent recorded {len(findings)} finding(s)."]}
