"""Crawls API (async): create -> poll -> list pages -> retrieve.

POST /v1/crawls, GET /v1/crawls/{crawl_id}, GET /v1/crawls/{crawl_id}/pages
"""
from __future__ import annotations

import time

from app.integrations.olostep.client import OlostepClient, OlostepError
from app.integrations.olostep.retrieve import retrieve


def create_crawl(client: OlostepClient, start_url: str, max_pages: int = 10, max_depth: int | None = None,
                 include_urls: list[str] | None = None, exclude_urls: list[str] | None = None,
                 search_query: str | None = None, top_n: int | None = None) -> dict:
    body: dict = {"start_url": start_url, "max_pages": max_pages}
    if max_depth is not None:
        body["max_depth"] = max_depth
    if include_urls:
        body["include_urls"] = include_urls
    if exclude_urls:
        body["exclude_urls"] = exclude_urls
    if search_query:
        body["search_query"] = search_query
    if top_n:
        body["top_n"] = top_n
    return client.request("POST", "/crawls", json_body=body, operation="crawl")


def get_crawl(client: OlostepClient, crawl_id: str) -> dict:
    return client.request("GET", f"/crawls/{crawl_id}", operation="crawl_get")


def wait_for_crawl(client: OlostepClient, crawl_id: str, timeout_s: float = 300, interval_s: float = 5) -> dict:
    deadline = time.monotonic() + timeout_s
    while True:
        info = get_crawl(client, crawl_id)
        status = info.get("status")
        if status in ("completed", "failed"):
            return info
        if time.monotonic() > deadline:
            raise OlostepError(f"crawl {crawl_id} still {status} after {timeout_s}s")
        time.sleep(interval_s)


def list_crawl_pages(client: OlostepClient, crawl_id: str, limit: int = 50, max_pages: int = 500) -> list[dict]:
    """Follows the integer `cursor` until it is absent."""
    pages: list[dict] = []
    cursor: int | None = None
    while len(pages) < max_pages:
        params: dict = {"limit": limit}
        if cursor is not None:
            params["cursor"] = cursor
        data = client.request("GET", f"/crawls/{crawl_id}/pages", params=params, operation="crawl_pages")
        pages.extend(data.get("pages") or [])
        cursor = data.get("cursor")
        if cursor is None or not data.get("pages"):
            break
    return pages


def crawl_and_retrieve(client: OlostepClient, start_url: str, max_pages: int = 5, **kw) -> dict:
    created = create_crawl(client, start_url, max_pages=max_pages, **kw)
    info = wait_for_crawl(client, created["id"])
    pages = list_crawl_pages(client, created["id"]) if info.get("status") == "completed" else []
    docs = []
    for p in pages[:max_pages]:
        if p.get("retrieve_id"):
            content = retrieve(client, p["retrieve_id"])
            docs.append({"url": p.get("url"), "retrieve_id": p["retrieve_id"], "markdown": content["markdown"]})
    return {"crawl_id": created["id"], "status": info.get("status"), "pages_count": info.get("pages_count"), "documents": docs}
