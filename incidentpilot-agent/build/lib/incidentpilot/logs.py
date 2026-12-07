"""Explicitly configured log file tailing with automatic secret redaction."""
from __future__ import annotations

import re
from pathlib import Path

SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._-]+|sk-ant-[A-Za-z0-9_-]+|ip_[A-Za-z0-9_-]+|(?:password|api_key|secret|token)\s*[=:]\s*\S+)",
    re.I,
)


def redact_secrets(text: str) -> str:
    return SECRET_RE.sub("[REDACTED]", text)


def classify_level(line: str) -> str:
    low = line.lower()
    if "fatal" in low or "critical" in low:
        return "FATAL"
    if "error" in low or "exception" in low or "traceback" in low or "timeout" in low:
        return "ERROR"
    if "warn" in low:
        return "WARN"
    return "INFO"


class LogTailer:
    """Tracks byte offsets for explicitly configured log files only."""

    def __init__(self, paths: list[str]):
        self.paths = [Path(p) for p in paths if p.strip()]
        self.offsets: dict[Path, int] = {}

    def read_new(self, max_lines: int = 200) -> list[dict]:
        out: list[dict] = []
        for p in self.paths:
            if not p.is_file():
                continue
            size = p.stat().st_size
            pos = self.offsets.get(p, max(0, size - 8192))
            if size < pos:
                pos = 0  # log rotated
            with p.open("r", encoding="utf-8", errors="replace") as fh:
                fh.seek(pos)
                lines = fh.readlines()[:max_lines]
                self.offsets[p] = fh.tell()
            for raw in lines:
                line = raw.strip()
                if not line:
                    continue
                out.append({
                    "level": classify_level(line),
                    "message": redact_secrets(line[:2000]),
                    "attributes": {"log_file": p.name},
                })
        return out
