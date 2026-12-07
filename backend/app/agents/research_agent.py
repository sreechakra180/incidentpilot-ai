"""AGENT 4 — Olostep research agent.

Credit-aware. The balance is read (free endpoint) before any billable call:
* a hypothesis with a curated official `reference_url` → ONE scrape of that page (~1 credit), or the
  stored excerpt of an earlier successful scrape of the same page (no credits spent);
* otherwise, only when the balance covers it: Search (official domains first) → Scrape the most
  credible pages → Answers. Below that budget the step is recorded as skipped with the reason.
Results are stored as `external_documentation`, never as confirmed evidence.
"""
from __future__ import annotations

import hashlib
import re
import time
from urllib.parse import urlparse

from sqlalchemy import select

from app.agents.common import record_evidence, set_stage
from app.agents.state import ExternalDoc, InvestigationState
from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import OlostepResearch
from app.database.session import session_scope
from app.integrations.olostep import OlostepClient, OlostepError
from app.integrations.olostep.answers import create_answer
from app.integrations.olostep.scrape import create_scrape
from app.integrations.olostep.search import create_search
from app.services.cache import cache

AGENT = "olostep_research_agent"
log = get_logger(__name__)

OFFICIAL_DOMAINS = {
    "postgresql.org", "docs.sqlalchemy.org", "sqlalchemy.org", "kubernetes.io", "docs.docker.com", "docs.python.org",
    "nginx.org", "redis.io", "learn.microsoft.com", "docs.aws.amazon.com", "cloud.google.com", "nvd.nist.gov",
    "cve.org", "github.com/advisories", "ashrae.org", "dell.com", "hpe.com", "schneider-electric.com", "vertiv.com",
    "lenovo.com", "supermicro.com", "energystar.gov",
}
SEARCH_MIN_CREDITS = 40  # search (~15) + 2 scrapes + answer; below this only curated pages are scraped
SCRAPE_MIN_CREDITS = 1
COMMUNITY_DOMAINS = {"stackoverflow.com", "github.com", "serverfault.com", "dba.stackexchange.com", "medium.com"}


def credibility(url: str) -> tuple[str, float]:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    path = host + urlparse(url).path
    if any(host == d or host.endswith("." + d) or path.startswith(d) for d in OFFICIAL_DOMAINS):
        return "official", 0.95
    if any(host == d or host.endswith("." + d) for d in COMMUNITY_DOMAINS):
        return "community", 0.6
    return "unverified", 0.35


def extract_excerpt(markdown: str, keywords: list[str], max_chars: int = 1500) -> str:
    """Return the paragraphs that mention the most hypothesis keywords (verbatim from the source)."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", markdown) if len(p.strip()) > 60]
    scored = sorted(((sum(k.lower() in p.lower() for k in keywords), i, p) for i, p in enumerate(paras)), key=lambda x: (-x[0], x[1]))
    picked, total = [], 0
    for score, i, p in scored:
        if score == 0 or total > max_chars:
            break
        picked.append((i, p[:700]))
        total += min(len(p), 700)
    return "\n\n".join(p for _, p in sorted(picked))


def _save(incident_id: int | None, operation: str, query: str, status: str, **kw) -> int:
    with session_scope() as db:
        rec = OlostepResearch(incident_id=incident_id, operation=operation, query=query, status=status, **kw)
        db.add(rec)
        db.flush()
        return rec.id


def _cached(key: str, fn):
    hit = cache.get(key)
    if hit is not None:
        return hit, True
    value = fn()
    cache.set(key, value, ttl=6 * 3600)
    return value, False


def research_hypothesis(client: OlostepClient, incident_id: int | None, h: dict, deep: bool) -> tuple[list[dict], list[dict], list[str]]:
    docs: list[dict] = []
    answers: list[dict] = []
    errors: list[str] = []
    query = h["research_query"]
    key = "olostep:search:" + hashlib.sha1(f"{query}|{h.get('doc_domains')}".encode()).hexdigest()

    def do_search():
        t = time.perf_counter()
        res = create_search(client, query, limit=8, include_domains=h.get("doc_domains") or None)
        links = [vars(l) for l in res.links]
        if not links:  # official-domain filter too narrow: widen once
            res = create_search(client, query, limit=8)
            links = [vars(l) for l in res.links]
        return {"id": res.id, "links": links, "latency_ms": round((time.perf_counter() - t) * 1000),
                "credits": res.credits_consumed}

    try:
        sres, from_cache = _cached(key, do_search)
        links = [{**l, "credibility": credibility(l["url"])[0], "credibility_score": credibility(l["url"])[1]}
                 for l in sres["links"]]
        links.sort(key=lambda l: -l["credibility_score"])
        rid = _save(incident_id, "search", query, "success" if links else "not_found", olostep_id=sres["id"],
                    urls=[{k: l[k] for k in ("url", "title", "description", "credibility", "credibility_score")} for l in links],
                    summary=f"{len(links)} links ({sum(l['credibility'] == 'official' for l in links)} official)"
                            + (" [cached]" if from_cache else ""),
                    latency_ms=sres["latency_ms"], credits_consumed=None if from_cache else sres.get("credits"),
                    data={"hypothesis_id": h["id"], "cached": from_cache})
        for l in links[:5]:
            docs.append(ExternalDoc(research_id=rid, hypothesis_id=h["id"], operation="search", url=l["url"],
                                    title=l["title"] or l["url"], credibility=l["credibility"],
                                    credibility_score=l["credibility_score"], excerpt=l["description"][:400]).model_dump())
    except OlostepError as exc:
        errors.append(f"search failed for {h['id']}: {exc}")
        _save(incident_id, "search", query, "error", error=str(exc), data={"hypothesis_id": h["id"]})
        return docs, answers, errors

    if not deep:
        return docs, answers, errors

    # Scrape the two most credible pages and keep verbatim, keyword-relevant excerpts.
    for l in links[:2]:
        skey = "olostep:scrape:" + hashlib.sha1(l["url"].encode()).hexdigest()
        try:
            def do_scrape(url=l["url"]):
                t = time.perf_counter()
                r = create_scrape(client, url, formats=["markdown"])
                return {"id": r.id, "markdown": r.markdown[:200_000], "title": r.title, "status_code": r.status_code,
                        "size_exceeded": r.size_exceeded, "hosted": r.hosted_urls,
                        "latency_ms": round((time.perf_counter() - t) * 1000), "credits": r.credits_consumed}
            sc, from_cache = _cached(skey, do_scrape)
            excerpt = extract_excerpt(sc["markdown"], h.get("keywords", []))
            rid = _save(incident_id, "scrape", l["url"], "success" if excerpt else "not_found", olostep_id=sc["id"],
                        urls=[{"url": l["url"], "title": sc.get("title") or l["title"], "credibility": l["credibility"],
                               "credibility_score": l["credibility_score"]}],
                        summary=f"{len(sc['markdown'])} chars extracted; {len(excerpt)} chars relevant"
                                + (" [cached]" if from_cache else ""),
                        content_excerpt=excerpt, latency_ms=sc["latency_ms"],
                        credits_consumed=None if from_cache else sc.get("credits"),
                        data={"hypothesis_id": h["id"], "size_exceeded": sc["size_exceeded"], "hosted_urls": sc["hosted"]})
            if excerpt:
                docs.append(ExternalDoc(research_id=rid, hypothesis_id=h["id"], operation="scrape", url=l["url"],
                                        title=sc.get("title") or l["title"], credibility=l["credibility"],
                                        credibility_score=l["credibility_score"], excerpt=excerpt).model_dump())
        except OlostepError as exc:
            errors.append(f"scrape failed for {l['url']}: {exc}")
            _save(incident_id, "scrape", l["url"], "error", error=str(exc), data={"hypothesis_id": h["id"]})

    task = (f"For {h['component']}: what typically causes the failure described as '{h['title']}' "
            f"({h['description']}) and what are the officially recommended mitigations? Prefer official documentation.")
    akey = "olostep:answer:" + hashlib.sha1(task.encode()).hexdigest()
    try:
        def do_answer():
            t = time.perf_counter()
            a = create_answer(client, task, json_format={"likely_causes": [""], "recommended_mitigations": [""],
                                                         "official_documentation_urls": [""]})
            return {"id": a.id, "answer": a.answer, "sources": a.sources, "not_found_fields": a.not_found_fields,
                    "fully_not_found": a.fully_not_found, "latency_ms": round((time.perf_counter() - t) * 1000),
                    "credits": a.credits_consumed}
        ans, from_cache = _cached(akey, do_answer)
        rid = _save(incident_id, "answer", task, "not_found" if ans["fully_not_found"] else "success",
                    olostep_id=ans["id"], urls=[{"url": u, **dict(zip(("credibility", "credibility_score"), credibility(u)))}
                                                for u in ans["sources"]],
                    summary="NOT_FOUND — no verifiable answer" if ans["fully_not_found"] else
                            f"Answer with {len(ans['sources'])} sources; NOT_FOUND fields: {len(ans['not_found_fields'])}",
                    data={"hypothesis_id": h["id"], "answer": ans["answer"], "not_found_fields": ans["not_found_fields"],
                          "cached": from_cache},
                    latency_ms=ans["latency_ms"], credits_consumed=None if from_cache else ans.get("credits"))
        answers.append({**ans, "hypothesis_id": h["id"], "research_id": rid})
    except OlostepError as exc:
        errors.append(f"answer failed for {h['id']}: {exc}")
        _save(incident_id, "answer", task, "error", error=str(exc), data={"hypothesis_id": h["id"]})
    return docs, answers, errors


def scrape_reference(client: OlostepClient, incident_id: int | None, h: dict, balance: dict) -> tuple[list[dict], list[str]]:
    """Scrape the hypothesis's curated official page, or reuse a stored successful scrape of it."""
    url = h["reference_url"]
    kind, score = credibility(url)
    with session_scope() as db:
        prior = db.scalar(select(OlostepResearch).where(
            OlostepResearch.operation == "scrape", OlostepResearch.status == "success", OlostepResearch.query == url,
            OlostepResearch.content_excerpt.is_not(None), OlostepResearch.olostep_id.is_not(None))
            .order_by(OlostepResearch.created_at.desc()).limit(1))
        prior = prior and {"id": prior.id, "olostep_id": prior.olostep_id, "urls": prior.urls,
                           "excerpt": prior.content_excerpt, "title": (prior.urls or [{}])[0].get("title")}
    if prior:
        rid = _save(incident_id, "scrape", url, "success", olostep_id=prior["olostep_id"], urls=prior["urls"],
                    summary=f"Reused stored Olostep scrape #{prior['id']} (no credits spent)",
                    content_excerpt=prior["excerpt"], credits_consumed=0,
                    data={"hypothesis_id": h["id"], "reused_research_id": prior["id"], "cached": True})
        title, excerpt = prior["title"] or url, prior["excerpt"]
    else:
        credits = balance.get("credits")
        if not balance.get("allow_usage") or credits is None or credits < SCRAPE_MIN_CREDITS:
            reason = f"insufficient Olostep credits (balance: {credits})" if credits is not None else \
                f"Olostep balance unavailable ({balance.get('error')})"
            _save(incident_id, "scrape", url, "skipped", error=reason, data={"hypothesis_id": h["id"]})
            return [], [f"scrape skipped for {url}: {reason}"]
        try:
            t = time.perf_counter()
            r = create_scrape(client, url, formats=["markdown"])
        except OlostepError as exc:
            _save(incident_id, "scrape", url, "error", error=str(exc)[:500], data={"hypothesis_id": h["id"]})
            return [], [f"scrape failed for {url}: {exc}"]
        excerpt = extract_excerpt(r.markdown, h.get("keywords", []))
        title = r.title or url
        rid = _save(incident_id, "scrape", url, "success" if excerpt else "not_found", olostep_id=r.id,
                    urls=[{"url": url, "title": title, "credibility": kind, "credibility_score": score}],
                    summary=f"{len(r.markdown)} chars extracted; {len(excerpt)} chars relevant",
                    content_excerpt=excerpt or None, latency_ms=round((time.perf_counter() - t) * 1000),
                    credits_consumed=r.credits_consumed,
                    data={"hypothesis_id": h["id"], "size_exceeded": r.size_exceeded, "balance_before": credits})
    if not excerpt:
        return [], []
    return [ExternalDoc(research_id=rid, hypothesis_id=h["id"], operation="scrape", url=url, title=title,
                        credibility=kind, credibility_score=score, excerpt=excerpt).model_dump()], []


def run(state: InvestigationState) -> InvestigationState:
    incident_id = state["incident_id"]
    s = get_settings()
    hyps = [h for h in state.get("hypotheses", []) if h["confidence"] >= 0.3][:2]
    client = OlostepClient()
    if not hyps:
        set_stage(incident_id, "olostep_research", 60, "No hypothesis to research", AGENT)
        return {"external_docs": [], "answers": [], "notes": ["Research skipped: no hypothesis to research."]}
    if not (client.configured and s.olostep_research_enabled):
        reason = ("OLOSTEP_RESEARCH_ENABLED=false" if client.configured else "OLOSTEP_API_KEY not configured")
        set_stage(incident_id, "olostep_research", 60, f"Research skipped ({reason})", AGENT)
        for h in hyps:
            _save(incident_id, "search", h["research_query"], "skipped", error=reason, data={"hypothesis_id": h["id"]})
        return {"external_docs": [], "answers": [], "notes": [f"Olostep research skipped: {reason}."]}

    try:
        balance = client.credits_info()
    except OlostepError as exc:  # unknown balance → no billable call; stored scrapes may still be reused
        balance = {"credits": None, "allow_usage": False, "error": str(exc)[:200]}
    set_stage(incident_id, "olostep_research", 55,
              f"Researching {len(hyps)} hypothesis(es) with Olostep (balance: {balance.get('credits')} credits)", AGENT)
    all_docs, all_answers, errors = [], [], []
    for i, h in enumerate(hyps):
        if h.get("reference_url"):
            docs, errs = scrape_reference(client, incident_id, h, balance)
            answers = []
        elif balance.get("allow_usage") and (balance.get("credits") or 0) >= SEARCH_MIN_CREDITS:
            docs, answers, errs = research_hypothesis(client, incident_id, h, deep=(i == 0))
        else:
            reason = f"Olostep balance {balance.get('credits')} credits < {SEARCH_MIN_CREDITS} needed for search+scrape+answer"
            _save(incident_id, "search", h["research_query"], "skipped", error=reason, data={"hypothesis_id": h["id"]})
            docs, answers, errs = [], [], [f"research skipped for {h['id']}: {reason}"]
        all_answers += answers
        errors += errs
        for d in docs:
            ev = record_evidence(incident_id, "external_documentation", "document", f"olostep:{d['operation']}",
                                 d["title"], d["excerpt"] or "(no excerpt)",
                                 data={"url": d["url"], "credibility": d["credibility"], "hypothesis_id": h["id"],
                                       "research_id": d["research_id"]})
            d["id"] = ev.id
            all_docs.append(d)
    return {"external_docs": all_docs, "answers": all_answers, "errors": errors,
            "notes": [f"Olostep research (balance {balance.get('credits')} credits): {len(all_docs)} documents, "
                      f"{len(all_answers)} answers, {len(errors)} errors/skips."]}
