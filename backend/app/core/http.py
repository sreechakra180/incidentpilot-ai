"""TLS verification for outbound HTTP.

Uses the operating-system trust store (truststore) so hosts behind TLS-inspecting proxies or
antivirus work the same way the OS/browser does; verification is never disabled.
"""
from __future__ import annotations

import ssl
from functools import lru_cache


@lru_cache
def tls_verify() -> ssl.SSLContext | bool:
    try:
        import truststore
    except ImportError:  # fall back to certifi bundle used by httpx
        return True
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
