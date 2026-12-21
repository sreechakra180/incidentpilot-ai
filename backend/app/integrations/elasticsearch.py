"""Elasticsearch / OpenSearch connector: pulls warning/error documents with the _search API."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from app.integrations.connector import Connector
from app.integrations.loki import FIRST_LOOKBACK_S, MAX_LOOKBACK_S, PAGE, classify_level

LEVEL_FIELDS = ("log.level", "level", "severity")
SERVICE_FIELDS = ("service.name", "kubernetes.labels.app", "kubernetes.container.name", "service", "app")
PROBLEM_WORDS = "warn warning error fatal critical exception traceback panic timeout refused denied killed"


def _pick(doc: dict, path: str):
    """Read `a.b.c` from nested or flattened documents."""
    if path in doc:
        return doc[path]
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _index(config: dict) -> str:
    return quote(config.get("index") or "logs-*", safe="*,-_.")


def check(c: Connector, config: dict) -> str:
    n = c.request("POST", f"/{_index(config)}/_count", params={"ignore_unavailable": "true"})["count"]
    return f"Elasticsearch is reachable ({n} documents in {config.get('index') or 'logs-*'})"


def fetch(c: Connector, config: dict, state: dict) -> tuple[list[dict], dict]:
    now = datetime.now(timezone.utc)
    ts_field, msg_field = config.get("timestamp_field") or "@timestamp", config.get("message_field") or "message"
    oldest = now - timedelta(seconds=MAX_LOOKBACK_S)
    cursor = datetime.fromisoformat(state["cursor"]) if state.get("cursor") else now - timedelta(seconds=FIRST_LOOKBACK_S)
    # `gte` plus the ids already read at that instant: documents sharing a millisecond are neither lost nor repeated
    seen = set(state.get("seen") or [])
    data = c.request("POST", f"/{_index(config)}/_search", params={"ignore_unavailable": "true"}, json={
        "size": PAGE, "sort": [{ts_field: "asc"}],
        "query": {"bool": {
            "filter": [{"range": {ts_field: {"gte": max(cursor, oldest).isoformat(), "lte": now.isoformat()}}}],
            "should": [{"match": {msg_field: PROBLEM_WORDS}},
                       *({"terms": {f: ["warn", "warning", "error", "fatal", "critical", "WARN", "WARNING", "ERROR", "FATAL", "CRITICAL"]}}
                         for f in LEVEL_FIELDS)],
            "minimum_should_match": 1}}})
    out, last, last_ids = [], None, []
    preferred = config.get("service_field")
    for hit in (data.get("hits") or {}).get("hits") or []:
        doc = hit.get("_source") or {}
        raw = _pick(doc, ts_field)
        if raw is None:
            continue
        ts = datetime.fromtimestamp(raw / 1000, tz=timezone.utc) if isinstance(raw, (int, float)) else datetime.fromisoformat(str(raw))
        ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
        last_ids = [*last_ids, hit["_id"]] if ts == last else [hit["_id"]]
        last = ts
        service = next((v for f in ((preferred,) if preferred else SERVICE_FIELDS) if isinstance(v := _pick(doc, f), str) and v), None)
        message = str(_pick(doc, msg_field) or "")
        if hit["_id"] in seen or not service or not message:
            continue
        declared = next((v for f in LEVEL_FIELDS if isinstance(v := _pick(doc, f), str)), None)
        out.append({"service": service, "timestamp": ts, "level": classify_level(message, declared), "message": message,
                    "attributes": {"source": "elasticsearch", "index": hit.get("_index")}})
    if last is None:
        return out, dict(state) or {"cursor": cursor.isoformat()}
    return out, {"cursor": last.isoformat(), "seen": last_ids if last != cursor else [*seen, *last_ids][-PAGE:]}
