"""SQLite persistence & tiered cache manager (L1 fundamental, L2 daily/spot, user data, audit runs)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.models import (
    AINoteRecord,
    EarningsCardPayload,
    EarningsCardRecord,
    EcosystemItemRecord,
    EcosystemMapPayload,
    SOTPModelPayload,
    utc_now_iso,
)


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _is_fresh(expires_at: str | None) -> bool:
    exp = _parse_iso(expires_at)
    if exp is None:
        return False
    return datetime.now(timezone.utc) < exp


def make_params_hash(params: dict[str, Any] | None) -> str:
    """Deterministic short hash for L1 parameter-isolated caching."""
    if not params:
        return "default"
    canonical = json.dumps(params, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS actor_cache (
    ticker TEXT NOT NULL,
    actor_kind TEXT NOT NULL,
    params_hash TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    latest_filing_date TEXT,
    cik TEXT,
    apify_run_id TEXT,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    PRIMARY KEY (ticker, actor_kind, params_hash)
);

CREATE TABLE IF NOT EXISTS market_cache (
    ticker TEXT NOT NULL,
    data_kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    source TEXT,
    as_of TEXT,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    PRIMARY KEY (ticker, data_kind)
);

CREATE TABLE IF NOT EXISTS watchlist (
    ticker TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    added_at TEXT NOT NULL,
    last_viewed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS peer_groups (
    ticker TEXT PRIMARY KEY,
    peers_json TEXT NOT NULL DEFAULT '[]',
    ecosystem_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sotp_models (
    ticker TEXT PRIMARY KEY,
    segments_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    template_type TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    prompt_snapshot TEXT NOT NULL DEFAULT '',
    ai_response_md TEXT NOT NULL,
    structured_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_notes_ticker_created ON ai_notes(ticker, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    action TEXT NOT NULL,
    cache_layer TEXT NOT NULL DEFAULT '',
    cache_hit INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_runs_ticker_created ON audit_runs(ticker, created_at DESC);

CREATE TABLE IF NOT EXISTS earnings_drafts (
    ticker TEXT NOT NULL,
    accession TEXT NOT NULL,
    filing_date TEXT NOT NULL,
    form TEXT NOT NULL,
    period_end TEXT,
    fiscal_label TEXT,
    release_url TEXT,
    press_text TEXT NOT NULL,
    extracted_json TEXT NOT NULL DEFAULT '{}',
    surprise_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (ticker, accession)
);
CREATE INDEX IF NOT EXISTS idx_earnings_drafts_ticker_date ON earnings_drafts(ticker, filing_date DESC);

CREATE TABLE IF NOT EXISTS earnings_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    fiscal_quarter TEXT NOT NULL,
    period_end TEXT,
    report_date TEXT,
    overall_verdict TEXT NOT NULL DEFAULT 'mixed',
    card_json TEXT,
    raw_markdown TEXT NOT NULL,
    prompt_snapshot TEXT NOT NULL DEFAULT '',
    source_accession TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_earnings_cards_ticker ON earnings_cards(ticker, period_end DESC, id DESC);

CREATE TABLE IF NOT EXISTS ecosystem_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    root_ticker TEXT NOT NULL,
    related_ticker TEXT NOT NULL,
    relation TEXT NOT NULL,
    item_type TEXT NOT NULL,
    dedup_key TEXT NOT NULL,
    title TEXT NOT NULL,
    title_zh TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    is_starred INTEGER NOT NULL DEFAULT 0,
    is_deleted INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT,
    extra_json TEXT NOT NULL DEFAULT '{}',
    fetched_at TEXT NOT NULL,
    UNIQUE(root_ticker, dedup_key)
);
CREATE INDEX IF NOT EXISTS idx_eco_items_root_pub ON ecosystem_items(root_ticker, is_deleted, is_starred DESC, published_at DESC);

CREATE TABLE IF NOT EXISTS schema_meta (
    version INTEGER PRIMARY KEY,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS industry_monthly_cache (
    group_key TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


class WorkbenchDB:
    """Thread-safe SQLite wrapper using WAL mode for local FastAPI workbench."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=15000;")
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.executescript(SCHEMA_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO schema_meta (version, updated_at) VALUES (?, ?)",
                (2, utc_now_iso()),
            )

    # ------------------------------------------------------------------
    # L1 Fundamental Actor Cache (Forensic & Valuation)
    # ------------------------------------------------------------------

    def get_actor_cache(
        self,
        ticker: str,
        actor_kind: str,
        params_hash: str = "default",
    ) -> dict[str, Any] | None:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT ticker, actor_kind, params_hash, payload_json, latest_filing_date,
                       cik, apify_run_id, fetched_at, expires_at
                FROM actor_cache
                WHERE ticker = ? AND actor_kind = ? AND params_hash = ?
                """,
                (sym, actor_kind, params_hash),
            ).fetchone()
        if not row:
            return None
        return {
            "ticker": row["ticker"],
            "actor_kind": row["actor_kind"],
            "params_hash": row["params_hash"],
            "payload": json.loads(row["payload_json"]),
            "latest_filing_date": row["latest_filing_date"],
            "cik": row["cik"],
            "apify_run_id": row["apify_run_id"],
            "fetched_at": row["fetched_at"],
            "expires_at": row["expires_at"],
            "is_fresh": _is_fresh(row["expires_at"]),
        }

    def get_latest_actor_cache(self, ticker: str, actor_kind: str) -> dict[str, Any] | None:
        """Return the most recently fetched actor_cache row for `(ticker, actor_kind)` regardless of params_hash."""
        sym = ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT ticker, actor_kind, params_hash, payload_json, latest_filing_date,
                       cik, apify_run_id, fetched_at, expires_at
                FROM actor_cache
                WHERE ticker = ? AND actor_kind = ?
                ORDER BY fetched_at DESC
                LIMIT 1
                """,
                (sym, actor_kind),
            ).fetchone()
        if not row:
            return None
        return {
            "ticker": row["ticker"],
            "actor_kind": row["actor_kind"],
            "params_hash": row["params_hash"],
            "payload": json.loads(row["payload_json"]),
            "latest_filing_date": row["latest_filing_date"],
            "cik": row["cik"],
            "apify_run_id": row["apify_run_id"],
            "fetched_at": row["fetched_at"],
            "expires_at": row["expires_at"],
            "is_fresh": _is_fresh(row["expires_at"]),
        }

    def list_actor_caches(self, ticker: str) -> list[dict[str, Any]]:
        """List metadata for all cached L1 entries (forensic + all valuation parameter variants) for a ticker."""
        sym = ticker.strip().upper()
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT actor_kind, params_hash, latest_filing_date, cik, apify_run_id, fetched_at, expires_at
                FROM actor_cache
                WHERE ticker = ?
                ORDER BY actor_kind ASC, fetched_at DESC
                """,
                (sym,),
            ).fetchall()
        return [
            {
                "actor_kind": r["actor_kind"],
                "params_hash": r["params_hash"],
                "is_fresh": _is_fresh(r["expires_at"]),
                "latest_filing_date": r["latest_filing_date"],
                "cik": r["cik"],
                "apify_run_id": r["apify_run_id"],
                "fetched_at": r["fetched_at"],
                "expires_at": r["expires_at"],
            }
            for r in rows
        ]

    def set_actor_cache(
        self,
        ticker: str,
        actor_kind: str,
        payload: dict[str, Any],
        *,
        params_hash: str = "default",
        ttl_days: int = 7,
        latest_filing_date: str | None = None,
        cik: str | None = None,
        apify_run_id: str | None = None,
    ) -> tuple[str, str]:
        sym = ticker.strip().upper()
        now = datetime.now(timezone.utc).replace(microsecond=0)
        fetched_at = now.isoformat().replace("+00:00", "Z")
        expires_at = (now + timedelta(days=ttl_days)).isoformat().replace("+00:00", "Z")
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO actor_cache
                    (ticker, actor_kind, params_hash, payload_json, latest_filing_date,
                     cik, apify_run_id, fetched_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, actor_kind, params_hash) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    latest_filing_date = excluded.latest_filing_date,
                    cik = excluded.cik,
                    apify_run_id = excluded.apify_run_id,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (
                    sym,
                    actor_kind,
                    params_hash,
                    json.dumps(payload, ensure_ascii=False),
                    latest_filing_date,
                    cik,
                    apify_run_id,
                    fetched_at,
                    expires_at,
                ),
            )
        return fetched_at, expires_at

    def extend_actor_cache_ttl(
        self,
        ticker: str,
        actor_kind: str,
        *,
        params_hash: str = "default",
        ttl_days: int = 7,
    ) -> str:
        """Renew L1 TTL when SEC submissions confirm no new 10-K/10-Q/20-F has been filed."""
        sym = ticker.strip().upper()
        now = datetime.now(timezone.utc).replace(microsecond=0)
        expires_at = (now + timedelta(days=ttl_days)).isoformat().replace("+00:00", "Z")
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE actor_cache SET expires_at = ?
                WHERE ticker = ? AND actor_kind = ? AND params_hash = ?
                """,
                (expires_at, sym, actor_kind, params_hash),
            )
        return expires_at

    # ------------------------------------------------------------------
    # L2 Market Cache (Spot / Consensus / Peer Quotes)
    # ------------------------------------------------------------------

    def get_market_cache(self, ticker: str, data_kind: str) -> dict[str, Any] | None:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT ticker, data_kind, payload_json, source, as_of, fetched_at, expires_at
                FROM market_cache
                WHERE ticker = ? AND data_kind = ?
                """,
                (sym, data_kind),
            ).fetchone()
        if not row:
            return None
        return {
            "ticker": row["ticker"],
            "data_kind": row["data_kind"],
            "payload": json.loads(row["payload_json"]),
            "source": row["source"],
            "as_of": row["as_of"],
            "fetched_at": row["fetched_at"],
            "expires_at": row["expires_at"],
            "is_fresh": _is_fresh(row["expires_at"]),
        }

    def set_market_cache(
        self,
        ticker: str,
        data_kind: str,
        payload: dict[str, Any],
        *,
        ttl_minutes: int,
        source: str | None = None,
        as_of: str | None = None,
    ) -> tuple[str, str]:
        sym = ticker.strip().upper()
        now = datetime.now(timezone.utc).replace(microsecond=0)
        fetched_at = now.isoformat().replace("+00:00", "Z")
        expires_at = (now + timedelta(minutes=ttl_minutes)).isoformat().replace("+00:00", "Z")
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO market_cache
                    (ticker, data_kind, payload_json, source, as_of, fetched_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, data_kind) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    source = excluded.source,
                    as_of = excluded.as_of,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (
                    sym,
                    data_kind,
                    json.dumps(payload, ensure_ascii=False),
                    source,
                    as_of,
                    fetched_at,
                    expires_at,
                ),
            )
        return fetched_at, expires_at

    # ------------------------------------------------------------------
    # Watchlist
    # ------------------------------------------------------------------

    def list_watchlist(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT ticker, name, tags_json, added_at, last_viewed_at FROM watchlist ORDER BY last_viewed_at DESC"
            ).fetchall()
        return [
            {
                "ticker": r["ticker"],
                "name": r["name"],
                "tags": json.loads(r["tags_json"] or "[]"),
                "added_at": r["added_at"],
                "last_viewed_at": r["last_viewed_at"],
            }
            for r in rows
        ]

    def upsert_watchlist(self, ticker: str, name: str = "", tags: list[str] | None = None) -> None:
        sym = ticker.strip().upper()
        now = utc_now_iso()
        tags_json = json.dumps(tags or [], ensure_ascii=False)
        with self._conn() as conn:
            existing = conn.execute(
                "SELECT name, tags_json FROM watchlist WHERE ticker = ?", (sym,)
            ).fetchone()
            if existing:
                final_name = name or existing["name"]
                final_tags = tags_json if tags is not None else existing["tags_json"]
                conn.execute(
                    "UPDATE watchlist SET name = ?, tags_json = ?, last_viewed_at = ? WHERE ticker = ?",
                    (final_name, final_tags, now, sym),
                )
            else:
                conn.execute(
                    "INSERT INTO watchlist (ticker, name, tags_json, added_at, last_viewed_at) VALUES (?, ?, ?, ?, ?)",
                    (sym, name, tags_json, now, now),
                )

    def remove_watchlist(self, ticker: str) -> bool:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE ticker = ?", (sym,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Peer Groups & SOTP Models
    # ------------------------------------------------------------------

    def get_custom_peers(self, ticker: str) -> list[str] | None:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT peers_json FROM peer_groups WHERE ticker = ?", (sym,)
            ).fetchone()
        if not row:
            return None
        peers = json.loads(row["peers_json"] or "[]")
        return peers if isinstance(peers, list) and peers else None

    def set_custom_peers(self, ticker: str, peers: list[str]) -> None:
        sym = ticker.strip().upper()
        now = utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO peer_groups (ticker, peers_json, ecosystem_json, updated_at)
                VALUES (?, ?, '{}', ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    peers_json = excluded.peers_json,
                    updated_at = excluded.updated_at
                """,
                (sym, json.dumps(peers, ensure_ascii=False), now),
            )

    def get_sotp_model(self, ticker: str) -> SOTPModelPayload | None:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT segments_json, notes FROM sotp_models WHERE ticker = ?", (sym,)
            ).fetchone()
        if not row:
            return None
        segments = json.loads(row["segments_json"] or "[]")
        return SOTPModelPayload(segments=segments, notes=row["notes"] or "")

    def set_sotp_model(self, ticker: str, payload: SOTPModelPayload) -> None:
        sym = ticker.strip().upper()
        now = utc_now_iso()
        segs = [s.model_dump() for s in payload.segments]
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO sotp_models (ticker, segments_json, notes, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    segments_json = excluded.segments_json,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (sym, json.dumps(segs, ensure_ascii=False), payload.notes, now),
            )

    # ------------------------------------------------------------------
    # AI Notes Archive (Manual Paste Back)
    # ------------------------------------------------------------------

    def add_ai_note(
        self,
        ticker: str,
        *,
        template_type: str,
        title: str,
        prompt_snapshot: str,
        ai_response_md: str,
        structured_json: dict[str, Any] | None = None,
    ) -> AINoteRecord:
        sym = ticker.strip().upper()
        now = utc_now_iso()
        struct_str = json.dumps(structured_json, ensure_ascii=False) if structured_json is not None else None
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO ai_notes
                    (ticker, template_type, title, prompt_snapshot, ai_response_md, structured_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sym, template_type, title, prompt_snapshot, ai_response_md, struct_str, now),
            )
            note_id = int(cur.lastrowid)
        return AINoteRecord(
            id=note_id,
            ticker=sym,
            template_type=template_type,
            title=title,
            prompt_snapshot=prompt_snapshot,
            ai_response_md=ai_response_md,
            structured_json=structured_json,
            created_at=now,
        )

    def list_ai_notes(self, ticker: str, limit: int = 30) -> list[AINoteRecord]:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, ticker, template_type, title, prompt_snapshot, ai_response_md, structured_json, created_at
                FROM ai_notes
                WHERE ticker = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (sym, limit),
            ).fetchall()
        out: list[AINoteRecord] = []
        for r in rows:
            out.append(
                AINoteRecord(
                    id=r["id"],
                    ticker=r["ticker"],
                    template_type=r["template_type"],
                    title=r["title"],
                    prompt_snapshot=r["prompt_snapshot"],
                    ai_response_md=r["ai_response_md"],
                    structured_json=json.loads(r["structured_json"]) if r["structured_json"] else None,
                    created_at=r["created_at"],
                )
            )
        return out

    def delete_ai_note(self, note_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM ai_notes WHERE id = ?", (note_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Audit Runs & Stats
    # ------------------------------------------------------------------

    def record_audit_run(
        self,
        ticker: str,
        action: str,
        *,
        cache_layer: str = "",
        cache_hit: bool = False,
        duration_ms: int = 0,
        status: str = "ok",
        detail: dict[str, Any] | None = None,
    ) -> None:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO audit_runs
                    (ticker, action, cache_layer, cache_hit, duration_ms, status, detail_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sym,
                    action,
                    cache_layer,
                    1 if cache_hit else 0,
                    duration_ms,
                    status,
                    json.dumps(detail or {}, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )

    def list_audit_runs(self, ticker: str, limit: int = 40) -> list[dict[str, Any]]:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, ticker, action, cache_layer, cache_hit, duration_ms, status, detail_json, created_at
                FROM audit_runs
                WHERE ticker = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (sym, limit),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "ticker": r["ticker"],
                "action": r["action"],
                "cache_layer": r["cache_layer"],
                "cache_hit": bool(r["cache_hit"]),
                "duration_ms": r["duration_ms"],
                "status": r["status"],
                "detail": json.loads(r["detail_json"] or "{}"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def cache_stats(self) -> dict[str, int]:
        with self._conn() as conn:
            l1_count = conn.execute("SELECT COUNT(*) FROM actor_cache").fetchone()[0]
            l2_count = conn.execute("SELECT COUNT(*) FROM market_cache").fetchone()[0]
            wl_count = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
            note_count = conn.execute("SELECT COUNT(*) FROM ai_notes").fetchone()[0]
            card_count = conn.execute("SELECT COUNT(*) FROM earnings_cards").fetchone()[0]
            eco_count = conn.execute("SELECT COUNT(*) FROM ecosystem_items WHERE is_deleted = 0").fetchone()[0]
        return {
            "l1_actor_entries": l1_count,
            "l2_market_entries": l2_count,
            "watchlist_count": wl_count,
            "ai_notes_count": note_count,
            "earnings_cards_count": card_count,
            "ecosystem_items_count": eco_count,
        }

    # ------------------------------------------------------------------
    # Phase 2: Ecosystem Map (stored in peer_groups.ecosystem_json)
    # ------------------------------------------------------------------

    def get_custom_ecosystem_map(self, ticker: str) -> EcosystemMapPayload | None:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT ecosystem_json FROM peer_groups WHERE ticker = ?", (sym,)
            ).fetchone()
        if not row or not row["ecosystem_json"]:
            return None
        try:
            raw = json.loads(row["ecosystem_json"])
        except ValueError:
            return None
        if not isinstance(raw, dict) or not any(
            raw.get(k) for k in ("suppliers", "customers", "competitors", "taiwan_supply_codes")
        ):
            return None
        return EcosystemMapPayload(
            suppliers=raw.get("suppliers") or [],
            customers=raw.get("customers") or [],
            competitors=raw.get("competitors") or [],
            taiwan_supply_codes=raw.get("taiwan_supply_codes") or [],
            source="user_custom",
        )

    def set_custom_ecosystem_map(self, ticker: str, payload: EcosystemMapPayload) -> None:
        sym = ticker.strip().upper()
        now = utc_now_iso()
        eco_json = json.dumps(
            {
                "suppliers": payload.suppliers,
                "customers": payload.customers,
                "competitors": payload.competitors,
                "taiwan_supply_codes": payload.taiwan_supply_codes,
            },
            ensure_ascii=False,
        )
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO peer_groups (ticker, peers_json, ecosystem_json, updated_at)
                VALUES (?, '[]', ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    ecosystem_json = excluded.ecosystem_json,
                    updated_at = excluded.updated_at
                """,
                (sym, eco_json, now),
            )

    # ------------------------------------------------------------------
    # Phase 2: Earnings Drafts & Structured Comparison Cards
    # ------------------------------------------------------------------

    def upsert_earnings_draft(
        self,
        ticker: str,
        *,
        accession: str,
        filing_date: str,
        form: str,
        period_end: str | None,
        fiscal_label: str | None,
        release_url: str | None,
        press_text: str,
        extracted: dict[str, Any],
        surprises: list[dict[str, Any]],
    ) -> str:
        sym = ticker.strip().upper()
        now = utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO earnings_drafts
                    (ticker, accession, filing_date, form, period_end, fiscal_label,
                     release_url, press_text, extracted_json, surprise_json, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, accession) DO UPDATE SET
                    filing_date = excluded.filing_date,
                    form = excluded.form,
                    period_end = excluded.period_end,
                    fiscal_label = excluded.fiscal_label,
                    release_url = excluded.release_url,
                    press_text = excluded.press_text,
                    extracted_json = excluded.extracted_json,
                    surprise_json = excluded.surprise_json,
                    fetched_at = excluded.fetched_at
                """,
                (
                    sym,
                    accession,
                    filing_date,
                    form,
                    period_end,
                    fiscal_label,
                    release_url,
                    press_text,
                    json.dumps(extracted, ensure_ascii=False),
                    json.dumps(surprises, ensure_ascii=False),
                    now,
                ),
            )
        return now

    def get_latest_earnings_draft(self, ticker: str) -> dict[str, Any] | None:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT * FROM earnings_drafts
                WHERE ticker = ?
                ORDER BY filing_date DESC, fetched_at DESC
                LIMIT 1
                """,
                (sym,),
            ).fetchone()
        if not row:
            return None
        return {
            "ticker": row["ticker"],
            "accession": row["accession"],
            "filing_date": row["filing_date"],
            "form": row["form"],
            "period_end": row["period_end"],
            "fiscal_label": row["fiscal_label"],
            "release_url": row["release_url"],
            "press_text": row["press_text"],
            "extracted": json.loads(row["extracted_json"] or "{}"),
            "surprises": json.loads(row["surprise_json"] or "[]"),
            "fetched_at": row["fetched_at"],
        }

    def add_earnings_card(
        self,
        ticker: str,
        *,
        fiscal_quarter: str,
        period_end: str | None,
        report_date: str | None,
        overall_verdict: str,
        card: EarningsCardPayload | None,
        raw_markdown: str,
        prompt_snapshot: str = "",
        source_accession: str | None = None,
    ) -> EarningsCardRecord:
        sym = ticker.strip().upper()
        now = utc_now_iso()
        card_json = json.dumps(card.model_dump(), ensure_ascii=False) if card is not None else None
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO earnings_cards
                    (ticker, fiscal_quarter, period_end, report_date, overall_verdict,
                     card_json, raw_markdown, prompt_snapshot, source_accession, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sym,
                    fiscal_quarter,
                    period_end,
                    report_date,
                    overall_verdict,
                    card_json,
                    raw_markdown,
                    prompt_snapshot,
                    source_accession,
                    now,
                ),
            )
            cid = int(cur.lastrowid)
        return EarningsCardRecord(
            id=cid,
            ticker=sym,
            fiscal_quarter=fiscal_quarter,
            period_end=period_end,
            report_date=report_date,
            overall_verdict=overall_verdict,
            card=card,
            raw_markdown=raw_markdown,
            prompt_snapshot=prompt_snapshot,
            source_accession=source_accession,
            created_at=now,
        )

    def list_earnings_cards(self, ticker: str, limit: int = 20) -> list[EarningsCardRecord]:
        sym = ticker.strip().upper()
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM earnings_cards
                WHERE ticker = ?
                ORDER BY COALESCE(period_end, report_date, created_at) DESC, id DESC
                LIMIT ?
                """,
                (sym, limit),
            ).fetchall()
        out: list[EarningsCardRecord] = []
        for r in rows:
            parsed_card = None
            if r["card_json"]:
                try:
                    parsed_card = EarningsCardPayload(**json.loads(r["card_json"]))
                except Exception:
                    parsed_card = None
            out.append(
                EarningsCardRecord(
                    id=r["id"],
                    ticker=r["ticker"],
                    fiscal_quarter=r["fiscal_quarter"],
                    period_end=r["period_end"],
                    report_date=r["report_date"],
                    overall_verdict=r["overall_verdict"],
                    card=parsed_card,
                    raw_markdown=r["raw_markdown"],
                    prompt_snapshot=r["prompt_snapshot"] or "",
                    source_accession=r["source_accession"],
                    created_at=r["created_at"],
                )
            )
        return out

    def delete_earnings_card(self, card_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM earnings_cards WHERE id = ?", (card_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Phase 2: L3 Ecosystem Items (Dedup, Star, Soft-Delete, 7d/15d Adaptive Prune)
    # ------------------------------------------------------------------

    def upsert_ecosystem_items(
        self,
        root_ticker: str,
        items: list[dict[str, Any]],
    ) -> tuple[int, int]:
        """Insert new items while preserving existing stars, translations, and soft-deletes.

        Returns `(inserted_count, skipped_existing_count)`.
        """
        sym = root_ticker.strip().upper()
        now = utc_now_iso()
        inserted = 0
        skipped = 0
        with self._conn() as conn:
            for it in items:
                dedup_key = str(it.get("dedup_key") or it.get("url") or "").strip()
                if not dedup_key:
                    continue
                existing = conn.execute(
                    "SELECT id, is_deleted, title_zh, summary FROM ecosystem_items WHERE root_ticker = ? AND dedup_key = ?",
                    (sym, dedup_key),
                ).fetchone()
                if existing:
                    # Never resurrect soft-deleted items!
                    if existing["is_deleted"]:
                        skipped += 1
                        continue
                    # Backfill Chinese title or summary if previously missing
                    new_zh = it.get("title_zh") or existing["title_zh"] or ""
                    new_sum = it.get("summary") or existing["summary"] or ""
                    if new_zh != existing["title_zh"] or new_sum != existing["summary"]:
                        conn.execute(
                            "UPDATE ecosystem_items SET title_zh = ?, summary = ? WHERE id = ?",
                            (new_zh, new_sum, existing["id"]),
                        )
                    skipped += 1
                    continue
                conn.execute(
                    """
                    INSERT INTO ecosystem_items
                        (root_ticker, related_ticker, relation, item_type, dedup_key,
                         title, title_zh, summary, url, source, published_at,
                         is_starred, is_deleted, extra_json, fetched_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                    """,
                    (
                        sym,
                        str(it.get("related_ticker") or "").upper(),
                        str(it.get("relation") or "competitor"),
                        str(it.get("item_type") or "news"),
                        dedup_key,
                        str(it.get("title") or ""),
                        str(it.get("title_zh") or ""),
                        str(it.get("summary") or ""),
                        str(it.get("url") or ""),
                        str(it.get("source") or ""),
                        str(it.get("published_at") or now),
                        json.dumps(it.get("extra") or {}, ensure_ascii=False),
                        now,
                    ),
                )
                inserted += 1
        return inserted, skipped

    def prune_ecosystem_items(
        self,
        root_ticker: str,
        *,
        normal_keep_days: int = 15,
        dense_keep_days: int = 7,
        dense_threshold: int = 40,
    ) -> dict[str, int]:
        """Adaptive TTL pruning:
        - Starred (`is_starred = 1`) items are NEVER pruned.
        - Unstarred items older than `normal_keep_days` (default 15d) are always pruned.
        - If unstarred active count > `dense_threshold` (default 40), tighten cutoff to `dense_keep_days` (default 7d).
        - Soft-deleted tombstones older than 20 days are purged.
        """
        sym = root_ticker.strip().upper()
        now = datetime.now(timezone.utc)
        cutoff_normal = (now - timedelta(days=normal_keep_days)).isoformat().replace("+00:00", "Z")
        cutoff_dense = (now - timedelta(days=dense_keep_days)).isoformat().replace("+00:00", "Z")
        cutoff_tombstone = (now - timedelta(days=max(normal_keep_days + 5, 20))).isoformat().replace("+00:00", "Z")

        with self._conn() as conn:
            # 1. Purge old unstarred items beyond normal window (15d)
            c1 = conn.execute(
                """
                DELETE FROM ecosystem_items
                WHERE root_ticker = ? AND is_starred = 0 AND is_deleted = 0
                  AND published_at < ?
                """,
                (sym, cutoff_normal),
            ).rowcount

            # 2. Check remaining unstarred count; if dense (> threshold), tighten to 7d
            remaining = conn.execute(
                """
                SELECT COUNT(*) FROM ecosystem_items
                WHERE root_ticker = ? AND is_starred = 0 AND is_deleted = 0
                """,
                (sym,),
            ).fetchone()[0]

            c2 = 0
            effective_days = normal_keep_days
            if remaining > dense_threshold:
                effective_days = dense_keep_days
                c2 = conn.execute(
                    """
                    DELETE FROM ecosystem_items
                    WHERE root_ticker = ? AND is_starred = 0 AND is_deleted = 0
                      AND published_at < ?
                    """,
                    (sym, cutoff_dense),
                ).rowcount

            # 3. Clean up expired soft-delete tombstones
            c3 = conn.execute(
                """
                DELETE FROM ecosystem_items
                WHERE root_ticker = ? AND is_deleted = 1
                  AND COALESCE(deleted_at, fetched_at) < ?
                """,
                (sym, cutoff_tombstone),
            ).rowcount

        return {
            "pruned_unstarred": int(c1 + c2),
            "purged_tombstones": int(c3),
            "effective_retention_days": effective_days,
        }

    def list_ecosystem_items(
        self,
        root_ticker: str,
        *,
        relation: str | None = None,
        item_type: str | None = None,
        source_filter: str | None = None,
        starred_only: bool = False,
        limit: int = 25,
    ) -> list[EcosystemItemRecord]:
        sym = root_ticker.strip().upper()
        clauses = ["root_ticker = ?", "is_deleted = 0"]
        params: list[Any] = [sym]
        if relation and relation != "all":
            clauses.append("relation = ?")
            params.append(relation)
        if item_type and item_type != "all":
            clauses.append("item_type = ?")
            params.append(item_type)
        if source_filter == "sa":
            clauses.append("source LIKE 'Seeking Alpha%'")
        if starred_only:
            clauses.append("is_starred = 1")
        params.append(limit)
        sql = f"""
            SELECT * FROM ecosystem_items
            WHERE {' AND '.join(clauses)}
            ORDER BY
                is_starred DESC,
                CASE WHEN relation = 'self' THEN 0 ELSE 1 END ASC,
                CASE
                    WHEN item_type = 'earnings_filing' THEN 0
                    WHEN source LIKE 'Seeking Alpha%' THEN 1
                    ELSE 2
                END ASC,
                published_at DESC,
                id DESC
            LIMIT ?
        """
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            EcosystemItemRecord(
                id=r["id"],
                root_ticker=r["root_ticker"],
                related_ticker=r["related_ticker"],
                relation=r["relation"],
                item_type=r["item_type"],
                title=r["title"],
                title_zh=r["title_zh"] or "",
                summary=r["summary"] or "",
                url=r["url"] or "",
                source=r["source"] or "",
                published_at=r["published_at"] or "",
                is_starred=bool(r["is_starred"]),
                extra=json.loads(r["extra_json"] or "{}"),
                fetched_at=r["fetched_at"] or "",
            )
            for r in rows
        ]

    def get_ecosystem_existing_keys(self, root_ticker: str) -> set[str]:
        sym = root_ticker.strip().upper()
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT dedup_key FROM ecosystem_items WHERE root_ticker = ?",
                (sym,),
            ).fetchall()
        return {str(r["dedup_key"]) for r in rows}

    def get_ecosystem_stats(self, root_ticker: str) -> dict[str, int]:
        """Single-query SQL aggregation for accurate counts without loading full rows."""
        sym = root_ticker.strip().upper()
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_active,
                    SUM(CASE WHEN is_starred = 1 THEN 1 ELSE 0 END) AS starred_count,
                    SUM(CASE WHEN is_starred = 0 THEN 1 ELSE 0 END) AS unstarred_count,
                    SUM(CASE WHEN item_type = 'earnings_filing' THEN 1 ELSE 0 END) AS earnings_count,
                    SUM(CASE WHEN relation = 'self' THEN 1 ELSE 0 END) AS self_count,
                    SUM(CASE WHEN source LIKE 'Seeking Alpha%' THEN 1 ELSE 0 END) AS sa_count
                FROM ecosystem_items
                WHERE root_ticker = ? AND is_deleted = 0
                """,
                (sym,),
            ).fetchone()
        return {
            "total_active": int(row["total_active"] or 0),
            "starred_count": int(row["starred_count"] or 0),
            "unstarred_count": int(row["unstarred_count"] or 0),
            "earnings_count": int(row["earnings_count"] or 0),
            "self_count": int(row["self_count"] or 0),
            "sa_count": int(row["sa_count"] or 0),
        }

    def set_ecosystem_item_starred(self, item_id: int, starred: bool) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE ecosystem_items SET is_starred = ? WHERE id = ? AND is_deleted = 0",
                (1 if starred else 0, item_id),
            )
            return cur.rowcount > 0

    def soft_delete_ecosystem_item(self, item_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE ecosystem_items SET is_deleted = 1, is_starred = 0, deleted_at = ? WHERE id = ?",
                (utc_now_iso(), item_id),
            )
            return cur.rowcount > 0

    def get_industry_monthly_cache(self, group_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT payload_json, fetched_at, expires_at FROM industry_monthly_cache WHERE group_key = ?",
                (group_key,),
            ).fetchone()
        if not row:
            return None
        return {
            "payload": json.loads(row["payload_json"]),
            "fetched_at": row["fetched_at"],
            "expires_at": row["expires_at"],
            "is_fresh": _is_fresh(row["expires_at"]),
        }

    def set_industry_monthly_cache(self, group_key: str, payload: Any, *, ttl_days: int = 7) -> None:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        fetched_at = now.isoformat().replace("+00:00", "Z")
        expires_at = (now + timedelta(days=ttl_days)).isoformat().replace("+00:00", "Z")
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO industry_monthly_cache (group_key, payload_json, fetched_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(group_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (group_key, json.dumps(payload, ensure_ascii=False), fetched_at, expires_at),
            )
