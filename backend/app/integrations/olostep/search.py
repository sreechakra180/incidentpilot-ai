"""Searches API: POST /v1/searches, GET /v1/searches/{search_id}."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.integrations.olostep.client import OlostepClient, parse_json_content


@dataclass
class SearchLink:
    url: str
    title: str
    description: str
    markdown_content: str | None = None


@dataclass
class SearchResult:
    id: str
    query: str
    links: list[SearchLink] = field(default_factory=list)
    size_exceeded: bool = False
    json_hosted_url: str | None = None
    credits_consumed: float | None = None
    latency_ms: float | None = None


def _parse(client: OlostepClient, data: dict) -> SearchResult:
    r = data.get("result") or {}
    links = r.get("links")
    if links is None:
        # Content may live only in json_content / json_hosted_url (e.g. size_exceeded)
        parsed = parse_json_content(r.get("json_content"))
        if not parsed and r.get("size_exceeded") and r.get("json_hosted_url"):
            parsed = parse_json_content(client.fetch_hosted(r["json_hosted_url"]))
        if isinstance(parsed, dict):
            links = parsed.get("links")
    return SearchResult(
        id=data.get("id", ""), query=data.get("query", ""),
        links=[SearchLink(l.get("url", ""), l.get("title") or "", l.get("description") or "", l.get("markdown_content"))
               for l in (links or []) if isinstance(l, dict) and l.get("url")],
        size_exceeded=bool(r.get("size_exceeded")), json_hosted_url=r.get("json_hosted_url"),
        credits_consumed=data.get("credits_consumed"), latency_ms=data.get("_latency_ms"),
    )


def create_search(client: OlostepClient, query: str, limit: int = 8, include_domains: list[str] | None = None,
                  exclude_domains: list[str] | None = None) -> SearchResult:
    body: dict = {"query": query, "limit": limit}
    if include_domains:
        body["include_domains"] = include_domains
    if exclude_domains:
        body["exclude_domains"] = exclude_domains
    return _parse(client, client.request("POST", "/searches", json_body=body, operation="search"))


def get_search(client: OlostepClient, search_id: str) -> SearchResult:
    return _parse(client, client.request("GET", f"/searches/{search_id}", operation="search_get"))
