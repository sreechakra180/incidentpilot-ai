"""Retrieve API: GET /v1/retrieve?retrieve_id=...  (bridge from crawl/batch items to content)."""
from __future__ import annotations

from app.integrations.olostep.client import OlostepClient, parse_json_content


def retrieve(client: OlostepClient, retrieve_id: str, formats: list[str] | None = None) -> dict:
    params: list[tuple[str, str]] = [("retrieve_id", retrieve_id)]
    for f in formats or ["markdown"]:
        params.append(("formats", f))
    data = client.request("GET", "/retrieve", params=params, operation="retrieve")
    markdown = data.get("markdown_content") or ""
    if data.get("size_exceeded") and not markdown and data.get("markdown_hosted_url"):
        markdown = client.fetch_hosted(data["markdown_hosted_url"])
    return {
        "retrieve_id": retrieve_id,
        "markdown": markdown,
        "html": data.get("html_content") or "",
        "json": parse_json_content(data.get("json_content")),
        "size_exceeded": bool(data.get("size_exceeded")),
        "hosted_urls": {k: data[k] for k in ("markdown_hosted_url", "html_hosted_url", "json_hosted_url") if data.get(k)},
    }
