"""System and explicit-process CPU / memory / disk / network metrics."""
from __future__ import annotations

import psutil


def collect_host_metrics() -> dict:
    cpu = round(float(psutil.cpu_percent(interval=0.2)), 2)
    mem = round(float(psutil.virtual_memory().percent), 2)
    disk = round(float(psutil.disk_usage("/").percent if hasattr(psutil, "disk_usage") else 0.0), 2)
    net = psutil.net_io_counters()
    net_mbps = round(float((net.bytes_sent + net.bytes_recv) / (1024 * 1024)), 2)
    return {"cpu": cpu, "memory": mem, "disk": disk, "network": net_mbps}
