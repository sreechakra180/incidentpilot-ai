"""Prometheus connector: polls one PromQL expression per platform metric for one service."""
from __future__ import annotations

import math

from app.integrations.connector import Connector, ConnectorError

DEFAULT_QUERIES = {
    "cpu": '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100)',
    "memory": '(1 - (sum(node_memory_MemAvailable_bytes) / sum(node_memory_MemTotal_bytes))) * 100',
    "disk": 'max(1 - (node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100',
    "network": '(sum(rate(node_network_receive_bytes_total[2m])) + sum(rate(node_network_transmit_bytes_total[2m]))) * 8 / 1000000',
    "latency_ms": 'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[2m])) by (le)) * 1000',
    "error_rate": 'sum(rate(http_requests_total{status=~"5.."}[2m])) / clamp_min(sum(rate(http_requests_total[2m])), 1) * 100',
    "db_connections": 'sum(pg_stat_activity_count)',
}


def _scalar(c: Connector, expr: str) -> float | None:
    result = (c.request("GET", "/api/v1/query", params={"query": expr}).get("data") or {}).get("result") or []
    if not result:
        return None
    value = float(result[0]["value"][1])
    return round(value, 4) if math.isfinite(value) else None


def check(c: Connector, config: dict) -> str:
    up = _scalar(c, "count(up)")
    return f"Prometheus is reachable ({int(up or 0)} scrape targets)"


def fetch(c: Connector, config: dict) -> dict[str, float | None]:
    sample = {f: _scalar(c, expr) for f, expr in {**DEFAULT_QUERIES, **(config.get("queries") or {})}.items()}
    if all(v is None for v in sample.values()):
        raise ConnectorError("Connected, but none of the metric queries returned data; set `queries` for your metric names")
    return sample
