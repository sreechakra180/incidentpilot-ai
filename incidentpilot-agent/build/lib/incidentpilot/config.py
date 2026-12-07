"""Explicitly configured agent settings (~/.incidentpilot/agent.json)."""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_DIR = Path.home() / ".incidentpilot"
DEFAULT_CONFIG_PATH = DEFAULT_DIR / "agent.json"


@dataclass
class AgentConfig:
    api_url: str = "http://localhost:8000"
    ingestion_token: str = ""
    access_token: str = ""
    refresh_token: str = ""
    application_name: str = "my-local-app"
    environment: str = "local"
    runtime: str = "python"
    interval_seconds: int = 15
    process_names: list[str] = field(default_factory=list)
    log_paths: list[str] = field(default_factory=list)
    agent_id: str = field(default_factory=lambda: f"ag-{uuid.uuid4().hex[:12]}")

    def save(self, path: Path = DEFAULT_CONFIG_PATH) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path

    @classmethod
    def load(cls, path: Path = DEFAULT_CONFIG_PATH) -> "AgentConfig":
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
