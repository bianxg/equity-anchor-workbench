#!/usr/bin/env python3
"""CLI sync script for scheduled runs (e.g. cron): periodically fetch suppliers/customers/competitors
news & recent SEC earnings summaries into SQLite (data/workbench.db).

Includes non-blocking flock guard against overlapping cron runs and returns non-zero exit
code (1) if any ticker fails so cron monitoring alerts properly.

Usage:
  .venv/bin/python scripts/sync_ecosystem.py --all-watchlist
  .venv/bin/python scripts/sync_ecosystem.py --tickers NVDA,AAPL --force
"""

from __future__ import annotations

import argparse
import asyncio
import fcntl
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.clients.ecosystem_client import EcosystemClient
from backend.clients.edgar_press_client import EdgarPressClient
from backend.clients.market_client import MarketDataClient
from backend.config import get_settings
from backend.proxy_env import apply_proxy_env
from backend.services.ecosystem_service import EcosystemService
from backend.storage.db import WorkbenchDB


@contextmanager
def acquire_sync_lock(lock_path: Path) -> Iterator[bool]:
    """Acquire non-blocking exclusive file lock to prevent overlapping cron executions."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fp = open(lock_path, "w", encoding="utf-8")
    try:
        fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fp.close()
        yield False
        return
    try:
        yield True
    finally:
        try:
            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
        finally:
            fp.close()


async def run_sync(
    tickers: list[str],
    *,
    force: bool,
    no_translate: bool,
    svc: EcosystemService | None = None,
    db: WorkbenchDB | None = None,
) -> int:
    apply_proxy_env()
    owned_clients: list[object] = []
    if svc is None:
        cfg = get_settings()
        db = db or WorkbenchDB(cfg.db_path)
        eco_client = EcosystemClient(cfg)
        edgar_press = EdgarPressClient(cfg)
        market = MarketDataClient(cfg)
        owned_clients = [eco_client, edgar_press, market]
        svc = EcosystemService(cfg, db, eco_client, edgar_press, market)
    else:
        db = db or svc.db

    try:
        if not tickers:
            wl = db.list_watchlist()
            tickers = [w["ticker"] for w in wl]
        if not tickers:
            print("[sync_ecosystem] Watchlist is empty and no --tickers provided. Nothing to sync.")
            return 0

        print(f"[sync_ecosystem] Syncing {len(tickers)} ticker(s): {', '.join(tickers)}")
        failures = 0
        for tk in tickers:
            try:
                res = await svc.sync_ticker_ecosystem(
                    tk,
                    force=force,
                    translate_titles=not no_translate,
                )
                print(
                    f"  - {tk}: related={res['related_count']} inserted={res['inserted']} "
                    f"skipped={res['skipped']} pruned={res['pruned_unstarred']} "
                    f"(retention={res['effective_retention_days']}d)"
                )
            except Exception as exc:
                failures += 1
                print(f"  ! {tk} failed: {exc}", file=sys.stderr)
        return 1 if failures > 0 else 0
    finally:
        for cli in owned_clients:
            aclose = getattr(cli, "aclose", None)
            if callable(aclose):
                await aclose()


def main() -> int:
    ap = argparse.ArgumentParser(description="Periodic ecosystem news & earnings sync CLI")
    ap.add_argument("--all-watchlist", action="store_true", help="Sync all tickers in SQLite watchlist")
    ap.add_argument("--tickers", default="", help="Comma-separated ticker list (e.g. NVDA,AAPL)")
    ap.add_argument("--force", action="store_true", help="Force refresh monthly supply-chain cache")
    ap.add_argument("--no-translate", action="store_true", help="Skip Chinese title translation")
    ap.add_argument("--lock-file", default="", help="Optional lock file path override")
    args = ap.parse_args()

    tks = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    if not tks and not args.all_watchlist:
        ap.print_help()
        return 1

    cfg = get_settings()
    lock_path = Path(args.lock_file) if args.lock_file else (cfg.db_path.parent / ".sync_ecosystem.lock")
    with acquire_sync_lock(lock_path) as acquired:
        if not acquired:
            print(f"[sync_ecosystem] Another sync process holds lock {lock_path}; exiting.", file=sys.stderr)
            return 0
        return asyncio.run(run_sync(tks, force=args.force, no_translate=args.no_translate))


if __name__ == "__main__":
    raise SystemExit(main())
