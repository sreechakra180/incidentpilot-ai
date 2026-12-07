"""Main collection loop combining metrics, process health, logs, and heartbeats."""
from __future__ import annotations

import signal
import time
from datetime import datetime, timezone

from incidentpilot.config import AgentConfig
from incidentpilot.heartbeat import heartbeat_payload, registration_payload
from incidentpilot.logs import LogTailer
from incidentpilot.metrics import collect_host_metrics
from incidentpilot.process_monitor import check_processes
from incidentpilot.uploader import TelemetryUploader


class AgentRunner:
    def __init__(self, cfg: AgentConfig):
        self.cfg = cfg

        def _save_refreshed(new_tok: str) -> None:
            self.cfg.access_token = new_tok
            self.cfg.save()

        self.uploader = TelemetryUploader(
            cfg.api_url,
            token=cfg.ingestion_token,
            access_token=cfg.access_token,
            refresh_token=cfg.refresh_token,
            on_token_refresh=_save_refreshed,
        )
        self.tailer = LogTailer(cfg.log_paths)
        self.running = True

    def stop(self, *_args) -> None:
        self.running = False

    def collect_once(self) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        host_m = collect_host_metrics()
        procs = check_processes(self.cfg.process_names)
        down_count = sum(1 for p in procs if not p["running"])
        error_rate = round((down_count / len(procs)) * 100.0, 2) if procs else 0.0

        m_res = self.uploader.post("/api/ingest/metrics", {
            "metrics": [{
                "service_name": self.cfg.application_name,
                "environment": self.cfg.environment,
                "timestamp": now,
                "cpu": host_m["cpu"],
                "memory": host_m["memory"],
                "disk": host_m["disk"],
                "network": host_m["network"],
                "error_rate": error_rate,
            }]
        })

        new_logs = self.tailer.read_new()
        l_res = None
        if new_logs:
            l_res = self.uploader.post("/api/ingest/logs", {
                "logs": [{
                    "service_name": self.cfg.application_name,
                    "timestamp": now,
                    **entry,
                } for entry in new_logs]
            })

        hb_res = self.uploader.post("/api/agent/heartbeat", heartbeat_payload(self.cfg, procs))
        return {"metrics": m_res, "logs": l_res, "heartbeat": hb_res}

    def run_forever(self) -> None:
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
        reg = self.uploader.post("/api/agent/register", registration_payload(self.cfg))
        print(f"[incidentpilot-agent] Registered: {reg}")
        while self.running:
            res = self.collect_once()
            print(f"[incidentpilot-agent] Tick sent: metrics={res.get('metrics')} heartbeat={res.get('heartbeat')}")
            for _ in range(max(1, self.cfg.interval_seconds)):
                if not self.running:
                    break
                time.sleep(1)
        print("[incidentpilot-agent] Graceful shutdown complete.")
