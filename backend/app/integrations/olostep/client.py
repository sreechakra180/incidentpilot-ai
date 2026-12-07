"""Low-level Olostep REST client.

* Base URL https://api.olostep.com/v1, `Authorization: Bearer <OLOSTEP_API_KEY>` (server-side only).
* Timeouts, retries with exponential backoff for transient failures (429 / 5xx / network).
* Errors mapped to typed exceptions; the key is never logged.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.core.http import tls_verify

from app.core.config import get_settings
from app.core.logging import get_logger, log_ctx
from app.monitoring.metrics_collector import OLOSTEP_REQUESTS

log = get_logger("olostep")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class OlostepError(Exception):
    def __init__(self, message: str, status_code: int | None = None, code: str | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.body = body


class OlostepNotConfigured(OlostepError):
    pass


class OlostepAuthError(OlostepError):
    pass


class OlostepRateLimited(OlostepError):
    pass


class OlostepNotFound(OlostepError):
    pass


def parse_json_content(value: Any) -> Any:
    """`json_content` is documented as a stringified JSON; parse it when present."""
    if value is None or value == "":
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


class OlostepClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout: float | None = None,
                 max_retries: int | None = None, transport: httpx.BaseTransport | None = None):
        s = get_settings()
        self.api_key = (api_key if api_key is not None else s.olostep_api_key).strip()
        self.base_url = (base_url or s.olostep_base_url).rstrip("/")
        self.timeout = timeout or s.olostep_timeout_seconds
        self.max_retries = s.olostep_max_retries if max_retries is None else max_retries
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.timeout, connect=10.0),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                     "User-Agent": "IncidentPilot-AI/1.0"},
            transport=self._transport,
            verify=tls_verify(),
        )

    def request(self, method: str, path: str, *, json_body: dict | None = None,
                params: dict | list | None = None, operation: str = "other") -> dict:
        if not self.configured:
            raise OlostepNotConfigured("OLOSTEP_API_KEY is not configured on the server")
        attempt = 0
        with self._client() as client:
            while True:
                attempt += 1
                started = time.perf_counter()
                try:
                    resp = client.request(method, path, json=json_body, params=params)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    elapsed = round((time.perf_counter() - started) * 1000)
                    log_ctx(log, 30, "olostep transport error", operation=operation, path=path,
                            attempt=attempt, elapsed_ms=elapsed, error=type(exc).__name__)
                    if attempt <= self.max_retries:
                        time.sleep(min(8.0, 0.8 * 2 ** (attempt - 1)))
                        continue
                    OLOSTEP_REQUESTS.labels(operation, "network_error").inc()
                    raise OlostepError(f"Olostep request failed: {type(exc).__name__}") from exc

                elapsed = round((time.perf_counter() - started) * 1000)
                log_ctx(log, 20, "olostep request", operation=operation, method=method, path=path,
                        status=resp.status_code, attempt=attempt, elapsed_ms=elapsed)
                if resp.status_code < 400:
                    OLOSTEP_REQUESTS.labels(operation, "success").inc()
                    data = resp.json()
                    if isinstance(data, dict):
                        data.setdefault("_latency_ms", elapsed)
                    return data

                if resp.status_code in RETRYABLE_STATUS and attempt <= self.max_retries:
                    retry_after = resp.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else min(8.0, 0.8 * 2 ** (attempt - 1))
                    time.sleep(delay)
                    continue

                body: Any
                try:
                    body = resp.json()
                except ValueError:
                    body = resp.text[:500]
                err = body.get("error", {}) if isinstance(body, dict) else {}
                code = err.get("code") if isinstance(err, dict) else None
                message = (err.get("message") if isinstance(err, dict) else None) or f"HTTP {resp.status_code}"
                OLOSTEP_REQUESTS.labels(operation, str(resp.status_code)).inc()
                if resp.status_code in (401, 402, 403):
                    raise OlostepAuthError(f"Olostep authentication/billing error: {message}", resp.status_code, code, body)
                if resp.status_code == 429:
                    raise OlostepRateLimited("Olostep rate limit exceeded", 429, code, body)
                if resp.status_code == 404:
                    raise OlostepNotFound(message, 404, code, body)
                raise OlostepError(f"Olostep error: {message}", resp.status_code, code, body)

    def credits_info(self) -> dict:
        """Remaining credit balance (GET https://api.olostep.com/user/credits/info). Does not spend credits."""
        root = self.base_url.removesuffix("/v1")
        data = self.request("GET", f"{root}/user/credits/info", operation="credits_info")
        return {"credits": data.get("credits"), "allow_usage": data.get("allow_usage"),
                "active_subscription": data.get("active_subscription")}

    def fetch_hosted(self, url: str) -> str:
        """Download content from a *_hosted_url (used when size_exceeded is true)."""
        with httpx.Client(timeout=self.timeout, verify=tls_verify()) as c:
            r = c.get(url)
            r.raise_for_status()
            return r.text
