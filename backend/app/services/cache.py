"""Redis-backed JSON cache with in-memory fallback (used for Olostep research results)."""
from __future__ import annotations

import json
import threading
import time

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


class Cache:
    def __init__(self):
        self._mem: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._redis = None
        self._redis_ok = False
        url = get_settings().redis_url
        if url:
            try:
                import redis

                self._redis = redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
                self._redis.ping()
                self._redis_ok = True
            except Exception as exc:  # fall back to memory
                log.warning("Redis unavailable, using in-memory cache: %s", exc)

    def status(self) -> str:
        if not self._redis:
            return "not_configured"
        try:
            self._redis.ping()
            self._redis_ok = True
            return "up"
        except Exception:
            self._redis_ok = False
            return "down"

    def get(self, key: str):
        if self._redis_ok:
            try:
                raw = self._redis.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                pass
        with self._lock:
            item = self._mem.get(key)
            if item and item[0] > time.time():
                return json.loads(item[1])
        return None

    def set(self, key: str, value, ttl: int = 86400) -> None:
        raw = json.dumps(value, default=str)
        if self._redis_ok:
            try:
                self._redis.setex(key, ttl, raw)
                return
            except Exception:
                pass
        with self._lock:
            self._mem[key] = (time.time() + ttl, raw)


cache = Cache()
