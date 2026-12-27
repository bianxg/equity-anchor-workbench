"""Loader for bundled offline demo snapshots (zero API key, zero network)."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

DEMO_DIR = Path(__file__).resolve().parent.parent / "data" / "demo_fixtures"
_TICKER_RE = re.compile(r"^[A-Z0-9.\-]{1,16}$")


def list_demo_tickers() -> list[str]:
    """Return sorted list of tickers with bundled offline demo JSON snapshots."""
    if not DEMO_DIR.is_dir():
        return []
    tickers: list[str] = []
    for p in DEMO_DIR.glob("*.json"):
        sym = p.stem.upper()
        if _TICKER_RE.match(sym):
            tickers.append(sym)
    return sorted(tickers)


@lru_cache(maxsize=16)
def _load_cached(ticker: str) -> dict[str, Any] | None:
    path = DEMO_DIR / f"{ticker}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def load_demo_fixture(ticker: str) -> dict[str, Any] | None:
    """Load a sanitized offline demo fixture by ticker symbol, if available."""
    sym = ticker.strip().upper()
    if not _TICKER_RE.match(sym):
        return None
    data = _load_cached(sym)
    # Return shallow copy of top-level dict to avoid accidental mutation across requests.
    return dict(data) if data is not None else None
