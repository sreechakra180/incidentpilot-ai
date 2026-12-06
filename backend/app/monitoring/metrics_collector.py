"""Metric collection: REAL host/process metrics for the backend + Prometheus instruments."""
from __future__ import annotations

import threading
import time

import psutil
from prometheus_client import Counter, Gauge, Histogram

REAL_SERVICE_NAME = "incidentpilot-backend"

# ---------------- Prometheus instruments ----------------
SERVICE_METRIC = Gauge(
    "incidentpilot_service_metric", "Latest telemetry value per service",
    ["service", "metric", "simulated"],
)
SERVICE_HEALTH = Gauge("incidentpilot_service_healthy", "1 healthy, 0.5 degraded, 0 down", ["service", "simulated"])
ANOMALIES_TOTAL = Counter("incidentpilot_anomalies_total", "Anomalies detected", ["service", "category"])
INCIDENTS_TOTAL = Counter("incidentpilot_incidents_total", "Incidents opened", ["service", "severity"])
OPEN_INCIDENTS = Gauge("incidentpilot_open_incidents", "Currently open incidents")
OLOSTEP_REQUESTS = Counter("incidentpilot_olostep_requests_total", "Olostep API calls", ["operation", "status"])
REMEDIATIONS_TOTAL = Counter("incidentpilot_remediation_actions_total", "Remediation executions", ["action", "status"])
HTTP_LATENCY = Histogram("incidentpilot_http_request_seconds", "Backend HTTP latency", ["method", "route", "status"])


class RequestStats:
    """Accumulates REAL request latency / error counts between monitoring ticks."""

    def __init__(self):
        self.lock = threading.Lock()
        self.count = 0
        self.errors = 0
        self.total_ms = 0.0

    def record(self, ms: float, status: int) -> None:
        with self.lock:
            self.count += 1
            self.total_ms += ms
            if status >= 500:
                self.errors += 1

    def drain(self) -> tuple[float | None, float | None]:
        with self.lock:
            if self.count == 0:
                return None, None
            lat, err = self.total_ms / self.count, 100.0 * self.errors / self.count
            self.count = self.errors = 0
            self.total_ms = 0.0
            return lat, err


request_stats = RequestStats()


class HostMetricsCollector:
    """Collects real CPU / memory / disk / network of the host running the backend."""

    def __init__(self):
        self._last_net = psutil.net_io_counters()
        self._last_t = time.monotonic()
        psutil.cpu_percent(interval=None)  # prime

    def collect(self, db_connections: float | None = None) -> dict[str, float | None]:
        now = time.monotonic()
        net = psutil.net_io_counters()
        dt = max(1e-3, now - self._last_t)
        mbps = ((net.bytes_sent + net.bytes_recv) - (self._last_net.bytes_sent + self._last_net.bytes_recv)) * 8 / dt / 1e6
        self._last_net, self._last_t = net, now
        try:
            disk = psutil.disk_usage("/").percent
        except Exception:
            disk = None
        latency, err = request_stats.drain()
        return {
            "cpu": psutil.cpu_percent(interval=None),
            "memory": psutil.virtual_memory().percent,
            "disk": disk,
            "network": round(mbps, 3),
            "latency_ms": None if latency is None else round(latency, 2),
            "error_rate": err,
            "db_connections": db_connections,
        }


def publish_sample(service: str, sample: dict, simulated: bool) -> None:
    for k, v in sample.items():
        if v is not None:
            SERVICE_METRIC.labels(service, k, str(simulated).lower()).set(v)
