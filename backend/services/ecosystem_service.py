"""Ecosystem Radar Service: Suppliers, Customers, Competitors News & Recent Earnings Summaries.

Features:
- Editable per-ticker ecosystem map (custom SQLite > preset catalog > peers fallback)
- Multi-source incremental news sync (Finnhub News + Seeking Alpha RSS + yfinance fallback)
- Recent 45-day SEC 8-K / 6-K earnings release + EPS surprise highlights for related companies
- Incremental Chinese headline translation (only brand-new items, graceful fallback)
- Starred items preserved forever; soft-deleted items never resurrected; unstarred items
  adaptively pruned (7 days if > 40 items, else 15 days)
- Optional Taiwan semiconductor/AI supply-chain monthly revenue table (7-day cached)
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from backend.clients.ecosystem_client import EcosystemClient
from backend.clients.edgar_press_client import EdgarPressClient
from backend.clients.market_client import MarketDataClient
from backend.config import Settings
from backend.models import (
    EcosystemMapPayload,
    EcosystemOverviewResponse,
    TaiwanMonthlyRow,
    utc_now_iso,
)
from backend.storage.db import WorkbenchDB

logger = logging.getLogger(__name__)


class EcosystemService:
    """Orchestrates supply-chain & competitor news/earnings monitoring and retention."""

    def __init__(
        self,
        settings: Settings,
        db: WorkbenchDB,
        ecosystem_client: EcosystemClient,
        edgar_press: EdgarPressClient,
        market_client: MarketDataClient,
    ) -> None:
        self.settings = settings
        self.db = db
        self.eco_client = ecosystem_client
        self.edgar_press = edgar_press
        self.market = market_client

    async def resolve_ecosystem_map(self, ticker: str) -> EcosystemMapPayload:
        sym = ticker.strip().upper()
        custom = self.db.get_custom_ecosystem_map(sym)
        if custom is not None:
            return custom
        custom_peers = self.db.get_custom_peers(sym)
        if not custom_peers:
            custom_peers, _ = await self.market.discover_peers(sym)
        return self.eco_client.get_default_ecosystem_map(sym, fallback_peers=custom_peers)

    async def _load_taiwan_supply(self, codes: list[str], *, force: bool = False) -> list[TaiwanMonthlyRow]:
        if not codes:
            return []
        key = "tw:" + ",".join(sorted(codes))
        cached = self.db.get_industry_monthly_cache(key)
        if cached and cached["is_fresh"] and not force:
            return [TaiwanMonthlyRow(**r) for r in cached["payload"] if isinstance(r, dict)]
        rows = await self.eco_client.fetch_taiwan_monthly_supply(codes)
        if rows:
            self.db.set_industry_monthly_cache(key, [r.model_dump() for r in rows], ttl_days=7)
            return rows
        if cached:
            return [TaiwanMonthlyRow(**r) for r in cached["payload"] if isinstance(r, dict)]
        return []

    async def sync_ticker_ecosystem(
        self,
        ticker: str,
        *,
        force: bool = False,
        include_earnings: bool = True,
        translate_titles: bool = True,
    ) -> dict[str, Any]:
        sym = ticker.strip().upper()
        eco_map = await self.resolve_ecosystem_map(sym)

        # Build deduplicated target list: ALWAYS put the root ticker itself ("self") first!
        related_pairs: list[tuple[str, str]] = [(sym, "self")]
        seen_rel: set[str] = {sym}
        for rel_name, symbols in (
            ("supplier", eco_map.suppliers),
            ("customer", eco_map.customers),
            ("competitor", eco_map.competitors),
        ):
            for s in symbols:
                tk = s.strip().upper()
                if tk and tk not in seen_rel:
                    seen_rel.add(tk)
                    related_pairs.append((tk, rel_name))

        # Cap to self + up to 10 related tickers to keep noise low and sync fast
        related_pairs = related_pairs[:11]
        existing_keys = self.db.get_ecosystem_existing_keys(sym)
        collected: list[dict[str, Any]] = []
        warnings: list[str] = []

        sem = asyncio.Semaphore(3)

        async def _sync_one(rel_tk: str, relation: str) -> None:
            async with sem:
                is_self = relation == "self"
                sa_limit = 4 if is_self else 2
                fh_limit = 2 if is_self else 1

                # 1. Prioritize Seeking Alpha RSS; keep Finnhub tightly capped to avoid flood
                sa_news, fh_news = await asyncio.gather(
                    self.eco_client.fetch_seekingalpha_rss(rel_tk, limit=sa_limit),
                    self.eco_client.fetch_finnhub_company_news(rel_tk, days_back=14, limit=fh_limit + 1),
                )
                # If SA returned nothing for this ticker, allow one extra Finnhub article
                fh_keep = fh_limit if sa_news else fh_limit + 1
                combined = sa_news + fh_news[:fh_keep]
                if not combined:
                    combined = await self.eco_client.fetch_yfinance_news(rel_tk, limit=2 if is_self else 1)

                for item in combined:
                    dkey = item.get("dedup_key") or item.get("url") or ""
                    title_zh = ""
                    if translate_titles and dkey and dkey not in existing_keys:
                        title_zh = await self.eco_client.translate_title_zh(item.get("title", ""))
                    collected.append(
                        {
                            "related_ticker": rel_tk,
                            "relation": relation,
                            "item_type": "news",
                            "dedup_key": dkey,
                            "title": item.get("title", ""),
                            "title_zh": title_zh,
                            "summary": item.get("summary", ""),
                            "url": item.get("url", ""),
                            "source": item.get("source", ""),
                            "published_at": item.get("published_at", utc_now_iso()),
                            "extra": {},
                        }
                    )

                # 2. Recent 45-day SEC 8-K / 6-K Earnings Release & Surprise Highlight
                if include_earnings:
                    try:
                        press = await self.edgar_press.fetch_latest_earnings_release(rel_tk, max_age_days=45)
                        if press and press.get("accession"):
                            ekey = f"sec:{rel_tk}:{press['accession']}"
                            if ekey in existing_keys:
                                # Already stored (or soft-deleted): skip surprise API call to save FMP/Finnhub quota
                                return
                            surprises = await self.market.fetch_earnings_surprises(rel_tk, limit=1)
                            latest_s = surprises[0] if surprises else None
                            ext = press.get("extracted") or {}

                            bits: list[str] = []
                            if ext.get("revenue_m"):
                                bits.append(f"营收 ${ext['revenue_m']:,.0f}M")
                            if ext.get("gross_margin_pct"):
                                bits.append(f"毛利率 {ext['gross_margin_pct']:.1f}%")
                            if latest_s and latest_s.eps_actual is not None:
                                sp_str = f" ({latest_s.eps_surprise_pct:+.1f}%)" if latest_s.eps_surprise_pct is not None else ""
                                bits.append(f"EPS ${latest_s.eps_actual:.2f}{sp_str}")
                            headline = f"[{rel_tk}] 发布最新财报 ({press['form']} · {press['filing_date']})"
                            if bits:
                                headline += " — " + " · ".join(bits)

                            summary_parts = []
                            if ext.get("guidance_snippet"):
                                summary_parts.append(f"指引摘录：{ext['guidance_snippet']}")
                            if ext.get("lead_summary"):
                                summary_parts.append(ext["lead_summary"][:450])

                            collected.append(
                                {
                                    "related_ticker": rel_tk,
                                    "relation": relation,
                                    "item_type": "earnings_filing",
                                    "dedup_key": ekey,
                                    "title": headline,
                                    "title_zh": headline,
                                    "summary": "\n".join(summary_parts),
                                    "url": press.get("release_url") or "",
                                    "source": f"SEC EDGAR {press['form']}",
                                    "published_at": f"{press['filing_date']}T21:00:00Z",
                                    "extra": {
                                        "accession": press["accession"],
                                        "period_end": press.get("period_end"),
                                        "extracted": ext,
                                        "latest_surprise": latest_s.model_dump() if latest_s else None,
                                    },
                                }
                            )
                    except Exception as exc:
                        logger.debug("Related earnings check failed for %s: %s", rel_tk, exc)

        await asyncio.gather(*(_sync_one(tk, rel) for tk, rel in related_pairs))

        inserted, skipped = self.db.upsert_ecosystem_items(sym, collected)
        prune_info = self.db.prune_ecosystem_items(
            sym,
            normal_keep_days=self.settings.l3_unstarred_keep_days_normal,
            dense_keep_days=self.settings.l3_unstarred_keep_days_dense,
            dense_threshold=self.settings.l3_dense_threshold,
        )

        # Refresh Taiwan monthly supply chain if applicable
        if eco_map.taiwan_supply_codes:
            await self._load_taiwan_supply(eco_map.taiwan_supply_codes, force=force)

        # Record sync timestamp in L2 market cache
        self.db.set_market_cache(
            sym,
            "ecosystem_sync",
            {"synced_at": utc_now_iso(), "inserted": inserted, "skipped": skipped, **prune_info},
            ttl_minutes=self.settings.l3_ecosystem_ttl_hours * 60,
            source="EcosystemService",
            as_of=utc_now_iso()[:10],
        )
        self.db.record_audit_run(
            sym,
            "ecosystem_sync",
            cache_layer="L3_ECOSYSTEM",
            cache_hit=False,
            detail={"related_count": len(related_pairs), "inserted": inserted, "skipped": skipped, **prune_info},
        )
        return {
            "ticker": sym,
            "related_count": len(related_pairs),
            "inserted": inserted,
            "skipped": skipped,
            "warnings": warnings,
            **prune_info,
        }

    async def get_ecosystem_overview(
        self,
        ticker: str,
        *,
        relation: str | None = None,
        item_type: str | None = None,
        source_filter: str | None = None,
        starred_only: bool = False,
        limit: int = 25,
    ) -> EcosystemOverviewResponse:
        """Strictly read-only ecosystem overview (pruning runs only during write/sync paths)."""
        sym = ticker.strip().upper()
        eco_map = await self.resolve_ecosystem_map(sym)

        items = self.db.list_ecosystem_items(
            sym,
            relation=relation,
            item_type=item_type,
            source_filter=source_filter,
            starred_only=starred_only,
            limit=limit,
        )
        agg = self.db.get_ecosystem_stats(sym)
        effective_days = (
            self.settings.l3_unstarred_keep_days_dense
            if agg["unstarred_count"] > self.settings.l3_dense_threshold
            else self.settings.l3_unstarred_keep_days_normal
        )

        sync_meta = self.db.get_market_cache(sym, "ecosystem_sync")
        tw_rows = await self._load_taiwan_supply(eco_map.taiwan_supply_codes, force=False)

        return EcosystemOverviewResponse(
            ticker=sym,
            ecosystem_map=eco_map,
            items=items,
            taiwan_supply=tw_rows,
            stats={
                "total_active": agg["total_active"],
                "shown_count": len(items),
                "self_count": agg["self_count"],
                "sa_count": agg["sa_count"],
                "starred_count": agg["starred_count"],
                "unstarred_count": agg["unstarred_count"],
                "earnings_count": agg["earnings_count"],
                "effective_retention_days": effective_days,
                "dense_threshold": self.settings.l3_dense_threshold,
            },
            last_synced_at=sync_meta["fetched_at"] if sync_meta else None,
        )
