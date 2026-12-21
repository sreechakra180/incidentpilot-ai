"""SSRF protection and safe public health-check probe for customer URLs."""
from __future__ import annotations

import ipaddress
import socket
import time
from urllib.parse import urlparse

import httpx


class SSRFError(ValueError):
    pass


NAT64_NET = ipaddress.IPv6Network("64:ff9b::/96")


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip in NAT64_NET:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _is_never_allowed(ip_str: str) -> bool:
    """Cloud metadata (link-local) and non-unicast addresses stay blocked even for self-hosted installs."""
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_link_local or ip.is_multicast or ip.is_unspecified


def validate_integration_url(url: str) -> str:
    """Connector endpoints: public only, unless the operator allowed private networks."""
    from app.core.config import get_settings

    if not get_settings().allow_private_integration_urls:
        return validate_public_url(url)
    return _validate(url, _is_never_allowed)


def validate_public_url(url: str) -> str:
    """Validate that `url` uses http/https and does not resolve to private/loopback/metadata IPs."""
    host = (urlparse(url.strip()).hostname or "").lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise SSRFError("Localhost and .local addresses are not permitted for public URL monitoring")
    return _validate(url, _is_forbidden_ip)


def _validate(url: str, forbidden) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise SSRFError("Only http:// and https:// URLs are allowed")
    host = parsed.hostname
    if not host:
        raise SSRFError("URL must include a hostname")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SSRFError(f"Could not resolve hostname '{host}': {exc}") from exc
    if not infos:
        raise SSRFError(f"No DNS records found for '{host}'")
    for info in infos:
        addr = info[4][0]
        if forbidden(addr):
            raise SSRFError(f"Blocked private/reserved IP address ({addr}) for SSRF protection")
    return url.strip()


def probe_public_health(url: str, timeout: float = 6.0) -> tuple[bool, float | None, int | None, str | None]:
    """Perform an SSRF-validated GET health check. Returns (ok, latency_ms, status_code, error)."""
    try:
        safe_url = validate_public_url(url)
    except SSRFError as exc:
        return False, None, None, str(exc)

    t0 = time.perf_counter()
    try:
        r = httpx.get(safe_url, timeout=timeout, follow_redirects=False)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        ok = 200 <= r.status_code < 400
        return ok, ms, r.status_code, None if ok else f"HTTP {r.status_code}"
    except Exception as exc:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return False, ms, None, str(exc)[:200]
