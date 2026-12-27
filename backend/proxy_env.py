"""Proxy environment normalization adapted from invest_cursor/scripts/proxy_env.py.

Inherits HTTP_PROXY / HTTPS_PROXY / http_proxy / https_proxy from the process
environment without hardcoding addresses. Ensures uppercase variants are set
for libraries like yfinance / urllib / requests.
"""

from __future__ import annotations

import os


def _first_env(*keys: str) -> str | None:
    for key in keys:
        val = os.environ.get(key)
        if val and val.strip():
            return val.strip()
    return None


def apply_proxy_env() -> dict[str, str]:
    """Normalize HTTP_PROXY/HTTPS_PROXY and return a proxies mapping (possibly empty)."""
    http_proxy = _first_env("HTTP_PROXY", "http_proxy")
    https_proxy = _first_env("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")
    if not (http_proxy or https_proxy):
        return {}
    if http_proxy:
        os.environ.setdefault("HTTP_PROXY", http_proxy)
    if https_proxy:
        os.environ.setdefault("HTTPS_PROXY", https_proxy)
    return {
        "http": http_proxy or https_proxy or "",
        "https": https_proxy or http_proxy or "",
    }


def httpx_proxy_url() -> str | None:
    """Return a single proxy URL for httpx.AsyncClient when configured."""
    return _first_env("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")


def proxy_in_use() -> bool:
    return bool(apply_proxy_env())
