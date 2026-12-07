"""Olostep endpoints. The API key stays server-side; responses never include it."""
from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.research_agent import _save, credibility
from app.api.deps import get_db, require_api_key
from app.core.config import get_settings
from app.database.models import OlostepResearch
from app.integrations.olostep import answers, crawls, maps, retrieve, scrape, search
from app.integrations.olostep.client import OlostepClient, OlostepError
from app.schemas import (
    OlostepAnswerRequest,
    OlostepCrawlRequest,
    OlostepMapRequest,
    OlostepScrapeRequest,
    OlostepSearchRequest,
    row,
)

router = APIRouter(prefix="/api/olostep", tags=["olostep"])


def _record(operation: str, query: str, fn):
    """Run one Olostep call and persist it in research history (success or error)."""
    try:
        res = fn()
    except OlostepError as exc:
        _save(None, operation, query, "error", error=str(exc)[:500])
        raise
    return res


@router.get("/status")
def status(db: Session = Depends(get_db)):
    """Configuration + recorded call history. Does not spend credits."""
    s = get_settings()
    counts = dict(db.execute(select(OlostepResearch.status, func.count()).group_by(OlostepResearch.status)).all())
    last_ok = db.scalar(select(OlostepResearch).where(OlostepResearch.status == "success")
                        .order_by(OlostepResearch.created_at.desc()).limit(1))
    last_err = db.scalar(select(OlostepResearch).where(OlostepResearch.status == "error")
                         .order_by(OlostepResearch.created_at.desc()).limit(1))
    credits = db.scalar(select(func.sum(OlostepResearch.credits_consumed))) or 0
    balance = None
    if s.olostep_configured:
        try:
            balance = OlostepClient().credits_info()
        except OlostepError as exc:
            balance = {"credits": None, "error": str(exc)[:200]}
    return {"configured": s.olostep_configured, "base_url": s.olostep_base_url, "balance": balance,
            "research_enabled": s.olostep_research_enabled, "calls_by_status": counts,
            "credits_consumed_recorded": credits,
            "last_success": {"operation": last_ok.operation, "at": last_ok.created_at} if last_ok else None,
            "last_error": {"operation": last_err.operation, "at": last_err.created_at, "error": last_err.error} if last_err else None}


@router.get("/research")
def history(incident_id: int | None = None, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    stmt = select(OlostepResearch).order_by(OlostepResearch.created_at.desc()).limit(limit)
    if incident_id:
        stmt = stmt.where(OlostepResearch.incident_id == incident_id)
    return [row(r) for r in db.scalars(stmt)]


@router.post("/search", dependencies=[Depends(require_api_key)])
def do_search(req: OlostepSearchRequest):
    res = _record("search", req.query, lambda: search.create_search(OlostepClient(), req.query, req.limit,
                                                                     req.include_domains, req.exclude_domains))
    links = [{**asdict(l), "credibility": credibility(l.url)[0]} for l in res.links]
    _save(None, "search", req.query, "success" if links else "not_found", olostep_id=res.id,
          urls=[l["url"] for l in links], latency_ms=res.latency_ms, credits_consumed=res.credits_consumed)
    return {"id": res.id, "query": req.query, "links": links, "size_exceeded": res.size_exceeded,
            "credits_consumed": res.credits_consumed, "latency_ms": res.latency_ms}


@router.post("/scrape", dependencies=[Depends(require_api_key)])
def do_scrape(req: OlostepScrapeRequest):
    res = _record("scrape", req.url, lambda: scrape.create_scrape(OlostepClient(), req.url, list(req.formats)))
    _save(None, "scrape", req.url, "success", olostep_id=res.id, urls=[req.url], content_excerpt=res.markdown[:2000],
          latency_ms=res.latency_ms, credits_consumed=res.credits_consumed,
          data={"title": res.title, "status_code": res.status_code, "size_exceeded": res.size_exceeded})
    out = asdict(res)
    out["markdown"] = res.markdown[:20000]
    out["markdown_truncated"] = len(res.markdown) > 20000
    out["credibility"] = credibility(req.url)[0]
    return out


@router.post("/answer", dependencies=[Depends(require_api_key)])
def do_answer(req: OlostepAnswerRequest):
    res = _record("answer", req.task, lambda: answers.create_answer(OlostepClient(), req.task, req.json_format))
    _save(None, "answer", req.task, "not_found" if res.fully_not_found else "success", olostep_id=res.id,
          urls=res.sources, latency_ms=res.latency_ms, credits_consumed=res.credits_consumed,
          data={"answer": res.answer, "not_found_fields": res.not_found_fields})
    return asdict(res)


@router.post("/map", dependencies=[Depends(require_api_key)])
def do_map(req: OlostepMapRequest):
    res = _record("map", req.url, lambda: maps.create_map(OlostepClient(), req.url, req.search_query, req.top_n))
    _save(None, "map", req.url, "success", olostep_id=res.get("id"), urls=(res.get("urls") or [])[:200])
    return res


@router.post("/crawl", dependencies=[Depends(require_api_key)])
def do_crawl(req: OlostepCrawlRequest):
    """Starts an async crawl and returns its id; poll GET /api/olostep/crawl/{id}."""
    res = _record("crawl", req.start_url, lambda: crawls.create_crawl(OlostepClient(), req.start_url, req.max_pages))
    _save(None, "crawl", req.start_url, "success", olostep_id=res.get("id"), data={"status": res.get("status")})
    return res


@router.get("/crawl/{crawl_id}")
def crawl_status(crawl_id: str, include_pages: bool = False):
    c = OlostepClient()
    res = crawls.get_crawl(c, crawl_id)
    if include_pages and res.get("status") == "completed":
        res["pages"] = crawls.list_crawl_pages(c, crawl_id)
    return res


@router.get("/retrieve/{retrieve_id}")
def do_retrieve(retrieve_id: str, formats: str = "markdown"):
    return retrieve.retrieve(OlostepClient(), retrieve_id, formats.split(","))
