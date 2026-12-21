"""Shared HTTP plumbing for pull connectors: SSRF check, authentication, TLS and readable errors."""
from __future__ import annotations

import ssl

import httpx

from app.core.http import tls_verify
from app.core.ssrf import SSRFError, validate_integration_url


class ConnectorError(RuntimeError):
    """Message is safe to show to the user: it never contains the credential."""


class Connector:
    """Read-only HTTP client for one integration. Use as a context manager."""

    def __init__(self, config: dict, secret: str | None, transport: httpx.BaseTransport | None = None, timeout: float = 10.0):
        try:
            self.url = validate_integration_url(config["url"]).rstrip("/")
        except SSRFError as exc:
            raise ConnectorError(str(exc)) from exc
        headers, auth = {}, None
        if secret:
            scheme = config.get("auth", "bearer")
            if scheme == "basic":
                user, _, password = secret.partition(":")
                auth = (user, password)
            else:
                headers["Authorization"] = f"{'ApiKey' if scheme == 'api_key' else 'Bearer'} {secret}"
        if config.get("tenant_id"):
            headers["X-Scope-OrgID"] = config["tenant_id"]
        verify = tls_verify()
        if config.get("ca_cert"):
            try:
                verify = ssl.create_default_context(cadata=config["ca_cert"])
            except (ssl.SSLError, ValueError) as exc:
                raise ConnectorError("The CA certificate is not valid PEM") from exc
        # Redirects are not followed: they could lead to an address that was never validated.
        self.http = httpx.Client(headers=headers, auth=auth, verify=verify, timeout=timeout, follow_redirects=False, transport=transport)

    def __enter__(self) -> "Connector":
        return self

    def __exit__(self, *_) -> None:
        self.http.close()

    def request(self, method: str, path: str, optional: bool = False, **kw) -> dict | None:
        """JSON response. With `optional`, an API the server does not offer returns None instead of failing."""
        try:
            r = self.http.request(method, self.url + path, **kw)
        except httpx.TimeoutException as exc:
            raise ConnectorError(f"Timed out connecting to {self.url}") from exc
        except httpx.HTTPError as exc:
            raise ConnectorError(f"Cannot reach {self.url}: {str(exc)[:160]}") from exc
        if optional and r.status_code in (404, 503):
            return None
        if r.status_code in (401, 403):
            raise ConnectorError(f"Access denied (HTTP {r.status_code}) for {path.split('?')[0]}: check the credential and its permissions")
        if r.status_code >= 300:
            raise ConnectorError(f"HTTP {r.status_code} from {path.split('?')[0]}: {r.text[:160]}")
        try:
            return r.json()
        except ValueError as exc:
            raise ConnectorError(f"{path.split('?')[0]} did not return JSON; is this the right URL?") from exc
