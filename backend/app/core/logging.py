"""Structured JSON logging with optional Loki push and secret redaction."""
import json
import logging
import queue
import re
import sys
import threading
import time

import httpx

from app.core.http import tls_verify

_SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]+", re.I),
    re.compile(r"olostep_[A-Za-z0-9]+"),
    re.compile(r"sk-ant-[A-Za-z0-9_\-]+"),
]


def redact(text: str) -> str:
    for pat in _SECRET_PATTERNS:
        text = pat.sub(lambda m: (m.group(1) if m.groups() else "") + "***REDACTED***", text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + "Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": redact(record.getMessage()),
        }
        extra = getattr(record, "ctx", None)
        if extra:
            payload["ctx"] = json.loads(redact(json.dumps(extra, default=str)))
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload)


class LokiHandler(logging.Handler):
    """Pushes log lines to Loki's HTTP API from a background thread (never blocks requests)."""

    def __init__(self, url: str, labels: dict[str, str]):
        super().__init__()
        self.url = url.rstrip("/") + "/loki/api/v1/push"
        self.labels = labels
        self.q: queue.Queue = queue.Queue(maxsize=10000)
        threading.Thread(target=self._worker, daemon=True).start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.q.put_nowait((record.levelname.lower(), str(time.time_ns()), self.format(record)))
        except queue.Full:
            pass

    def _worker(self) -> None:
        client = httpx.Client(timeout=5, verify=tls_verify())
        while True:
            batch = [self.q.get()]
            while not self.q.empty() and len(batch) < 200:
                batch.append(self.q.get_nowait())
            streams: dict[str, list] = {}
            for level, ts, line in batch:
                streams.setdefault(level, []).append([ts, line])
            body = {"streams": [{"stream": {**self.labels, "level": lvl}, "values": vals} for lvl, vals in streams.items()]}
            try:
                client.post(self.url, json=body)
            except Exception:  # Loki down must never break the app
                time.sleep(2)


def configure_logging(level: str = "INFO", loki_url: str = "") -> None:
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level.upper())
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(JsonFormatter())
    root.addHandler(stream)
    if loki_url:
        loki = LokiHandler(loki_url, {"app": "incidentpilot-backend"})
        loki.setFormatter(JsonFormatter())
        root.addHandler(loki)
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def log_ctx(logger: logging.Logger, level: int, msg: str, **ctx) -> None:
    logger.log(level, msg, extra={"ctx": ctx})
