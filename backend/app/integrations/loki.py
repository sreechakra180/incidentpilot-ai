"""Grafana Loki connector: pulls warning/error lines with LogQL."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone

from app.integrations.connector import Connector

PAGE = 1000
FIRST_LOOKBACK_S = 300
MAX_LOOKBACK_S = 3600  # after an outage, resume at most this far back
PROBLEM_FILTER = '|~ "(?i)(warn|error|fatal|critical|exception|traceback|panic|timed? ?out|refused|denied|killed)"'
SERVICE_LABELS = ("service_name", "app", "app_kubernetes_io_name", "service", "container", "job")
_LEVELS = (("FATAL", re.compile(r"\b(fatal|critical|panic)\b", re.I)),
           ("ERROR", re.compile(r"\berror\b|exception|traceback|timed? ?out|refused|denied|killed", re.I)),
           ("WARN", re.compile(r"\bwarn(ing)?\b", re.I)))


def classify_level(line: str, declared: str | None = None) -> str:
    """Level from the log store if it declares one, else from the line."""
    d = (declared or "").upper()
    if d in ("FATAL", "CRITICAL", "ERROR", "WARN", "INFO", "DEBUG"):
        return d
    if d in ("WARNING", "ERR", "EMERGENCY", "ALERT"):
        return "WARN" if d == "WARNING" else "ERROR" if d == "ERR" else "FATAL"
    return next((name for name, rx in _LEVELS if rx.search(line)), "INFO")


def check(c: Connector, config: dict) -> str:
    labels = c.request("GET", "/loki/api/v1/labels").get("data") or []
    return f"Loki is reachable ({len(labels)} labels visible)"


def fetch(c: Connector, config: dict, state: dict) -> tuple[list[dict], dict]:
    """Lines after the cursor, oldest first, and the new cursor."""
    now = time.time_ns()
    start = max(int(state.get("cursor") or now - FIRST_LOOKBACK_S * 10 ** 9), now - MAX_LOOKBACK_S * 10 ** 9)
    selector = config.get("selector") or '{service_name=~".+"}'
    data = c.request("GET", "/loki/api/v1/query_range", params={
        "query": f"{selector} {PROBLEM_FILTER}", "start": str(start), "end": str(now), "limit": PAGE, "direction": "forward"})
    preferred = config.get("service_label")
    out, last = [], start - 1
    for stream in (data.get("data") or {}).get("result") or []:
        labels = stream.get("stream") or {}
        service = next((labels[k] for k in ((preferred,) if preferred else SERVICE_LABELS) if labels.get(k)), None)
        for value in stream.get("values") or []:
            ts, line = int(value[0]), value[1]
            last = max(last, ts)
            if service:
                out.append({"service": service, "timestamp": datetime.fromtimestamp(ts / 1e9, tz=timezone.utc),
                            "level": classify_level(line, labels.get("detected_level") or labels.get("level")),
                            "message": line, "attributes": {"source": "loki", **labels}})
    out.sort(key=lambda x: x["timestamp"])
    return out, {"cursor": str(last + 1)}
