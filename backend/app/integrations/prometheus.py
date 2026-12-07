"""External Prometheus PromQL client for customer infrastructure polling."""
from __future__ import annotations

import httpx

from app.core.logging import get_logger

log = get_logger(__name__)

DEFAULT_QUERIES = {
    "cpu": '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100)',
    "memory": '(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100',
    "disk": '(1 - (node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})) * 100',
    "network": 'sum(rate(node_network_receive_bytes_total[2m]) + rate(node_network_transmit_bytes_total[2m])) * 8 / 1000000',
    "latency_ms": 'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[2m])) by (le)) * 1000',
    "error_rate": 'sum(rate(http_requests_total{status=~"5.."}[2m])) / clamp_min(sum(rate(http_requests_total[2m])), 1) * 100',
    "db_connections": 'sum(pg_stat_activity_count)',
}


def check_prometheus(base_url: str, timeout: float = 5.0) -> tuple[bool, str]:
    if not base_url:
        return False, "Prometheus URL is not configured"
    url = base_url.rstrip("/")
    try:
        r = httpx.get(f"{url}/-/ready", timeout=timeout)
        if r.status_code < 400:
            return True, "Prometheus is reachable"
        return False, f"HTTP {r.status_code}"
    except Exception as exc:
        return False, str(exc)[:200]


def _query_scalar(client: httpx.Client, base_url: str, expr: str) -> float | None:
    try:
        r = client.get(f"{base_url}/api/v1/query", params={"query": expr})
        if r.status_code != 200:
            return None
        data = r.json()
        res = (data.get("data") or {}).get("result") or []
        if not res:
            return None
        val = res[0].get("value")
        if isinstance(val, list) and len(val) >= 2:
            return round(float(val[1]), 4)
    except Exception:
        return None
    return None


def fetch_prometheus_metrics(base_url: str, queries: dict | None = None, timeout: float = 8.0) -> dict | None:
    """Poll Prometheus for standard SRE metrics. Returns None if endpoint is unreachable."""
    if not base_url:
        return None
    url = base_url.rstrip("/")
    qmap = {**DEFAULT_QUERIES, **(queries or {})}
    sample: dict[str, float | None] = {}
    try:
        with httpx.Client(timeout=timeout) as client:
            for k, expr in qmap.items():
                sample[k] = _query_scalar(client, url, expr)
    except Exception as exc:
        log.warning("prometheus poll failed for %s: %s", url, exc)
        return None
    if all(v is None for v in sample.values()):
        return None
    return sample
