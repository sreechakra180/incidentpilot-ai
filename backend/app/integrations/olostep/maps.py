"""Maps API: POST /v1/maps, GET /v1/maps/{map_id} (discover URLs on documentation sites)."""
from __future__ import annotations

from app.integrations.olostep.client import OlostepClient


def create_map(client: OlostepClient, url: str, search_query: str | None = None, top_n: int | None = None,
               include_urls: list[str] | None = None, exclude_urls: list[str] | None = None,
               cursor: str | None = None) -> dict:
    body: dict = {"url": url}
    if search_query:
        body["search_query"] = search_query
    if top_n:
        body["top_n"] = top_n
    if include_urls:
        body["include_urls"] = include_urls
    if exclude_urls:
        body["exclude_urls"] = exclude_urls
    if cursor:
        body["cursor"] = cursor
    return client.request("POST", "/maps", json_body=body, operation="map")


def get_map(client: OlostepClient, map_id: str) -> dict:
    return client.request("GET", f"/maps/{map_id}", operation="map_get")
