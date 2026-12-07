"""External Grafana Loki LogQL client for real application log retrieval."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import httpx

from app.core.logging import get_logger

log = get_logger(__name__)
ERROR_PATTERN = re.compile(r"(exception|traceback|timeout|timed out|connection refused|pool exhausted|fatal|error)", re.I)


def check_loki(base_url: str, timeout: float = 5.0) -> tuple[bool, str]:
    if not base_url:
        return False, "Loki URL is not configured"
    url = base_url.rstrip("/")
    try:
        r = httpx.get(f"{url}/ready", timeout=timeout)
        if r.status_code < 400:
            return True, "Loki is reachable"
        return False, f"HTTP {r.status_code}"
    except Exception as exc:
        return False, str(exc)[:200]


def _classify_level(line: str) -> str:
    low = line.lower()
    if "fatal" in low or "critical" in low:
        return "FATAL"
    if "error" in low or "exception" in low or "traceback" in low or "timeout" in low:
        return "ERROR"
    if "warn" in low:
        return "WARN"
    return "INFO"


def query_loki_logs(base_url: str, service_name: str, minutes: int = 30, limit: int = 100,
                    timeout: float = 8.0) -> list[dict]:
    """Query Loki /loki/api/v1/query_range for a service and extract error/timeout signals."""
    if not base_url:
        return []
    url = base_url.rstrip("/")
    end = datetime.now(timezone.utc)
    start = end - timedelta(minutes=minutes)
    params = {
        "query": f'{{service="{service_name}"}}',
        "start": str(int(start.timestamp() * 1e9)),
        "end": str(int(end.timestamp() * 1e9)),
        "limit": limit,
    }
    try:
        r = httpx.get(f"{url}/loki/api/v1/query_range", params=params, timeout=timeout)
        if r.status_code != 200:
            return []
        streams = ((r.json().get("data") or {}).get("result")) or []
        out: list[dict] = []
        for stream in streams:
            labels = stream.get("stream") or {}
            for ts_ns, msg in stream.get("values") or []:
                ts = datetime.fromtimestamp(int(ts_ns) / 1e9, tz=timezone.utc)
                out.append({
                    "timestamp": ts,
                    "level": labels.get("level", _classify_level(msg)).upper(),
                    "message": msg[:2000],
                    "has_error_pattern": bool(ERROR_PATTERN.search(msg)),
                    "attributes": labels,
                })
        return out
    except Exception as exc:
        log.warning("loki query failed for %s: %s", url, exc)
        return []
