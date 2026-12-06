"""Scrapes API: POST /v1/scrapes, GET /v1/scrapes/{scrape_id}."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.integrations.olostep.client import OlostepClient, parse_json_content


@dataclass
class ScrapeResult:
    id: str
    url: str
    markdown: str
    text: str
    title: str | None
    status_code: int | None
    json_content: object
    hosted_urls: dict = field(default_factory=dict)
    size_exceeded: bool = False
    credits_consumed: float | None = None
    latency_ms: float | None = None
    links_on_page: list = field(default_factory=list)


def _parse(client: OlostepClient, data: dict, fetch_hosted: bool = True) -> ScrapeResult:
    r = data.get("result") or {}
    meta = r.get("page_metadata") or {}
    hosted = {k: r[k] for k in ("markdown_hosted_url", "html_hosted_url", "text_hosted_url", "json_hosted_url")
              if r.get(k)}
    markdown = r.get("markdown_content") or ""
    size_exceeded = bool(r.get("size_exceeded"))
    if size_exceeded and not markdown and fetch_hosted and hosted.get("markdown_hosted_url"):
        markdown = client.fetch_hosted(hosted["markdown_hosted_url"])
    return ScrapeResult(
        id=data.get("id", ""), url=data.get("url_to_scrape", ""), markdown=markdown,
        text=r.get("text_content") or "", title=meta.get("title"), status_code=meta.get("status_code"),
        json_content=parse_json_content(r.get("json_content")), hosted_urls=hosted,
        size_exceeded=size_exceeded, credits_consumed=data.get("credits_consumed"),
        latency_ms=data.get("_latency_ms"), links_on_page=r.get("links_on_page") or [],
    )


def create_scrape(client: OlostepClient, url: str, formats: list[str] | None = None,
                  remove_css_selectors: str = "default") -> ScrapeResult:
    body = {"url_to_scrape": url, "formats": formats or ["markdown"], "remove_css_selectors": remove_css_selectors}
    return _parse(client, client.request("POST", "/scrapes", json_body=body, operation="scrape"))


def get_scrape(client: OlostepClient, scrape_id: str) -> ScrapeResult:
    return _parse(client, client.request("GET", f"/scrapes/{scrape_id}", operation="scrape_get"))
