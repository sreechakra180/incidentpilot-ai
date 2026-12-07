"""Agent registration and periodic heartbeat payloads."""
from __future__ import annotations

import platform
import socket

from incidentpilot import __version__
from incidentpilot.config import AgentConfig


def registration_payload(cfg: AgentConfig) -> dict:
    return {
        "agent_id": cfg.agent_id,
        "application_name": cfg.application_name,
        "hostname": socket.gethostname(),
        "os_platform": f"{platform.system()} {platform.release()}",
        "agent_version": __version__,
        "environment": cfg.environment,
        "runtime": cfg.runtime,
        "monitored_processes": cfg.process_names,
        "monitored_log_paths": cfg.log_paths,
    }


def heartbeat_payload(cfg: AgentConfig, proc_status: list[dict]) -> dict:
    any_down = any(not p.get("running", True) for p in proc_status)
    return {
        "agent_id": cfg.agent_id,
        "application_name": cfg.application_name,
        "monitored_processes": proc_status,
        "status": "degraded" if any_down else "online",
    }
