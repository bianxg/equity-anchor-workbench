"""Unit tests for the 7-Anchor Valuation Synthesizer, Peer Comps, Capital Efficiency, and SOTP."""

from __future__ import annotations

from backend.models import (
    ForwardConsensusData,
    PeerSnapshot,
    SOTPModelPayload,
    SOTPSegment,
    SpotQuote,
    ValuationRequestOptions,
)
from backend.services.financials_service import build_financials_series
from backend.services.valuation_synthesizer import (
    compute_capital_efficiency,
    compute_peer_comps,
    synthesize_football_field,
)


def _sample_operating_valuation_v11() -> dict:
    """Realistic v1.1 payload (missing v1.2 `capital_allocation` & `valuation_bands`) to test compatibility."""
    return {
        "ticker": "AAPL",
        "cik": "0000320193",
        "company_name": "Apple Inc.",
        "sic": "3571",
        "industry_group": "operating",
        "valuation_profile": "profitable_compounder",
        "valuation_method": "dcf",
        "as_of_filing_date": "2026-10-30",
        "latest_period_end": "2026-09-26",
        "currency": "USD",
        "current_price": 220.0,
        "discount_rate": 0.09,
        "implied_growth_or_roe": 0.125,
        "historical_growth_or_roe": 0.085,
        "expectations_gap_pp": 4.0,
        "primary_fair_value": 195.0,
        "floor_value_per_share": 115.0,
        "historical_median_implied_price": 200.0,
        "historical_avg_percentile": 78.0,
        "sbc_haircut_pct": 11.2,
        "valuation_regime": "GROWTH_PREMIUM_PRICED_IN",
        "ev_bridge": {
            "diluted_shares": 15_000_000_000.0,
            "net_debt": 50_000_000_000.0,
            "total_debt": 110_000_000_000.0,
            "total_cash": 60_000_000_000.0,
        },
        "reverse_dcf": {"status": "converged", "implied_stage1_cagr": 0.125},
        "adjusted_dcf": {
            "cash_flow_basis": "owner_earnings_fcf",
            "sbc_treatment": "deduct_from_fcf",
            "capex_basis": "total_capex",
            "terminal_method": "gordon_growth",
            "standard_fcf_ttm": 105_000_000_000.0,
            "sbc_ttm": 12_000_000_000.0,
            "owner_earnings_fcf_ttm": 93_000_000_000.0,
            "owner_earnings_maint_ttm": 96_000_000_000.0,
            "scenarios": [
                {"label": "bear", "intrinsic_value_per_share": 160.0},
                {"label": "base", "intrinsic_value_per_share": 195.0},
                {"label": "bull", "intrinsic_value_per_share": 235.0},
            ],
        },
        "epv_floor": {
            "epv_per_share": 115.0,
            "tangible_book_value_per_share": 4.2,
            "ncav_per_share": None,
        },
        "historical_percentiles": {
            "lookback_years": 5.0,
            "average_percentile": 78.0,
            "composite_implied_price": 200.0,
            "multiples": {
                "P/E": {
                    "current_value": 31.0,
                    "p25": 24.0,
                    "median": 28.0,
                    "p75": 32.0,
                    "percentile": 78.0,
                    "implied_fair_price_at_p25": 170.0,
                    "implied_fair_price_at_median": 200.0,
                    "implied_fair_price_at_p75": 228.0,
                }
            },
        },
        "quarterly_series": [
            {
                "period_end": "2025-12-27",
                "fiscal_label": "2026-Q1",
                "period_type": "Q",
                "revenue": 120_000_000_000.0,
                "gross_profit": 55_000_000_000.0,
                "operating_income": 40_000_000_000.0,
                "net_income": 34_000_000_000.0,
                "cfo": 38_000_000_000.0,
                "capex": 3_000_000_000.0,
                "fcf": 35_000_000_000.0,
                "sbc": 3_000_000_000.0,
                "dividends_paid_common": 3_800_000_000.0,
                "buybacks": 22_000_000_000.0,
                "shares_diluted": 15_000_000_000.0,
                "filed": "2026-01-31",
            },
            {
                "period_end": "2026-03-28",
                "fiscal_label": "2026-Q2",
                "period_type": "Q",
                "revenue": 95_000_000_000.0,
                "gross_profit": 44_000_000_000.0,
                "operating_income": 30_000_000_000.0,
                "net_income": 25_000_000_000.0,
                "cfo": 26_000_000_000.0,
                "capex": 2_500_000_000.0,
                "fcf": 23_500_000_000.0,
                "sbc": 3_000_000_000.0,
                "dividends_paid_common": 3_800_000_000.0,
                "buybacks": 22_000_000_000.0,
                "shares_diluted": 15_000_000_000.0,
                "filed": "2026-05-01",
            },
            {
                "period_end": "2026-06-27",
                "fiscal_label": "2026-Q3",
                "period_type": "Q",
                "revenue": 90_000_000_000.0,
                "gross_profit": 42_000_000_000.0,
                "operating_income": 28_000_000_000.0,
                "net_income": 23_000_000_000.0,
                "cfo": 25_000_000_000.0,
                "capex": 2_500_000_000.0,
                "fcf": 22_500_000_000.0,
                "sbc": 3_000_000_000.0,
                "dividends_paid_common": 3_800_000_000.0,
                "buybacks": 22_000_000_000.0,
                "shares_diluted": 15_000_000_000.0,
                "filed": "2026-08-01",
            },
            {
                "period_end": "2026-09-26",
                "fiscal_label": "2026-Q4",
                "period_type": "Q",
                "is_derived_q4": True,
                "revenue": 100_000_000_000.0,
                "gross_profit": 47_000_000_000.0,
                "operating_income": 32_000_000_000.0,
                "net_income": 26_000_000_000.0,
                "cfo": 27_000_000_000.0,
                "capex": 3_000_000_000.0,
                "fcf": 24_000_000_000.0,
                "sbc": 3_000_000_000.0,
                "dividends_paid_common": 3_800_000_000.0,
                "buybacks": 22_000_000_000.0,
                "shares_diluted": 15_000_000_000.0,
                "filed": "2026-10-30",
            },
        ],
    }


def test_seven_anchors_v11_compat_and_live_reanchor() -> None:
    val = _sample_operating_valuation_v11()
    forensic = {
        "final_quality_score": 86.0,
        "quality_grade": "A",
        "quality": {"dimensions": [{"key": "profitability_moat", "metrics": {"roic_pct": 48.0}}]},
    }
    spot = SpotQuote(
        ticker="AAPL",
        price=250.0,  # live spot moved from 220 -> 250 without re-running Apify!
        as_of="2026-12-26",
        source="yfinance",
        risk_free_rate_10y=0.04,
    )
    consensus = ForwardConsensusData(
        ticker="AAPL",
        forward_eps=8.0,
        forward_pe=31.25,
        ebitda_ttm=140_000_000_000.0,
        target_low=200.0,
        target_median=245.0,
        target_mean=248.0,
        target_high=285.0,
        analyst_count=42,
        source="yfinance",
    )
    peers = [
        PeerSnapshot(ticker="MSFT", forward_pe=30.0, ev_to_ebitda=22.0, source="yfinance"),
        PeerSnapshot(ticker="GOOGL", forward_pe=22.0, ev_to_ebitda=16.0, source="yfinance"),
        PeerSnapshot(ticker="QCOM", forward_pe=18.0, ev_to_ebitda=14.0, source="yfinance"),
        PeerSnapshot(ticker="DELL", forward_pe=14.0, ev_to_ebitda=11.0, source="yfinance"),
        PeerSnapshot(ticker="OUTLIER", forward_pe=-5.0, ev_to_ebitda=500.0, source="yfinance"),  # filtered!
    ]

    peer_comps = compute_peer_comps(
        peers=peers,
        peer_source="preset_catalog",
        industry_group="operating",
        valuation_profile="profitable_compounder",
        valuation_report=val,
        consensus=consensus,
        spot_price=spot.price,
    )
    # Valid Fwd P/E sorted: [14, 18, 22, 30] -> median = 20.0 -> 20 * $8 = $160.0
    assert peer_comps.multiple_stats["Forward P/E"]["count"] == 4
    assert peer_comps.multiple_stats["Forward P/E"]["median"] == 20.0
    assert peer_comps.implied_prices_by_multiple["Forward P/E"]["median"] == 160.0
    assert peer_comps.composite_mid is not None

    cap_eff = compute_capital_efficiency(
        valuation_report=val,
        forensic_report=forensic,
        spot=spot,
        options=ValuationRequestOptions(),
    )
    # Live mcap = 250 * 15B = $3750B; Owner Earnings FCF = $93B -> 2.48%
    assert cap_eff.roic_pct == 48.0
    assert cap_eff.roic_wacc_spread_pp == 39.0
    assert cap_eff.owner_earnings_fcf_yield_pct == 2.48
    # Div = 0.41%, Buybacks = 2.35%, SBC = 0.32% -> additive Net = 2.44%
    assert cap_eff.net_shareholder_yield_pct == 2.44
    # Target yield band with Rf=4.0% -> [5.0%, 6.0%, 7.5%]; OE/sh = 93/15 = $6.20 -> mid = $103.33
    assert cap_eff.implied_price_mid == 103.33

    sotp = SOTPModelPayload(
        segments=[
            SOTPSegment(name="Hardware", metric_type="ebitda", metric_value_musd=90000, multiple_low=12, multiple_mid=15, multiple_high=18),
            SOTPSegment(name="Services", metric_type="ebitda", metric_value_musd=50000, multiple_low=25, multiple_mid=30, multiple_high=35),
        ],
        notes="Hardware + Services",
    )

    ff = synthesize_football_field(
        valuation_report=val,
        forensic_report=forensic,
        spot=spot,
        consensus=consensus,
        peer_comps=peer_comps,
        capital_efficiency=cap_eff,
        sotp=sotp,
        l1_val_cache_hit=True,
        l1_val_fetched_at="2026-12-25T00:00:00Z",
        l2_consensus_cache_hit=False,
        l2_peers_cache_hit=False,
    )

    # 7 core anchors + 1 SOTP = 8 bands
    assert len(ff.bands) == 8
    by_id = {b.anchor_id: b for b in ff.bands}
    assert ff.current_price == 250.0
    assert by_id["anchor_2"].mid == 195.0
    assert by_id["anchor_2"].vs_spot_mid_pct == -22.0  # (195 - 250) / 250 = -22%
    assert by_id["anchor_4"].low == 170.0  # derived from v1.1 multiples fallback
    assert by_id["anchor_4"].high == 228.0
    # SOTP mid EV = 90B*15 + 50B*30 = 2850B; Eq = 2850B - 50B net debt = 2800B; / 15B = $186.67
    assert by_id["anchor_sotp"].mid == 186.67

    fin = build_financials_series(val, forensic)
    assert len(fin.quarterly) == 4
    assert fin.quarterly[0].fiscal_label == "2026-Q4"
    assert fin.quarterly[0].is_derived_q4 is True
    assert fin.quarterly[0].gross_margin_pct == 47.0


def test_financial_residual_income_and_reit_ffo_tracks() -> None:
    # 1. Bank (Residual Income track)
    bank_val = {
        "ticker": "JPM",
        "industry_group": "financial_bank_insurer",
        "valuation_profile": "financial_bank_insurer",
        "valuation_method": "residual_income",
        "currency": "USD",
        "current_price": 210.0,
        "discount_rate": 0.10,
        "implied_growth_or_roe": 0.165,
        "historical_growth_or_roe": 0.15,
        "expectations_gap_pp": 1.5,
        "primary_fair_value": 205.0,
        "floor_value_per_share": 115.0,
        "ev_bridge": {"diluted_shares": 2_800_000_000.0, "net_debt": 0.0},
        "reverse_implied_roe": {"status": "converged", "implied_sustained_roe": 0.165},
        "residual_income": {
            "bvps": 115.0,
            "tbvps": 96.0,
            "ni_no_growth_floor_per_share": 160.0,
            "scenarios": [
                {"label": "bear", "intrinsic_value_per_share": 170.0},
                {"label": "base", "intrinsic_value_per_share": 205.0},
                {"label": "bull", "intrinsic_value_per_share": 240.0},
            ],
        },
        "historical_percentiles": {
            "lookback_years": 5.0,
            "average_percentile": 70.0,
            "composite_implied_price_p25": 165.0,
            "composite_implied_price": 190.0,
            "composite_implied_price_p75": 220.0,
        },
    }
    spot_jpm = SpotQuote(ticker="JPM", price=210.0, as_of="2026-12-26", source="yfinance", risk_free_rate_10y=0.04)
    cons_jpm = ForwardConsensusData(ticker="JPM", forward_eps=18.0, price_to_book=1.83, target_low=190.0, target_median=225.0, target_high=260.0, source="yfinance")
    peers_jpm = [
        PeerSnapshot(ticker="BAC", price_to_book=1.3, forward_pe=12.0, source="yfinance"),
        PeerSnapshot(ticker="WFC", price_to_book=1.5, forward_pe=13.0, source="yfinance"),
    ]
    pc_jpm = compute_peer_comps(
        peers=peers_jpm, peer_source="preset", industry_group="financial_bank_insurer",
        valuation_profile="financial_bank_insurer", valuation_report=bank_val, consensus=cons_jpm, spot_price=210.0,
    )
    assert pc_jpm.primary_multiple_name == "P/B & Forward P/E"
    assert "P/B" in pc_jpm.implied_prices_by_multiple
    ce_jpm = compute_capital_efficiency(valuation_report=bank_val, forensic_report=None, spot=spot_jpm, options=ValuationRequestOptions())
    ff_jpm = synthesize_football_field(
        valuation_report=bank_val, forensic_report=None, spot=spot_jpm, consensus=cons_jpm,
        peer_comps=pc_jpm, capital_efficiency=ce_jpm, sotp=None,
        l1_val_cache_hit=True, l1_val_fetched_at="2026-12-26T00:00:00Z",
        l2_consensus_cache_hit=True, l2_peers_cache_hit=True, l2_spot_cache_hit=True,
    )
    by_id_jpm = {b.anchor_id: b for b in ff_jpm.bands}
    assert "隐含永续 ROE" in by_id_jpm["anchor_1"].headline_metric
    assert by_id_jpm["anchor_2"].mid == 205.0
    assert by_id_jpm["anchor_3"].low == 96.0 and by_id_jpm["anchor_3"].mid == 115.0 and by_id_jpm["anchor_3"].high == 160.0
    assert by_id_jpm["anchor_7"].provenance.cache_layer == "DERIVED"
    assert by_id_jpm["anchor_7"].provenance.cache_hit is True

    # 2. REIT (FFO DCF track)
    reit_val = {
        "ticker": "O",
        "industry_group": "reit",
        "valuation_profile": "reit",
        "valuation_method": "ffo_dcf",
        "currency": "USD",
        "current_price": 56.0,
        "discount_rate": 0.085,
        "implied_growth_or_roe": 0.03,
        "historical_growth_or_roe": 0.035,
        "expectations_gap_pp": -0.5,
        "primary_fair_value": 60.0,
        "floor_value_per_share": 48.0,
        "ev_bridge": {"diluted_shares": 870_000_000.0, "net_debt": 26_000_000_000.0},
        "reverse_ffo": {"status": "converged"},
        "ffo_dcf": {
            "ffo_ttm": 3_600_000_000.0,
            "zero_growth_ffo_floor_per_share": 48.0,
            "scenarios": [
                {"label": "bear", "intrinsic_value_per_share": 52.0},
                {"label": "base", "intrinsic_value_per_share": 60.0},
                {"label": "bull", "intrinsic_value_per_share": 68.0},
            ],
        },
    }
    spot_o = SpotQuote(ticker="O", price=56.0, as_of="2026-12-26", source="yfinance", risk_free_rate_10y=0.04)
    ce_o = compute_capital_efficiency(valuation_report=reit_val, forensic_report=None, spot=spot_o, options=ValuationRequestOptions())
    assert ce_o.ffo_yield_pct is not None and ce_o.ffo_yield_pct > 7.0
    assert ce_o.implied_price_mid is not None and ce_o.implied_price_mid > 60.0


def test_zero_numeric_values_preserved_not_swallowed_by_or() -> None:
    """Legitimate 0.0 values (zero ROIC, zero FCF, zero dividend/buyback) must NOT fall back via `or`."""
    val = {
        "ticker": "ZERO",
        "currency": "USD",
        "current_price": 100.0,
        "discount_rate": 0.10,
        "roic_pct": 25.0,  # stale fallback that must NOT override capital_allocation.roic_pct == 0.0
        "capital_allocation": {
            "roic_pct": 0.0,
            "standard_fcf_yield_pct": 9.9,
            "owner_earnings_fcf_yield_pct": 9.9,
            "dividend_yield_ttm_pct": 3.5,
            "buyback_yield_ttm_pct": 4.0,
        },
        "ev_bridge": {"diluted_shares": 100_000_000.0, "net_debt": 0.0},
        "adjusted_dcf": {
            "standard_fcf_ttm": 0.0,
            "sbc_ttm": 0.0,
            "owner_earnings_fcf_ttm": 0.0,
        },
        "quarterly_series": [
            {"period_end": f"2026-0{i}-30", "fcf": 100.0, "dividends_paid_common": 0.0, "buybacks": 0.0, "sbc": 0.0}
            for i in (1, 2, 3, 4)
        ],
    }
    spot = SpotQuote(ticker="ZERO", price=100.0, risk_free_rate_10y=0.04)
    ce = compute_capital_efficiency(valuation_report=val, forensic_report=None, spot=spot, options=ValuationRequestOptions())
    assert ce.roic_pct == 0.0
    assert ce.roic_wacc_spread_pp == -10.0
    assert ce.standard_fcf_yield_pct == 0.0
    assert ce.owner_earnings_fcf_yield_pct == 0.0
    assert ce.dividend_yield_pct == 0.0
    assert ce.buyback_yield_pct == 0.0
    assert ce.net_shareholder_yield_pct == 0.0


def test_foreign_20f_currency_safety_and_sotp_custom_ev() -> None:
    # 1. Non-USD financialCurrency EBITDA from yfinance must NOT be mixed with USD net_debt / shares!
    val_20f = {
        "ticker": "TSM",
        "currency": "USD",
        "native_currency": "TWD",
        "fx_rate_used": 0.031,
        "ev_bridge": {"diluted_shares": 5_000_000_000.0, "net_debt": -30_000_000_000.0},
        "annual_series": [
            {"period_end": "2025-12-31", "fiscal_label": "FY2025", "period_type": "FY", "revenue": 90_000_000_000.0}
        ],
        "quarterly_series": [],
    }
    forensic_20f = {
        "currency": "TWD",
        "annual_series": [
            {"period_end": "2025-12-31", "fiscal_label": "FY2025", "period_type": "FY", "revenue": 2_900_000_000_000.0}
        ],
        "quarterly_series": [
            {"period_end": "2025-12-31", "fiscal_label": "2025-Q4", "period_type": "Q", "revenue": 800_000_000_000.0}
        ],
    }
    # When valuation has USD annuals, financials must keep USD and NOT leak TWD quarters into USD response!
    fin_usd = build_financials_series(val_20f, forensic_20f)
    assert fin_usd.currency == "USD"
    assert len(fin_usd.annual) == 1 and fin_usd.quarterly == []

    # When valuation has NO series and falls back to forensic, currency must accurately switch to TWD!
    fin_twd = build_financials_series({"currency": "USD", "annual_series": [], "quarterly_series": []}, forensic_20f)
    assert fin_twd.currency == "TWD"
    assert len(fin_twd.annual) == 1

    # Peer comps: consensus.ebitda_ttm in TWD must be ignored when valuation currency is USD
    cons_twd = ForwardConsensusData(
        ticker="TSM",
        forward_eps=9.0,
        ebitda_ttm=2_000_000_000_000.0,  # TWD!
        financial_currency="TWD",
        source="yfinance",
    )
    peers = [PeerSnapshot(ticker="ASML", forward_pe=30.0, ev_to_ebitda=20.0, source="yfinance")]
    pc = compute_peer_comps(
        peers=peers, peer_source="preset", industry_group="operating",
        valuation_profile="profitable_compounder", valuation_report=val_20f, consensus=cons_twd, spot_price=200.0,
    )
    assert "Forward P/E" in pc.implied_prices_by_multiple
    assert "EV/EBITDA" not in pc.implied_prices_by_multiple  # TWD EBITDA blocked from USD EV bridge!

    # 2. SOTP custom_ev must ignore default multiples (10/15/20) and count at exact 1.0x
    sotp = SOTPModelPayload(
        segments=[
            SOTPSegment(
                name="Direct Valuation",
                metric_type="custom_ev",
                metric_value_musd=100_000.0,  # $100B direct EV
                multiple_low=10.0,
                multiple_mid=15.0,
                multiple_high=20.0,
            )
        ]
    )
    from backend.services.valuation_synthesizer import compute_sotp_band
    band = compute_sotp_band(sotp=sotp, valuation_report=val_20f, spot_price=200.0)
    # Equity = 100B - (-30B net_debt) = 130B; / 5B shares = $26.00 (NOT $390!)
    assert band is not None
    assert band.low == 26.0 and band.mid == 26.0 and band.high == 26.0


def test_missing_quarter_date_anchored_yoy_and_qoq() -> None:
    """Missing an intermediate quarter must NOT misalign YoY to 5 quarters prior or compute fake QoQ."""
    val = {
        "currency": "USD",
        "quarterly_series": [
            {"period_end": "2024-12-31", "fiscal_label": "2024-Q4", "period_type": "Q", "revenue": 100.0},
            {"period_end": "2025-03-31", "fiscal_label": "2025-Q1", "period_type": "Q", "revenue": 110.0},
            # 2025-Q2 intentionally MISSING!
            {"period_end": "2025-09-30", "fiscal_label": "2025-Q3", "period_type": "Q", "revenue": 130.0},
            {"period_end": "2025-12-31", "fiscal_label": "2025-Q4", "period_type": "Q", "revenue": 120.0},
            {"period_end": "2026-03-31", "fiscal_label": "2026-Q1", "period_type": "Q", "revenue": 143.0},
        ],
    }
    fin = build_financials_series(val, None)
    by_label = {r.fiscal_label: r for r in fin.quarterly}
    # 2026-Q1 (2026-03-31) must match 2025-Q1 (2025-03-31) -> (143 - 110)/110 = +30.0%, NOT 2024-Q4!
    assert by_label["2026-Q1"].revenue_yoy_pct == 30.0
    # 2025-Q4 (2025-12-31) must match 2024-Q4 (2024-12-31) -> (120 - 100)/100 = +20.0%
    assert by_label["2025-Q4"].revenue_yoy_pct == 20.0
    # 2025-Q3 has a 6-month gap from 2025-Q1 -> QoQ must be None, NOT computed against Q1!
    assert by_label["2025-Q3"].revenue_qoq_pct is None


def test_regime_triggers_direct_and_legacy_fallback() -> None:
    """Verify Build 1.1.3 structured regime_triggers consumption + legacy cached fallback."""
    spot = SpotQuote(ticker="TEST", price=200.0, as_of="2026-12-28", source="yfinance", risk_free_rate_10y=0.04)
    cons = ForwardConsensusData(ticker="TEST", target_low=180.0, target_median=210.0, target_high=240.0, source="yfinance")
    pc = compute_peer_comps(
        peers=[], peer_source="preset", industry_group="operating",
        valuation_profile="profitable_compounder", valuation_report={}, consensus=cons, spot_price=200.0,
    )

    # 1. Direct consumption of Actor Build 1.1.3 structured regime_triggers (all 3 triggers)
    val_v113 = {
        "ticker": "TEST",
        "valuation_method": "dcf",
        "valuation_regime": "EXTREME_EXPECTATIONS_DIVERGENCE",
        "expectations_gap_pp": 48.7,
        "anchor_dispersion_cv": 1.123,
        "reverse_dcf": {"status": "censored_above_max"},
        "cross_validation": {
            "regime": "EXTREME_EXPECTATIONS_DIVERGENCE",
            "anchor_dispersion_cv": 1.123,
            "regime_reason": "Reverse solver hit upper search boundary.",
            "regime_triggers": [
                {"code": "REVERSE_SOLVER_CENSORED_ABOVE_MAX", "metric": "solver_status", "actual": "censored_above_max", "threshold": "search_upper_bound", "message": "Reverse solver hit upper search boundary."},
                {"code": "EXPECTATIONS_GAP_HIGH", "metric": "expectations_gap_pp", "actual": 48.7, "threshold": 12.0, "message": "Gap +48.7pp >= +12.0pp."},
                {"code": "ANCHOR_DISPERSION_HIGH", "metric": "anchor_dispersion_cv", "actual": 1.123, "threshold": 0.65, "message": "CV = 1.123 >= 0.65."},
            ],
        },
    }
    ce = compute_capital_efficiency(valuation_report=val_v113, forensic_report=None, spot=spot, options=ValuationRequestOptions())
    ff_zh = synthesize_football_field(
        valuation_report=val_v113, forensic_report=None, spot=spot, consensus=cons,
        peer_comps=pc, capital_efficiency=ce, sotp=None,
        l1_val_cache_hit=True, l1_val_fetched_at="2026-12-28T00:00:00Z",
        l2_consensus_cache_hit=True, l2_peers_cache_hit=True, l2_spot_cache_hit=True, lang="zh",
    )
    assert [t.code for t in ff_zh.regime_triggers] == [
        "REVERSE_SOLVER_CENSORED_ABOVE_MAX",
        "EXPECTATIONS_GAP_HIGH",
        "ANCHOR_DISPERSION_HIGH",
    ]
    assert ff_zh.anchor_dispersion_cv == 1.123
    assert "超出上限截断" in (ff_zh.regime_reason or "")
    assert "+48.7pp" in (ff_zh.regime_reason or "")
    assert "1.12" in (ff_zh.regime_reason or "")

    # 2. Legacy cached payload (no regime_triggers field, NVDA-like CV-only trigger)
    val_legacy_cv = {
        "ticker": "NVDA",
        "valuation_method": "dcf",
        "valuation_regime": "EXTREME_EXPECTATIONS_DIVERGENCE",
        "expectations_gap_pp": -309.76,
        "anchor_dispersion_cv": 0.925,
        "reverse_dcf": {"status": "converged"},
        "cross_validation": {"regime": "EXTREME_EXPECTATIONS_DIVERGENCE", "anchor_dispersion_cv": 0.925},
    }
    ff_legacy = synthesize_football_field(
        valuation_report=val_legacy_cv, forensic_report=None, spot=spot, consensus=cons,
        peer_comps=pc, capital_efficiency=ce, sotp=None,
        l1_val_cache_hit=True, l1_val_fetched_at="2026-12-28T00:00:00Z",
        l2_consensus_cache_hit=True, l2_peers_cache_hit=True, l2_spot_cache_hit=True, lang="en",
    )
    assert [t.code for t in ff_legacy.regime_triggers] == ["ANCHOR_DISPERSION_HIGH"]
    assert ff_legacy.anchor_dispersion_cv == 0.925
    assert "CV 0.93" in (ff_legacy.regime_reason or "")
