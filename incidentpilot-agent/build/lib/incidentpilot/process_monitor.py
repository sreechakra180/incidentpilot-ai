"""Monitor explicitly configured process names for availability and resource usage."""
from __future__ import annotations

import psutil


def check_processes(process_names: list[str]) -> list[dict]:
    if not process_names:
        return []
    targets = {n.lower() for n in process_names}
    found: dict[str, dict] = {}
    for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
        try:
            name = (proc.info.get("name") or "").lower()
            for t in targets:
                if t in name:
                    found[t] = {
                        "name": t,
                        "pid": proc.info["pid"],
                        "running": True,
                        "cpu_percent": round(float(proc.info.get("cpu_percent") or 0.0), 2),
                        "memory_percent": round(float(proc.info.get("memory_percent") or 0.0), 2),
                    }
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return [found.get(t, {"name": t, "pid": None, "running": False, "cpu_percent": 0.0, "memory_percent": 0.0})
            for t in process_names]
