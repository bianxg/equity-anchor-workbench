"""Unit tests for Phase 1 enhancements inspired by sellside-research-engine."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from backend.clients.market_client import MarketDataClient
from backend.config import Settings
from backend.models import (
    CapitalEfficiencySummary,
    ForwardConsensusData,
    PeerSnapshot,
    PromptBuildRequest,
    RecommendationTrendPoint,
    SentimentPositioningData,
    SpotQuote,
)
from backend.services.prompt_builder import build_research_prompt
from backend.services.valuation_synthesizer import (
    compute_pe_growth_fit,
    compute_peer_comps,
    synthesize_football_field,
)
from backend.services.workbench_service import WorkbenchService
from backend.storage.db import WorkbenchDB


def test_pe_growth_fit_ols_forward_and_mixed():
    peers = [
        PeerSnapshot(ticker="P1", forward_pe=15.0, revenue_growth_next_y_pct=5.0),
        PeerSnapshot(ticker="P2", forward_pe=20.0, revenue_growth_next_y_pct=10.0),
        PeerSnapshot(ticker="P3", forward_pe=25.0, revenue_growth_next_y_pct=15.0),
    ]
    cons = ForwardConsensusData(ticker="TGT", forward_pe=30.0, revenue_growth_next_y_pct=20.0)
    fit = compute_pe_growth_fit(peers=peers, target_ticker="TGT", consensus=cons, spot_price=None)
    assert fit is not None
    assert fit.n == 4
    assert fit.growth_basis == "forward_next_y"
    assert fit.slope == 1.0
    assert fit.intercept == 10.0
    assert fit.r2 == 1.0

    # Trailing fallback tags growth_basis transparently
    peers_mixed = [
        PeerSnapshot(ticker="P1", forward_pe=15.0, revenue_growth_next_y_pct=5.0),
        PeerSnapshot(ticker="P2", forward_pe=20.0, revenue_growth_pct=10.0),
        PeerSnapshot(ticker="P3", forward_pe=25.0, revenue_growth_next_y_pct=15.0),
    ]
    fit_mixed = compute_pe_growth_fit(peers=peers_mixed, target_ticker=None, consensus=cons, spot_price=None)
    assert fit_mixed is not None
    assert fit_mixed.growth_basis == "mixed_with_trailing"

    # Fewer than 3 valid points -> None
    fit_small = compute_pe_growth_fit(peers=peers[:2], target_ticker=None, consensus=cons, spot_price=None)
    assert fit_small is None

    # Zero variance in growth -> None
    flat_peers = [
        PeerSnapshot(ticker="A", forward_pe=10.0, revenue_growth_next_y_pct=10.0),
        PeerSnapshot(ticker="B", forward_pe=15.0, revenue_growth_next_y_pct=10.0),
        PeerSnapshot(ticker="C", forward_pe=20.0, revenue_growth_next_y_pct=10.0),
    ]
    assert compute_pe_growth_fit(peers=flat_peers, target_ticker=None, consensus=cons, spot_price=None) is None


def test_residual_income_justified_pb_and_52w_excluded_from_median():
    val_report = {
        "industry_group": "financial_bank_insurer",
        "valuation_profile": "financial",
        "valuation_method": "residual_income",
        "discount_rate": 0.10,
        "residual_income": {
            "bvps": 100.0,
            "sustainable_roe": 0.145,
            "cost_of_equity": 0.10,
            "terminal_growth": 0.025,
            "scenarios": [
                {"label": "bear", "intrinsic_value_per_share": 140.0},
                {"label": "base", "intrinsic_value_per_share": 160.0},
                {"label": "bull", "intrinsic_value_per_share": 180.0},
            ],
        },
        "ev_bridge": {"diluted_shares": 1_000_000.0, "net_debt": 0.0},
    }
    spot = SpotQuote(ticker="JPM", price=200.0, source="mock")
    cons = ForwardConsensusData(
        ticker="JPM",
        price_to_book=2.0,
        fifty_two_week_low=150.0,
        fifty_two_week_high=240.0,
        implied_shares_outstanding=1_000_000.0,
    )
    peer_comps = compute_peer_comps(
        peers=[],
        peer_source="none",
        industry_group="financial_bank_insurer",
        valuation_profile="financial",
        valuation_report=val_report,
        consensus=cons,
        spot_price=200.0,
        target_ticker="JPM",
    )
    ff = synthesize_football_field(
        valuation_report=val_report,
        forensic_report=None,
        spot=spot,
        consensus=cons,
        peer_comps=peer_comps,
        capital_efficiency=CapitalEfficiencySummary(),
        sotp=None,
        l1_val_cache_hit=True,
        l1_val_fetched_at="2026-12-01T00:00:00Z",
        l2_consensus_cache_hit=True,
        l2_peers_cache_hit=True,
        lang="en",
    )
    a2 = next(b for b in ff.bands if b.anchor_id == "anchor_2")
    # (0.145 - 0.025) / (0.10 - 0.025) = 0.12 / 0.075 = 1.60
    assert a2.provenance.raw_inputs["justified_pb"] == 1.6
    assert a2.provenance.raw_inputs["actual_pb"] == 2.0
    assert "Justified P/B 1.60x vs Actual 2.00x" in a2.sub_detail
    assert ff.fifty_two_week_low == 150.0
    assert ff.fifty_two_week_high == 240.0
    assert all(b.anchor_id != "__ref_52w__" for b in ff.bands)

    # Guard when Ke - g < 0.005 -> justified_pb omitted
    val_report["residual_income"]["cost_of_equity"] = 0.028
    val_report["discount_rate"] = 0.028
    ff_guard = synthesize_football_field(
        valuation_report=val_report,
        forensic_report=None,
        spot=spot,
        consensus=cons,
        peer_comps=peer_comps,
        capital_efficiency=CapitalEfficiencySummary(),
        sotp=None,
        l1_val_cache_hit=True,
        l1_val_fetched_at="2026-12-01T00:00:00Z",
        l2_consensus_cache_hit=True,
        l2_peers_cache_hit=True,
        lang="zh",
    )
    a2_guard = next(b for b in ff_guard.bands if b.anchor_id == "anchor_2")
    assert "justified_pb" not in a2_guard.provenance.raw_inputs


def test_sentiment_positioning_math_and_negative_base_guard():
    settings = Settings()
    client = MarketDataClient(settings)
    fake_bundle = {
        "eps_trend": {"+1y": {"current": 5.5, "30daysAgo": 5.0, "90daysAgo": -1.0}},
        "eps_revisions": {"+1y": {"upLast30days": 12, "downLast30days": 2, "upLast7days": 3, "downLast7days": 0}},
        "recommendations": [{"period": "0m", "strongBuy": 10, "buy": 8, "hold": 3, "sell": 0, "strongSell": 0}],
        # Prior held = 1000 - (-100) = 1100 -> -100 / 1100 = -9.09%
        "insider": {"purchases": 50, "sales": 150, "net_shares": -100, "held": 1000},
        "info": {"shortPercentOfFloat": 0.0234, "shortRatio": 2.4, "sharesShort": 1200, "sharesShortPriorMonth": 1000},
    }
    with patch.object(MarketDataClient, "_yf_fetch_sentiment_bundle", return_value=fake_bundle):
        sent = asyncio.run(client.fetch_sentiment_positioning("TEST"))

    assert sent.source == "yfinance"
    assert sent.eps_next_fy == 5.5
    assert sent.eps_rev_30d_pct == 10.0
    assert sent.eps_rev_90d_pct is None  # negative prior base must return None
    assert sent.eps_up_30d == 12
    assert sent.eps_down_30d == 2
    assert sent.short_pct_float == 2.34
    assert sent.short_days_to_cover == 2.4
    assert sent.short_change_mom_pct == 20.0
    assert sent.insider_net_shares == -100
    assert sent.insider_net_pct == -9.09
    assert len(sent.recommendations_trend) == 1
    assert sent.recommendations_trend[0].strong_buy == 10


def test_share_count_mismatch_warning_and_demo_compatibility(tmp_path):
    settings = Settings(db_path=tmp_path / "wb.db", demo_mode=True)
    db = WorkbenchDB(settings.db_path)

    class _DummyApify:
        def auth_info(self):
            class _Auth:
                configured = False
            return _Auth()

    svc = WorkbenchService(settings, db, _DummyApify(), MarketDataClient(settings))
    demo = asyncio.run(svc.get_stock_workbench("AAPL", lang="en"))
    assert demo.is_demo is True
    assert demo.sentiment is None

    # Prompt builder works cleanly with sentiment & OLS fit attached
    demo.consensus.revenue_growth_next_y_pct = 8.5
    demo.consensus.eps_growth_next_y_pct = 12.1
    demo.football_field.fifty_two_week_low = 164.0
    demo.football_field.fifty_two_week_high = 237.0
    demo.sentiment = SentimentPositioningData(
        ticker="AAPL",
        eps_next_fy=7.2,
        eps_rev_30d_pct=2.1,
        eps_rev_90d_pct=4.5,
        eps_up_30d=9,
        eps_down_30d=1,
        short_pct_float=0.85,
        short_days_to_cover=1.6,
        short_change_mom_pct=-5.2,
        insider_net_shares=-50000,
        insider_net_pct=-0.35,
        recommendations_trend=[RecommendationTrendPoint(period="0m", strong_buy=15, buy=12, hold=8)],
        source="yfinance",
    )
    res_zh = build_research_prompt(demo, PromptBuildRequest(), lang="zh")
    res_en = build_research_prompt(demo, PromptBuildRequest(), lang="en")
    assert "预期修正、仓位情绪与 52 周区间参考" in res_zh["prompt_markdown"]
    assert "2.10%" in res_zh["prompt_markdown"]
    assert "Market Expectations Revisions, Positioning & 52W Range" in res_en["prompt_markdown"]
    assert "-0.35%" in res_en["prompt_markdown"]


def test_share_count_mismatch_warning_emitted(tmp_path):
    settings = Settings(db_path=tmp_path / "wb2.db", demo_mode=False)
    db = WorkbenchDB(settings.db_path)

    class _MockApify:
        def auth_info(self):
            class _Auth:
                configured = True
            return _Auth()

        async def run_forensic_screener(self, ticker):
            return {"ticker": ticker, "company_name": "Alphabet Inc.", "as_of_filing_date": "2026-10-01"}, {"run_id": "r1", "actor_id": "f"}

        async def run_valuation_engine(self, ticker, **kw):
            return {
                "ticker": ticker,
                "company_name": "Alphabet Inc.",
                "as_of_filing_date": "2026-10-01",
                "valuation_method": "adjusted_dcf",
                "ev_bridge": {"diluted_shares": 10_000_000_000.0, "net_debt": 0.0},
            }, {"run_id": "r2", "actor_id": "v"}

    class _MockMarket:
        def get_archetype_tags(self, ticker):
            return []

        async def discover_peers(self, ticker):
            return [], "none"

        async def fetch_spot_quote(self, ticker):
            return SpotQuote(ticker=ticker, price=180.0, source="mock")

        async def fetch_forward_consensus(self, ticker):
            return ForwardConsensusData(
                ticker=ticker,
                implied_shares_outstanding=12_300_000_000.0,
                source="yfinance",
            )

        async def fetch_sentiment_positioning(self, ticker):
            return SentimentPositioningData(ticker=ticker, source="yfinance", eps_next_fy=9.1)

    svc = WorkbenchService(settings, db, _MockApify(), _MockMarket())
    resp = asyncio.run(svc.get_stock_workbench("GOOGL", lang="zh"))
    assert resp.sentiment is not None and resp.sentiment.eps_next_fy == 9.1
    assert any("impliedSharesOutstanding" in w and "+23.0%" in w for w in resp.warnings)
