"""Resilient HTTPS uploader with Bearer JWT refresh and exponential backoff retries."""
from __future__ import annotations

import time
from typing import Callable

import httpx


class TelemetryUploader:
    def __init__(
        self,
        api_url: str,
        token: str = "",
        access_token: str = "",
        refresh_token: str = "",
        on_token_refresh: Callable[[str], None] | None = None,
        timeout: float = 10.0,
        max_retries: int = 3,
    ):
        self.api_url = api_url.rstrip("/")
        self.token = token
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.on_token_refresh = on_token_refresh
        self.timeout = timeout
        self.max_retries = max_retries

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.access_token:
            h["Authorization"] = f"Bearer {self.access_token}"
        elif self.token:
            h["X-Ingestion-Token"] = self.token
        return h

    def _try_refresh(self) -> bool:
        if not self.refresh_token:
            return False
        try:
            r = httpx.post(
                f"{self.api_url}/api/agent/refresh",
                json={"refresh_token": self.refresh_token},
                timeout=self.timeout,
            )
            if r.status_code == 200:
                new_acc = r.json().get("access_token")
                if new_acc:
                    self.access_token = new_acc
                    if self.on_token_refresh:
                        self.on_token_refresh(new_acc)
                    return True
        except Exception:
            pass
        return False

    def post(self, path: str, payload: dict, auth_required: bool = True) -> dict | None:
        url = f"{self.api_url}{path}"
        delay = 1.0
        for attempt in range(1, self.max_retries + 1):
            try:
                headers = self._headers() if auth_required else {"Content-Type": "application/json"}
                r = httpx.post(url, json=payload, headers=headers, timeout=self.timeout)
                if 200 <= r.status_code < 300:
                    return r.json()
                if r.status_code == 401 and auth_required and self._try_refresh():
                    continue
                if r.status_code in (400, 401, 403, 404):
                    return {"error": f"HTTP {r.status_code}: {r.text[:200]}"}
            except Exception as exc:
                if attempt == self.max_retries:
                    return {"error": str(exc)}
            time.sleep(delay)
            delay = min(delay * 2, 16.0)
        return None
