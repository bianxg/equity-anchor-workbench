"""Top-level orchestration service coordinating tiered SQLite caching, Apify actors,
multi-source market data, 7-anchor synthesis, and applicability diagnosis.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Literal

from backend.clients.apify_client import ApifyActorClient, ApifyClientError
from backend.clients.market_client import MarketDataClient
from backend.config import Settings
from backend.models import (
    CacheLayerStatus,
    ForwardConsensusData,
    PeerSnapshot,
    SentimentPositioningData,
    SpotQuote,
    StockWorkbenchResponse,
    ValuationRequestOptions,
    utc_now_iso,
)
from backend.services.applicability_advisor import diagnose_applicability
from backend.services.demo_fixtures import load_demo_fixture
from backend.services.financials_service import build_financials_series
from backend.services.valuation_synthesizer import (
    compute_capital_efficiency,
    compute_peer_comps,
    synthesize_football_field,
)
from backend.storage.db import WorkbenchDB, make_params_hash

logger = logging.getLogger(__name__)

RefreshMode = Literal["auto", "spot", "market", "all"]


class WorkbenchService:
    """Main backend service powering `/api/stock/{ticker}` and companion endpoints."""

    def __init__(
        self,
        settings: Settings,
        db: WorkbenchDB,
        apify_client: ApifyActorClient,
        market_client: MarketDataClient,
    ) -> None:
        self.settings = settings
        self.db = db
        self.apify = apify_client
        self.market = market_client

    # ------------------------------------------------------------------
    # L1 Fundamental Actor Fetch with SEC Filing-Date Zero-Cost Renewal
    # ------------------------------------------------------------------

    async def _get_or_fetch_forensic(
        self,
        ticker: str,
        *,
        force_refresh: bool,
        cache_statuses: list[CacheLayerStatus],
        warnings: list[str],
    ) -> dict[str, Any] | None:
        cached = self.db.get_actor_cache(ticker, "forensic", "default")
        if cached and not force_refresh:
            if cached["is_fresh"]:
                cache_statuses.append(
                    CacheLayerStatus(
                        layer="L1_FUNDAMENTAL",
                        key="forensic",
                        hit=True,
                        fetched_at=cached["fetched_at"],
                        expires_at=cached["expires_at"],
                        as_of=cached["latest_filing_date"],
                        source="Apify:sec-forensic-screener (cached)",
                    )
                )
                return cached["payload"]

            # Expired L1 -> try free SEC filing-date check before calling Apify
            if self.settings.enable_sec_filing_revalidation and cached.get("cik") and cached.get("latest_filing_date"):
                latest_sec = await self.apify.check_sec_latest_filing_date(cached["cik"])
                if latest_sec and latest_sec <= cached["latest_filing_date"]:
                    new_exp = self.db.extend_actor_cache_ttl(
                        ticker,
                        "forensic",
                        params_hash="default",
                        ttl_days=self.settings.l1_cache_ttl_days,
                    )
                    self.db.record_audit_run(
                        ticker,
                        "forensic_sec_revalidated",
                        cache_layer="L1_FUNDAMENTAL",
                        cache_hit=True,
                        detail={"latest_sec_filing": latest_sec, "new_expires_at": new_exp},
                    )
                    cache_statuses.append(
                        CacheLayerStatus(
                            layer="L1_FUNDAMENTAL",
                            key="forensic",
                            hit=True,
                            revalidated=True,
                            fetched_at=cached["fetched_at"],
                            expires_at=new_exp,
                            as_of=cached["latest_filing_date"],
                            source="Apify:sec-forensic-screener (SEC 无新财报自动续期)",
                        )
                    )
                    return cached["payload"]

        # Cache miss or forced refresh -> call Apify Cloud API
        t0 = time.monotonic()
        try:
            report, run_meta = await self.apify.run_forensic_screener(ticker)
            fetched_at, expires_at = self.db.set_actor_cache(
                ticker,
                "forensic",
                report,
                params_hash="default",
                ttl_days=self.settings.l1_cache_ttl_days,
                latest_filing_date=report.get("as_of_filing_date"),
                cik=report.get("cik"),
                apify_run_id=run_meta.get("run_id"),
            )
            self.db.record_audit_run(
                ticker,
                "apify_forensic_run",
                cache_layer="L1_FUNDAMENTAL",
                cache_hit=False,
                duration_ms=int((time.monotonic() - t0) * 1000),
                detail=run_meta,
            )
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L1_FUNDAMENTAL",
                    key="forensic",
                    hit=False,
                    fetched_at=fetched_at,
                    expires_at=expires_at,
                    as_of=report.get("as_of_filing_date"),
                    source=f"Apify:{run_meta.get('actor_id')} (run {run_meta.get('run_id')})",
                )
            )
            return report
        except ApifyClientError as exc:
            self.db.record_audit_run(
                ticker,
                "apify_forensic_error",
                cache_layer="L1_FUNDAMENTAL",
                status="error",
                duration_ms=int((time.monotonic() - t0) * 1000),
                detail={"error": str(exc)},
            )
            if cached:
                warnings.append(f"质地评估云端刷新失败，已回退使用旧缓存：{exc}")
                cache_statuses.append(
                    CacheLayerStatus(
                        layer="L1_FUNDAMENTAL",
                        key="forensic",
                        hit=True,
                        fetched_at=cached["fetched_at"],
                        expires_at=cached["expires_at"],
                        as_of=cached["latest_filing_date"],
                        source="Apify:sec-forensic-screener (stale fallback)",
                    )
                )
                return cached["payload"]
            warnings.append(f"质地评估 Apify 调用失败：{exc}")
            return None

    async def _get_or_fetch_valuation(
        self,
        ticker: str,
        *,
        options: ValuationRequestOptions,
        forensic_report: dict[str, Any] | None,
        force_refresh: bool,
        cache_statuses: list[CacheLayerStatus],
        warnings: list[str],
    ) -> tuple[dict[str, Any] | None, bool, str | None]:
        params_hash = make_params_hash(options.l1_params_dict())
        cached = self.db.get_actor_cache(ticker, "valuation", params_hash)
        if cached and not force_refresh:
            if cached["is_fresh"]:
                cache_statuses.append(
                    CacheLayerStatus(
                        layer="L1_FUNDAMENTAL",
                        key=f"valuation:{params_hash[:6]}",
                        hit=True,
                        fetched_at=cached["fetched_at"],
                        expires_at=cached["expires_at"],
                        as_of=cached["latest_filing_date"],
                        source="Apify:sec-reverse-dcf-valuation (cached)",
                    )
                )
                return cached["payload"], True, cached["fetched_at"]

            if self.settings.enable_sec_filing_revalidation and cached.get("cik") and cached.get("latest_filing_date"):
                latest_sec = await self.apify.check_sec_latest_filing_date(cached["cik"])
                if latest_sec and latest_sec <= cached["latest_filing_date"]:
                    new_exp = self.db.extend_actor_cache_ttl(
                        ticker,
                        "valuation",
                        params_hash=params_hash,
                        ttl_days=self.settings.l1_cache_ttl_days,
                    )
                    self.db.record_audit_run(
                        ticker,
                        "valuation_sec_revalidated",
                        cache_layer="L1_FUNDAMENTAL",
                        cache_hit=True,
                        detail={"latest_sec_filing": latest_sec, "new_expires_at": new_exp},
                    )
                    cache_statuses.append(
                        CacheLayerStatus(
                            layer="L1_FUNDAMENTAL",
                            key=f"valuation:{params_hash[:6]}",
                            hit=True,
                            revalidated=True,
                            fetched_at=cached["fetched_at"],
                            expires_at=new_exp,
                            as_of=cached["latest_filing_date"],
                            source="Apify:sec-reverse-dcf-valuation (SEC 无新财报自动续期)",
                        )
                    )
                    return cached["payload"], True, cached["fetched_at"]

        t0 = time.monotonic()
        try:
            report, run_meta = await self.apify.run_valuation_engine(
                ticker,
                forensic_report=forensic_report,
                options=options,
            )
            fetched_at, expires_at = self.db.set_actor_cache(
                ticker,
                "valuation",
                report,
                params_hash=params_hash,
                ttl_days=self.settings.l1_cache_ttl_days,
                latest_filing_date=report.get("as_of_filing_date"),
                cik=report.get("cik"),
                apify_run_id=run_meta.get("run_id"),
            )
            self.db.record_audit_run(
                ticker,
                "apify_valuation_run",
                cache_layer="L1_FUNDAMENTAL",
                cache_hit=False,
                duration_ms=int((time.monotonic() - t0) * 1000),
                detail={**run_meta, "params": options.l1_params_dict()},
            )
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L1_FUNDAMENTAL",
                    key=f"valuation:{params_hash[:6]}",
                    hit=False,
                    fetched_at=fetched_at,
                    expires_at=expires_at,
                    as_of=report.get("as_of_filing_date"),
                    source=f"Apify:{run_meta.get('actor_id')} (run {run_meta.get('run_id')})",
                )
            )
            return report, False, fetched_at
        except ApifyClientError as exc:
            self.db.record_audit_run(
                ticker,
                "apify_valuation_error",
                cache_layer="L1_FUNDAMENTAL",
                status="error",
                duration_ms=int((time.monotonic() - t0) * 1000),
                detail={"error": str(exc)},
            )
            if cached:
                warnings.append(f"估值引擎云端刷新失败，已回退使用旧缓存：{exc}")
                cache_statuses.append(
                    CacheLayerStatus(
                        layer="L1_FUNDAMENTAL",
                        key=f"valuation:{params_hash[:6]}",
                        hit=True,
                        fetched_at=cached["fetched_at"],
                        expires_at=cached["expires_at"],
                        as_of=cached["latest_filing_date"],
                        source="Apify:sec-reverse-dcf-valuation (stale fallback)",
                    )
                )
                return cached["payload"], True, cached["fetched_at"]
            warnings.append(f"估值四锚 Apify 调用失败：{exc}")
            return None, False, None

    # ------------------------------------------------------------------
    # L2 Market Cache Helpers (Spot / Consensus / Peers)
    # ------------------------------------------------------------------

    async def _get_or_fetch_spot(
        self,
        ticker: str,
        *,
        force: bool,
        cache_statuses: list[CacheLayerStatus],
    ) -> tuple[SpotQuote, bool]:
        cached = self.db.get_market_cache(ticker, "spot")
        if cached and cached["is_fresh"] and not force:
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L2_SPOT",
                    key="spot_quote",
                    hit=True,
                    fetched_at=cached["fetched_at"],
                    expires_at=cached["expires_at"],
                    as_of=cached["as_of"],
                    source=cached["source"],
                )
            )
            return SpotQuote(**cached["payload"]), True

        spot = await self.market.fetch_spot_quote(ticker)
        if spot.price is not None:
            fetched_at, expires_at = self.db.set_market_cache(
                ticker,
                "spot",
                spot.model_dump(),
                ttl_minutes=self.settings.l2_spot_ttl_minutes,
                source=spot.source,
                as_of=spot.as_of,
            )
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L2_SPOT",
                    key="spot_quote",
                    hit=False,
                    fetched_at=fetched_at,
                    expires_at=expires_at,
                    as_of=spot.as_of,
                    source=spot.source,
                )
            )
            return spot, False
        if cached:
            return SpotQuote(**cached["payload"]), True
        return spot, False

    async def _get_or_fetch_consensus(
        self,
        ticker: str,
        *,
        force: bool,
        cache_statuses: list[CacheLayerStatus],
    ) -> tuple[ForwardConsensusData, bool]:
        cached = self.db.get_market_cache(ticker, "consensus")
        if cached and cached["is_fresh"] and not force:
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L2_MARKET_DAILY",
                    key="forward_consensus",
                    hit=True,
                    fetched_at=cached["fetched_at"],
                    expires_at=cached["expires_at"],
                    as_of=cached["as_of"],
                    source=cached["source"],
                )
            )
            return ForwardConsensusData(**cached["payload"]), True

        cons = await self.market.fetch_forward_consensus(ticker)
        if cons.source != "missing":
            fetched_at, expires_at = self.db.set_market_cache(
                ticker,
                "consensus",
                cons.model_dump(),
                ttl_minutes=self.settings.l2_daily_ttl_hours * 60,
                source=cons.source,
                as_of=cons.as_of,
            )
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L2_MARKET_DAILY",
                    key="forward_consensus",
                    hit=False,
                    fetched_at=fetched_at,
                    expires_at=expires_at,
                    as_of=cons.as_of,
                    source=cons.source,
                )
            )
            return cons, False
        if cached:
            return ForwardConsensusData(**cached["payload"]), True
        return cons, False

    async def _get_or_fetch_sentiment(
        self,
        ticker: str,
        *,
        force: bool,
        cache_statuses: list[CacheLayerStatus],
    ) -> tuple[SentimentPositioningData | None, bool]:
        cached = self.db.get_market_cache(ticker, "sentiment")
        if cached and cached["is_fresh"] and not force:
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L2_MARKET_DAILY",
                    key="sentiment_positioning",
                    hit=True,
                    fetched_at=cached["fetched_at"],
                    expires_at=cached["expires_at"],
                    as_of=cached["as_of"],
                    source=cached["source"],
                )
            )
            return SentimentPositioningData(**cached["payload"]), True

        if not hasattr(self.market, "fetch_sentiment_positioning"):
            return None, False

        sent = await self.market.fetch_sentiment_positioning(ticker)
        if sent.source != "missing":
            fetched_at, expires_at = self.db.set_market_cache(
                ticker,
                "sentiment",
                sent.model_dump(),
                ttl_minutes=self.settings.l2_daily_ttl_hours * 60,
                source=sent.source,
                as_of=sent.as_of,
            )
            cache_statuses.append(
                CacheLayerStatus(
                    layer="L2_MARKET_DAILY",
                    key="sentiment_positioning",
                    hit=False,
                    fetched_at=fetched_at,
                    expires_at=expires_at,
                    as_of=sent.as_of,
                    source=sent.source,
                )
            )
            return sent, False
        if cached:
            return SentimentPositioningData(**cached["payload"]), True
        return sent, False

    async def _get_or_fetch_peers(
        self,
        ticker: str,
        *,
        force: bool,
        cache_statuses: list[CacheLayerStatus],
    ) -> tuple[list[PeerSnapshot], str, bool]:
        custom = self.db.get_custom_peers(ticker)
        if custom:
            peer_tickers, peer_source = custom, "user_custom"
        else:
            peer_tickers, peer_source = await self.market.discover_peers(ticker)

        if not peer_tickers:
            return [], peer_source, False

        any_miss = False
        latest_fetched: str | None = None
        latest_expires: str | None = None

        async def _load_one(pt: str) -> PeerSnapshot:
            nonlocal any_miss, latest_fetched, latest_expires
            c = self.db.get_market_cache(pt, "peer_snapshot")
            if c and c["is_fresh"] and not force:
                latest_fetched = latest_fetched or c["fetched_at"]
                latest_expires = latest_expires or c["expires_at"]
                return PeerSnapshot(**c["payload"])
            any_miss = True
            snap = await self.market.fetch_peer_snapshot(pt)
            if snap.source != "missing":
                f_at, e_at = self.db.set_market_cache(
                    pt,
                    "peer_snapshot",
                    snap.model_dump(),
                    ttl_minutes=self.settings.l2_daily_ttl_hours * 60,
                    source=snap.source,
                    as_of=snap.as_of,
                )
                latest_fetched, latest_expires = f_at, e_at
                return snap
            if c:
                return PeerSnapshot(**c["payload"])
            return snap

        snapshots = list(await asyncio.gather(*(_load_one(p) for p in peer_tickers)))
        cache_statuses.append(
            CacheLayerStatus(
                layer="L2_MARKET_DAILY",
                key=f"peers({len(peer_tickers)})",
                hit=not any_miss,
                fetched_at=latest_fetched,
                expires_at=latest_expires,
                as_of=snapshots[0].as_of if snapshots else None,
                source=peer_source,
            )
        )
        return snapshots, peer_source, not any_miss

    # ------------------------------------------------------------------
    # Unified Stock Workbench Assembly
    # ------------------------------------------------------------------

    def _build_demo_workbench(
        self,
        sym: str,
        fixture: dict[str, Any],
        opts: ValuationRequestOptions,
        *,
        lang: str = "zh",
    ) -> StockWorkbenchResponse:
        """Assemble a complete workbench response from a bundled offline demo snapshot."""
        en = lang == "en"
        snapshot_date = str(fixture.get("snapshot_date") or "") or None
        fr = fixture.get("forensic_report") or {}
        val = fixture.get("valuation_report") or {}
        spot_raw = fixture.get("spot")
        cons_raw = fixture.get("consensus")
        peer_map = fixture.get("peer_snapshots") or {}
        peer_tickers = fixture.get("peer_tickers") or list(peer_map.keys())

        spot = SpotQuote(**spot_raw) if isinstance(spot_raw, dict) else SpotQuote(ticker=sym)
        if spot.price is None and val.get("current_price") is not None:
            spot.price = float(val["current_price"])
            spot.source = "Offline Demo Snapshot"
            spot.as_of = snapshot_date
        consensus = (
            ForwardConsensusData(**cons_raw)
            if isinstance(cons_raw, dict)
            else ForwardConsensusData(ticker=sym)
        )
        peer_snaps = [
            PeerSnapshot(**peer_map[pt])
            for pt in peer_tickers
            if isinstance(peer_map.get(pt), dict)
        ]

        industry_group = str(val.get("industry_group") or "unknown")
        valuation_profile = str(val.get("valuation_profile") or "unknown")
        valuation_method = str(val.get("valuation_method") or "skipped")

        peer_comps = compute_peer_comps(
            peers=peer_snaps,
            peer_source="demo_snapshot",
            industry_group=industry_group,
            valuation_profile=valuation_profile,
            valuation_report=val,
            consensus=consensus,
            spot_price=spot.price,
            target_ticker=sym,
            lang=lang,
        )
        capital_efficiency = compute_capital_efficiency(
            valuation_report=val,
            forensic_report=fr,
            spot=spot,
            options=opts,
            lang=lang,
        )
        sotp_model = self.db.get_sotp_model(sym)

        football_field = synthesize_football_field(
            valuation_report=val,
            forensic_report=fr,
            spot=spot,
            consensus=consensus,
            peer_comps=peer_comps,
            capital_efficiency=capital_efficiency,
            sotp=sotp_model,
            l1_val_cache_hit=True,
            l1_val_fetched_at=snapshot_date,
            l2_consensus_cache_hit=True,
            l2_peers_cache_hit=True,
            l2_spot_cache_hit=True,
            lang=lang,
        )
        applicability = diagnose_applicability(
            ticker=sym,
            valuation_report=val,
            football_field=football_field,
            archetype_tags=self.market.get_archetype_tags(sym),
            sotp_model=sotp_model,
            lang=lang,
        )
        financials = build_financials_series(val, fr)

        clean_forensic = (
            {k: v for k, v in fr.items() if k not in ("quarterly_series", "annual_series")}
            if fr
            else None
        )
        clean_valuation = (
            {k: v for k, v in val.items() if k not in ("quarterly_series", "annual_series")}
            if val
            else None
        )

        cache_statuses = [
            CacheLayerStatus(
                layer="DEMO_SNAPSHOT",
                key="demo_bundle",
                hit=True,
                as_of=snapshot_date,
                fetched_at=snapshot_date,
                source=f"Offline Demo Snapshot (as of {snapshot_date or 'N/A'})",
            )
        ]
        warnings = [
            (
                f"Viewing bundled offline demo snapshot (as of {snapshot_date or 'N/A'}, zero external API calls). "
                "Configure Apify credentials (`apify login` or `APIFY_TOKEN`) to query any live US stock."
            )
            if en
            else (
                f"当前展示为离线演示快照（数据截止 {snapshot_date or 'N/A'}，零外部 API 调用）。"
                "配置 Apify 凭证（`apify login` 或 `APIFY_TOKEN`）后可查询任意美股实时数据。"
            )
        ]

        sent_raw = fixture.get("sentiment")
        sentiment = SentimentPositioningData(**sent_raw) if isinstance(sent_raw, dict) else None

        return StockWorkbenchResponse(
            ticker=sym,
            company_name=val.get("company_name") or fr.get("company_name"),
            is_demo=True,
            demo_snapshot_date=snapshot_date,
            cik=val.get("cik") or fr.get("cik"),
            sic=val.get("sic") or fr.get("sic"),
            sic_description=val.get("sic_description") or fr.get("sic_description"),
            industry_group=industry_group,
            valuation_profile=valuation_profile,
            valuation_method=valuation_method,
            filer_type=val.get("filer_type") or fr.get("filer_type"),
            currency=str(val.get("currency") or fr.get("currency") or "USD"),
            native_currency=val.get("native_currency") or fr.get("currency"),
            fx_rate_used=val.get("fx_rate_used"),
            adr_ratio_used=val.get("adr_ratio_used"),
            as_of_filing_date=val.get("as_of_filing_date") or fr.get("as_of_filing_date"),
            latest_period_end=val.get("latest_period_end") or fr.get("latest_period_end"),
            generated_at=utc_now_iso(),
            spot=spot,
            consensus=consensus,
            sentiment=sentiment,
            peer_comps=peer_comps,
            capital_efficiency=capital_efficiency,
            sotp_model=sotp_model,
            football_field=football_field,
            applicability=applicability,
            forensic_report=clean_forensic,
            valuation_report=clean_valuation,
            financials=financials,
            cache_status=cache_statuses,
            warnings=warnings,
            options_used=opts,
        )

    async def get_stock_workbench(
        self,
        ticker: str,
        *,
        refresh_mode: RefreshMode = "auto",
        options: ValuationRequestOptions | None = None,
        use_demo: bool | None = None,
        lang: str = "zh",
    ) -> StockWorkbenchResponse:
        sym = ticker.strip().upper()
        opts = options or ValuationRequestOptions()

        # Serve bundled offline demo fixture when explicitly requested, DEMO_MODE=true,
        # or Apify credentials are absent and no local actor_cache exists for this ticker.
        if refresh_mode != "all":
            fixture = load_demo_fixture(sym)
            if fixture is not None:
                has_local_cache = (
                    self.db.get_latest_actor_cache(sym, "forensic") is not None
                    or self.db.get_latest_actor_cache(sym, "valuation") is not None
                )
                auto_fallback = (
                    (not has_local_cache)
                    and hasattr(self.apify, "auth_info")
                    and (not self.apify.auth_info().configured)
                )
                if use_demo is True or self.settings.demo_mode or auto_fallback:
                    return self._build_demo_workbench(sym, fixture, opts, lang=lang)

        cache_statuses: list[CacheLayerStatus] = []
        warnings: list[str] = []

        force_l1 = refresh_mode == "all"
        force_market = refresh_mode in ("market", "all")
        force_spot = refresh_mode in ("spot", "market", "all")

        # Run L2 market lookups concurrently with L1 forensic actor!
        spot_task = asyncio.create_task(
            self._get_or_fetch_spot(sym, force=force_spot, cache_statuses=cache_statuses)
        )
        cons_task = asyncio.create_task(
            self._get_or_fetch_consensus(sym, force=force_market, cache_statuses=cache_statuses)
        )
        sent_task = asyncio.create_task(
            self._get_or_fetch_sentiment(sym, force=force_market, cache_statuses=cache_statuses)
        )
        peers_task = asyncio.create_task(
            self._get_or_fetch_peers(sym, force=force_market, cache_statuses=cache_statuses)
        )
        forensic_report = await self._get_or_fetch_forensic(
            sym,
            force_refresh=force_l1,
            cache_statuses=cache_statuses,
            warnings=warnings,
        )

        # Chain forensic summary into valuation actor (zero extra billing, side-by-side summary)
        valuation_report, l1_val_hit, l1_val_fetched = await self._get_or_fetch_valuation(
            sym,
            options=opts,
            forensic_report=forensic_report,
            force_refresh=force_l1,
            cache_statuses=cache_statuses,
            warnings=warnings,
        )

        (spot, spot_hit), (consensus, cons_hit), (sentiment, _sent_hit), (peer_snaps, peer_source, peers_hit) = await asyncio.gather(
            spot_task, cons_task, sent_task, peers_task
        )

        # If spot failed completely, fall back to price inside valuation_report
        if spot.price is None and valuation_report and valuation_report.get("current_price"):
            spot.price = float(valuation_report["current_price"])
            spot.source = (valuation_report.get("market_data") or {}).get("price_source") or "Apify Valuation Snapshot"
            spot.as_of = (valuation_report.get("market_data") or {}).get("price_as_of")

        # Local zero-cost P/E re-anchoring when refreshing live spot price (or filling missing P/E from EPS)
        if spot.price is not None and spot.price > 0:
            if consensus.trailing_eps is not None and consensus.trailing_eps > 0 and (
                refresh_mode == "spot" or consensus.trailing_pe is None
            ):
                consensus.trailing_pe = round(spot.price / consensus.trailing_eps, 2)
            if consensus.forward_eps is not None and consensus.forward_eps > 0 and (
                refresh_mode == "spot" or consensus.forward_pe is None
            ):
                consensus.forward_pe = round(spot.price / consensus.forward_eps, 2)

        val = valuation_report or {}
        fr = forensic_report or {}
        industry_group = str(val.get("industry_group") or "unknown")
        valuation_profile = str(val.get("valuation_profile") or "unknown")
        valuation_method = str(val.get("valuation_method") or "skipped")

        peer_comps = compute_peer_comps(
            peers=peer_snaps,
            peer_source=peer_source,
            industry_group=industry_group,
            valuation_profile=valuation_profile,
            valuation_report=valuation_report,
            consensus=consensus,
            spot_price=spot.price,
            target_ticker=sym,
            lang=lang,
        )
        capital_efficiency = compute_capital_efficiency(
            valuation_report=valuation_report,
            forensic_report=forensic_report,
            spot=spot,
            options=opts,
            lang=lang,
        )
        sotp_model = self.db.get_sotp_model(sym)

        football_field = synthesize_football_field(
            valuation_report=valuation_report,
            forensic_report=forensic_report,
            spot=spot,
            consensus=consensus,
            peer_comps=peer_comps,
            capital_efficiency=capital_efficiency,
            sotp=sotp_model,
            l1_val_cache_hit=l1_val_hit,
            l1_val_fetched_at=l1_val_fetched,
            l2_consensus_cache_hit=cons_hit,
            l2_peers_cache_hit=peers_hit,
            l2_spot_cache_hit=spot_hit,
            lang=lang,
        )
        applicability = diagnose_applicability(
            ticker=sym,
            valuation_report=valuation_report,
            football_field=football_field,
            archetype_tags=self.market.get_archetype_tags(sym),
            sotp_model=sotp_model,
            lang=lang,
        )
        financials = build_financials_series(valuation_report, forensic_report)

        company_name = val.get("company_name") or fr.get("company_name")
        if company_name:
            self.db.upsert_watchlist(sym, name=str(company_name))
        else:
            self.db.upsert_watchlist(sym)

        # Strip duplicated huge quarterly_series/annual_series from raw payloads returned to UI
        # (already normalized cleanly inside `financials`), while preserving full audit fields.
        clean_forensic = (
            {k: v for k, v in fr.items() if k not in ("quarterly_series", "annual_series")}
            if fr
            else None
        )
        clean_valuation = (
            {k: v for k, v in val.items() if k not in ("quarterly_series", "annual_series")}
            if val
            else None
        )

        ev_shares = ((val.get("ev_bridge") or {}).get("diluted_shares"))
        if ev_shares and consensus.implied_shares_outstanding and ev_shares > 0:
            diff_pct = (consensus.implied_shares_outstanding - float(ev_shares)) / float(ev_shares) * 100.0
            if abs(diff_pct) > 5.0:
                warnings.append(
                    (
                        f"Share count mismatch: Yahoo impliedSharesOutstanding ({consensus.implied_shares_outstanding/1e9:.3f}B) "
                        f"differs from SEC diluted shares ({float(ev_shares)/1e9:.3f}B) by {diff_pct:+.1f}%. Check multi-class shares (e.g., GOOGL/META) or ADR ratio."
                    )
                    if lang == "en"
                    else (
                        f"股本口径校验提示：Yahoo 全类别股本 impliedSharesOutstanding ({consensus.implied_shares_outstanding/1e9:.3f}B) "
                        f"与 SEC 稀释股数 ({float(ev_shares)/1e9:.3f}B) 相差 {diff_pct:+.1f}%，请核查多类别股（如 GOOGL/META）或 ADR 换算比例。"
                    )
                )

        return StockWorkbenchResponse(
            ticker=sym,
            company_name=company_name,
            cik=val.get("cik") or fr.get("cik"),
            sic=val.get("sic") or fr.get("sic"),
            sic_description=val.get("sic_description") or fr.get("sic_description"),
            industry_group=industry_group,
            valuation_profile=valuation_profile,
            valuation_method=valuation_method,
            filer_type=val.get("filer_type") or fr.get("filer_type"),
            currency=str(val.get("currency") or fr.get("currency") or "USD"),
            native_currency=val.get("native_currency") or fr.get("currency"),
            fx_rate_used=val.get("fx_rate_used"),
            adr_ratio_used=val.get("adr_ratio_used"),
            as_of_filing_date=val.get("as_of_filing_date") or fr.get("as_of_filing_date"),
            latest_period_end=val.get("latest_period_end") or fr.get("latest_period_end"),
            generated_at=utc_now_iso(),
            spot=spot,
            consensus=consensus,
            sentiment=sentiment,
            peer_comps=peer_comps,
            capital_efficiency=capital_efficiency,
            sotp_model=sotp_model,
            football_field=football_field,
            applicability=applicability,
            forensic_report=clean_forensic,
            valuation_report=clean_valuation,
            financials=financials,
            cache_status=cache_statuses,
            warnings=warnings,
            options_used=opts,
        )
