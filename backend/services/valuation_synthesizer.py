"""7-Anchor Valuation Synthesizer & Zero-Apify Live Spot Re-Anchoring Engine.

Unifies:
- Anchor 1: Reverse Expectations (Implied CAGR / Implied ROE / Implied FFO CAGR)
- Anchor 2: Forward Intrinsic Model (SBC-Adjusted DCF / Residual Income / FFO DCF)
- Anchor 3: Zero-Growth / Asset Floor (EPV / BVPS / TBVPS / NCAV)
- Anchor 4: Own 5Y Zero-Lookahead Historical Percentiles (P25 / Median / P75)
- Anchor 5: Peer Comps Horizontal Anchor (Forward P/E, EV/EBITDA, EV/Sales, P/B)
- Anchor 6: Forward Consensus Anchor (Analyst Targets + Forward EPS x Reference Multiples)
- Anchor 7: Capital Efficiency & True Shareholder Return Anchor (ROIC-WACC + Net Shareholder Yield + Cash Yield Price Band)
- Optional SOTP: Manual Sum-of-the-Parts Segment Valuation Band
"""

from __future__ import annotations

import math
import statistics
from typing import Any

from backend.models import (
    CapitalEfficiencySummary,
    FootballFieldSummary,
    ForwardConsensusData,
    PeerCompsSummary,
    PeerGrowthFit,
    PeerSnapshot,
    Provenance,
    RegimeTriggerItem,
    SOTPModelPayload,
    SpotQuote,
    UnifiedAnchorBand,
    ValuationRequestOptions,
    utc_now_iso,
)


def _f(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        x = float(val)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _first_not_none(*vals: Any) -> Any:
    """Return the first value that is not None (preserves legitimate 0.0 numeric values)."""
    for v in vals:
        if v is not None:
            return v
    return None


def _r2(val: float | None) -> float | None:
    return round(val, 2) if val is not None and math.isfinite(val) else None


def _pct_vs_spot(target: float | None, spot: float | None) -> float | None:
    if target is None or spot is None or spot <= 0:
        return None
    return round((target - spot) / spot * 100.0, 1)


def _percentile(sorted_vals: list[float], p: float) -> float | None:
    """Linear-interpolated percentile (0 <= p <= 1) on non-empty sorted list."""
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return sorted_vals[0]
    pos = (n - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def _clean_positive_multiples(values: list[float | None], *, lo: float = 0.2, hi: float = 200.0) -> list[float]:
    return sorted(v for v in values if v is not None and lo <= v <= hi)


def _extract_shares_and_net_debt(valuation_report: dict[str, Any] | None) -> tuple[float | None, float]:
    ev = (valuation_report or {}).get("ev_bridge") or {}
    shares = _f(ev.get("diluted_shares"))
    net_debt = _f(ev.get("net_debt"))
    if net_debt is None:
        total_debt = _f(ev.get("total_debt")) or 0.0
        total_cash = _f(ev.get("total_cash")) or 0.0
        pref = _f(ev.get("preferred_stock")) or 0.0
        nci = _f(ev.get("noncontrolling_interest")) or 0.0
        if ev:
            net_debt = total_debt + pref + nci - total_cash
        else:
            net_debt = 0.0
    return shares, net_debt


def _ttm_sum_from_series(valuation_report: dict[str, Any] | None, field: str) -> float | None:
    qs = (valuation_report or {}).get("quarterly_series") or []
    vals = [_f(q.get(field)) for q in qs[-4:]]
    if len(vals) == 4 and all(v is not None for v in vals):
        return sum(v for v in vals if v is not None)
    annuals = (valuation_report or {}).get("annual_series") or []
    if annuals:
        return _f(annuals[-1].get(field))
    return None


def compute_pe_growth_fit(
    *,
    peers: list[PeerSnapshot],
    target_ticker: str | None,
    consensus: ForwardConsensusData,
    spot_price: float | None,
) -> PeerGrowthFit | None:
    """Compute OLS regression of Forward P/E on revenue growth (pp) across peers (+ target).

    Prefers true forward +1y consensus revenue growth; falls back to trailing YoY growth
    only when +1y is absent, tagging `growth_basis` transparently.
    """
    points: list[dict[str, Any]] = []
    used_trailing = False

    def _add_point(sym: str, fpe: float | None, g_fwd: float | None, g_trail: float | None, is_target: bool) -> None:
        nonlocal used_trailing
        if fpe is None or not (0.5 <= fpe <= 200.0):
            return
        if g_fwd is not None:
            g = g_fwd
            basis = "forward_next_y"
        elif g_trail is not None:
            g = g_trail
            basis = "trailing"
            used_trailing = True
        else:
            return
        if not (-50.0 <= g <= 150.0):
            return
        points.append(
            {
                "ticker": sym,
                "forward_pe": round(fpe, 2),
                "growth_pct": round(g, 2),
                "basis": basis,
                "is_target": is_target,
            }
        )

    tgt_sym = target_ticker.strip().upper() if target_ticker else None
    for p in peers:
        if tgt_sym and p.ticker.upper() == tgt_sym:
            continue
        _add_point(p.ticker, p.forward_pe, p.revenue_growth_next_y_pct, p.revenue_growth_pct, False)

    if tgt_sym:
        live_fpe = (
            spot_price / consensus.forward_eps
            if (spot_price and spot_price > 0 and consensus.forward_eps and consensus.forward_eps > 0)
            else consensus.forward_pe
        )
        _add_point(
            tgt_sym,
            live_fpe,
            consensus.revenue_growth_next_y_pct,
            consensus.revenue_growth_est_pct,
            True,
        )

    if len(points) < 3:
        return None

    xs = [float(pt["growth_pct"]) for pt in points]
    ys = [float(pt["forward_pe"]) for pt in points]
    n = len(points)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-12:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    slope = sxy / sxx
    intercept = my - slope * mx
    r2 = (sxy * sxy) / (sxx * syy) if syy > 1e-12 else None

    return PeerGrowthFit(
        slope=round(slope, 3),
        intercept=round(intercept, 2),
        r2=round(max(0.0, min(1.0, r2)), 3) if r2 is not None else None,
        n=n,
        growth_basis="mixed_with_trailing" if used_trailing else "forward_next_y",
        points=points,
    )


def compute_peer_comps(
    *,
    peers: list[PeerSnapshot],
    peer_source: str,
    industry_group: str,
    valuation_profile: str,
    valuation_report: dict[str, Any] | None,
    consensus: ForwardConsensusData,
    spot_price: float | None,
    target_ticker: str | None = None,
    lang: str = "zh",
) -> PeerCompsSummary:
    """Compute Anchor 5 horizontal peer multiples and implied per-share price bands."""
    shares, net_debt = _extract_shares_and_net_debt(valuation_report)

    # Pick industry-appropriate primary multiples
    if industry_group == "financial_bank_insurer":
        multiple_specs = [
            ("price_to_book", "P/B", "equity", 0.2, 25.0),
            ("forward_pe", "Forward P/E", "equity", 2.0, 80.0),
        ]
        primary_label = "P/B & Forward P/E"
    elif valuation_profile == "growth_pre_profit":
        multiple_specs = [
            ("ev_to_sales", "EV/Sales", "ev", 0.3, 60.0),
            ("forward_pe", "Forward P/E", "equity", 3.0, 150.0),
        ]
        primary_label = "EV/Sales"
    else:
        multiple_specs = [
            ("forward_pe", "Forward P/E", "equity", 3.0, 120.0),
            ("ev_to_ebitda", "EV/EBITDA", "ev", 2.0, 80.0),
            ("ev_to_sales", "EV/Sales", "ev", 0.3, 50.0),
        ]
        primary_label = "Forward P/E & EV/EBITDA"

    multiple_stats: dict[str, dict[str, float | int | None]] = {}
    implied_by_mult: dict[str, dict[str, float | None]] = {}

    # Gather target company's own denominator metrics for bridging
    fwd_eps = consensus.forward_eps
    if fwd_eps is None and spot_price and consensus.forward_pe and consensus.forward_pe > 0:
        fwd_eps = spot_price / consensus.forward_pe

    # Prefer valuation_report's currency-aligned SEC EBITDA (already FX-converted to USD for 20-F)
    # before falling back to consensus.ebitda_ttm (which may be in native financialCurrency!).
    val_currency = str((valuation_report or {}).get("currency") or "USD").upper()
    cons_fin_cur = str(consensus.financial_currency or "").upper() or None
    ebitda_ttm: float | None = None
    if valuation_report:
        op_ttm = _ttm_sum_from_series(valuation_report, "operating_income")
        da_ttm = _ttm_sum_from_series(valuation_report, "depreciation_amortization")
        if op_ttm is not None and da_ttm is not None:
            ebitda_ttm = op_ttm + abs(da_ttm)
    if ebitda_ttm is None and consensus.ebitda_ttm is not None:
        # Guard against mixing non-USD native financialCurrency EBITDA with USD net_debt / shares
        if cons_fin_cur is None or cons_fin_cur == val_currency:
            ebitda_ttm = consensus.ebitda_ttm

    rev_ttm = _ttm_sum_from_series(valuation_report, "revenue")
    bvps = None
    ri = (valuation_report or {}).get("residual_income") or {}
    if _f(ri.get("bvps")) is not None:
        bvps = _f(ri.get("bvps"))
    elif spot_price and consensus.price_to_book and consensus.price_to_book > 0:
        bvps = spot_price / consensus.price_to_book

    lows: list[float] = []
    mids: list[float] = []
    highs: list[float] = []

    for field, label, kind, lo_b, hi_b in multiple_specs:
        clean = _clean_positive_multiples([getattr(p, field) for p in peers], lo=lo_b, hi=hi_b)
        if not clean:
            continue
        p25 = _percentile(clean, 0.25)
        med = _percentile(clean, 0.50)
        p75 = _percentile(clean, 0.75)
        multiple_stats[label] = {
            "count": len(clean),
            "p25": _r2(p25),
            "median": _r2(med),
            "p75": _r2(p75),
            "min": _r2(clean[0]),
            "max": _r2(clean[-1]),
        }

        def _implied_price(mult: float | None) -> float | None:
            if mult is None or mult <= 0:
                return None
            if field == "forward_pe" and fwd_eps and fwd_eps > 0:
                return _r2(mult * fwd_eps)
            if field == "price_to_book" and bvps and bvps > 0:
                return _r2(mult * bvps)
            if kind == "ev" and shares and shares > 0:
                base = ebitda_ttm if field == "ev_to_ebitda" else rev_ttm
                if base and base > 0:
                    eq_val = mult * base - net_debt
                    if eq_val > 0:
                        return _r2(eq_val / shares)
            return None

        imp_lo = _implied_price(p25)
        imp_mid = _implied_price(med)
        imp_hi = _implied_price(p75)
        if imp_mid is not None:
            implied_by_mult[label] = {"p25": imp_lo, "median": imp_mid, "p75": imp_hi}
            # Exclude EV/Sales from composite if Forward P/E or EV/EBITDA already succeeded for profitable operating firms
            use_in_composite = not (
                field == "ev_to_sales"
                and valuation_profile != "growth_pre_profit"
                and ("Forward P/E" in implied_by_mult or "EV/EBITDA" in implied_by_mult)
            )
            if use_in_composite:
                if imp_lo is not None:
                    lows.append(imp_lo)
                mids.append(imp_mid)
                if imp_hi is not None:
                    highs.append(imp_hi)

    comp_lo = _r2(statistics.median(lows)) if lows else None
    comp_mid = _r2(statistics.median(mids)) if mids else None
    comp_hi = _r2(statistics.median(highs)) if highs else None

    en = lang == "en"
    note = (
        (
            f"Implied per-share value from {len(peers)} peers ({', '.join(p.ticker for p in peers)}) using {primary_label} P25/Median/P75."
            if en
            else f"基于 {len(peers)} 家同行（{', '.join(p.ticker for p in peers)}）的 {primary_label} P25/中位数/P75 反推每股价值。"
        )
        if comp_mid is not None
        else (
            "Peer multiples or matching target denominator (Forward EPS / EBITDA / BVPS) unavailable."
            if en
            else "同行倍数或本标的对应分母（Forward EPS / EBITDA / BVPS）缺失，暂无法合成同行隐含价。"
        )
    )

    pe_growth_fit = compute_pe_growth_fit(
        peers=peers,
        target_ticker=target_ticker,
        consensus=consensus,
        spot_price=spot_price,
    )

    return PeerCompsSummary(
        peers=peers,
        peer_tickers=[p.ticker for p in peers],
        peer_source=peer_source,
        primary_multiple_name=primary_label,
        multiple_stats=multiple_stats,
        implied_prices_by_multiple=implied_by_mult,
        composite_low=comp_lo,
        composite_mid=comp_mid,
        composite_high=comp_hi,
        pe_growth_fit=pe_growth_fit,
        note=note,
    )


def compute_capital_efficiency(
    *,
    valuation_report: dict[str, Any] | None,
    forensic_report: dict[str, Any] | None,
    spot: SpotQuote,
    options: ValuationRequestOptions,
    lang: str = "zh",
) -> CapitalEfficiencySummary:
    """Compute Anchor 7 (ROIC-WACC spread, FCF yields, Net Shareholder Yield, & Cash Yield price band).

    Uses Valuation Actor v1.2 `capital_allocation` when available, gracefully deriving
    any missing fields from v1.1 payloads and ALWAYS re-anchoring market yields to live spot price.
    """
    val = valuation_report or {}
    cap_alloc = val.get("capital_allocation") or {}
    adj = val.get("adjusted_dcf") or {}
    ev = val.get("ev_bridge") or {}
    ffo = val.get("ffo_dcf") or {}

    shares, net_debt = _extract_shares_and_net_debt(val)
    spot_price = _first_not_none(spot.price, _f(val.get("current_price")))
    live_mcap = (
        spot_price * shares
        if (spot_price is not None and spot_price > 0 and shares is not None and shares > 0)
        else _first_not_none(spot.market_cap, _f(val.get("market_cap")))
    )
    live_ev = (live_mcap + net_debt) if (live_mcap is not None) else _f(val.get("enterprise_value"))

    # ROIC & WACC (use _first_not_none so legitimate 0.0% is never treated as missing!)
    roic_pct = _first_not_none(_f(cap_alloc.get("roic_pct")), _f(val.get("roic_pct")))
    if roic_pct is None and forensic_report:
        dims = ((forensic_report.get("quality") or {}).get("dimensions")) or []
        for d in dims:
            if d.get("key") == "profitability_moat":
                roic_pct = _f((d.get("metrics") or {}).get("roic_pct"))
                break

    discount_rate = _f(val.get("discount_rate"))
    wacc_pct = round(discount_rate * 100.0, 2) if discount_rate is not None else None
    roic_spread = (
        round(roic_pct - wacc_pct, 2)
        if (roic_pct is not None and wacc_pct is not None)
        else _f(cap_alloc.get("roic_vs_wacc_spread_pp"))
    )

    # Cash flows (TTM)
    std_fcf = _first_not_none(_f(adj.get("standard_fcf_ttm")), _ttm_sum_from_series(val, "fcf"))
    sbc_ttm = _first_not_none(_f(adj.get("sbc_ttm")), _ttm_sum_from_series(val, "sbc"))
    oe_fcf = _f(adj.get("owner_earnings_fcf_ttm"))
    if oe_fcf is None and std_fcf is not None:
        oe_fcf = std_fcf - abs(sbc_ttm if sbc_ttm is not None else 0.0)
    maint_fcf = _f(adj.get("owner_earnings_maint_ttm"))
    ffo_ttm = _f(ffo.get("ffo_ttm"))

    def _yield(cf: float | None, denom: float | None) -> float | None:
        if cf is None or denom is None or denom <= 0:
            return None
        return round(cf / denom * 100.0, 2)

    std_fcf_y = _first_not_none(_yield(std_fcf, live_mcap), _f(cap_alloc.get("standard_fcf_yield_pct")))
    oe_fcf_y = _first_not_none(_yield(oe_fcf, live_mcap), _f(cap_alloc.get("owner_earnings_fcf_yield_pct")))
    maint_fcf_y = _first_not_none(_yield(maint_fcf, live_mcap), _f(cap_alloc.get("maint_fcf_yield_pct")))
    ev_fcf_y = _first_not_none(
        _yield(oe_fcf if oe_fcf is not None else std_fcf, live_ev),
        _f(cap_alloc.get("ev_fcf_yield_pct")),
    )
    ffo_y = _first_not_none(_yield(ffo_ttm, live_mcap), _f(cap_alloc.get("ffo_yield_pct")))

    # Shareholder return yield: Dividends + Buybacks - SBC dilution drag
    div_ttm = _ttm_sum_from_series(val, "dividends_paid_common")
    bb_ttm = _ttm_sum_from_series(val, "buybacks")
    div_y = _yield(abs(div_ttm), live_mcap) if div_ttm is not None else _f(cap_alloc.get("dividend_yield_ttm_pct"))
    bb_y = _yield(abs(bb_ttm), live_mcap) if bb_ttm is not None else _f(cap_alloc.get("buyback_yield_ttm_pct"))
    sbc_drag = _yield(abs(sbc_ttm), live_mcap) if sbc_ttm is not None else _f(cap_alloc.get("sbc_dilution_drag_pct"))

    gross_sy: float | None = None
    if div_y is not None or bb_y is not None:
        gross_sy = round((div_y if div_y is not None else 0.0) + (bb_y if bb_y is not None else 0.0), 2)
    else:
        gross_sy = _f(cap_alloc.get("gross_shareholder_yield_pct"))

    net_sy: float | None = None
    if gross_sy is not None:
        net_sy = round(gross_sy - (sbc_drag if sbc_drag is not None else 0.0), 2)
    else:
        net_sy = _f(cap_alloc.get("net_shareholder_yield_pct"))

    # Price-axis mapping for Anchor 7: True Owner Earnings per share / Target Yield Band
    rf = _first_not_none(spot.risk_free_rate_10y, _f((val.get("market_data") or {}).get("risk_free_rate")), 0.0425)
    if options.target_fcf_yield_mid is not None:
        y_mid = options.target_fcf_yield_mid
        y_low_price_yield = min(y_mid + 0.015, 0.25)  # higher required yield -> lower price
        y_high_price_yield = max(y_mid - 0.010, 0.015)  # lower required yield -> higher price
    else:
        # Default: [Rf + 3.5%, Rf + 2.0%, Rf + 1.0%]
        y_low_price_yield = rf + 0.035
        y_mid = rf + 0.020
        y_high_price_yield = rf + 0.010

    # Choose cash flow per share (Owner Earnings FCF for operating, FFO for REIT)
    cf_for_band = oe_fcf if (oe_fcf is not None and oe_fcf > 0) else (ffo_ttm if (ffo_ttm and ffo_ttm > 0) else None)
    oe_per_share = round(cf_for_band / shares, 3) if (cf_for_band and shares and shares > 0) else None

    imp_low = _r2(oe_per_share / y_low_price_yield) if (oe_per_share and oe_per_share > 0) else None
    imp_mid = _r2(oe_per_share / y_mid) if (oe_per_share and oe_per_share > 0) else None
    imp_high = _r2(oe_per_share / y_high_price_yield) if (oe_per_share and oe_per_share > 0) else None

    return CapitalEfficiencySummary(
        roic_pct=_r2(roic_pct),
        wacc_pct=_r2(wacc_pct),
        roic_wacc_spread_pp=_r2(roic_spread),
        standard_fcf_yield_pct=_r2(std_fcf_y),
        owner_earnings_fcf_yield_pct=_r2(oe_fcf_y),
        maint_fcf_yield_pct=_r2(maint_fcf_y),
        ev_fcf_yield_pct=_r2(ev_fcf_y),
        ffo_yield_pct=_r2(ffo_y),
        dividend_yield_pct=_r2(div_y),
        buyback_yield_pct=_r2(bb_y),
        sbc_dilution_drag_pct=_r2(sbc_drag),
        gross_shareholder_yield_pct=_r2(gross_sy),
        net_shareholder_yield_pct=_r2(net_sy),
        owner_earnings_per_share=oe_per_share,
        target_yield_band_pct=[
            round(y_high_price_yield * 100.0, 2),
            round(y_mid * 100.0, 2),
            round(y_low_price_yield * 100.0, 2),
        ],
        implied_price_low=imp_low,
        implied_price_mid=imp_mid,
        implied_price_high=imp_high,
        source_note=(
            (
                f"Target true cash yield band {round(y_high_price_yield*100,2)}%–{round(y_low_price_yield*100,2)}% "
                f"(10Y Treasury {round(rf*100,2)}%), yields re-anchored to live spot."
            )
            if lang == "en"
            else (
                f"目标真实现金回报率带 {round(y_high_price_yield*100,2)}%–{round(y_low_price_yield*100,2)}%"
                f"（基准 10Y 美债 {round(rf*100,2)}%），已按现价实时重算各项收益率。"
            )
        ),
    )


def compute_sotp_band(
    *,
    sotp: SOTPModelPayload | None,
    valuation_report: dict[str, Any] | None,
    spot_price: float | None,
    lang: str = "zh",
) -> UnifiedAnchorBand | None:
    if not sotp or not sotp.segments:
        return None
    shares, net_debt = _extract_shares_and_net_debt(valuation_report)
    if not shares or shares <= 0:
        return None

    ev_low = 0.0
    ev_mid = 0.0
    ev_high = 0.0
    for seg in sotp.segments:
        val_usd = seg.metric_value_musd * 1_000_000.0
        if seg.metric_type == "custom_ev":
            # Direct EV input: always count at 1.0x so default multiples (10/15/20) never inflate it
            ev_low += val_usd
            ev_mid += val_usd
            ev_high += val_usd
        else:
            ev_low += val_usd * seg.multiple_low
            ev_mid += val_usd * seg.multiple_mid
            ev_high += val_usd * seg.multiple_high

    eq_low = max(ev_low - net_debt, 0.0)
    eq_mid = max(ev_mid - net_debt, 0.0)
    eq_high = max(ev_high - net_debt, 0.0)
    p_low = _r2(eq_low / shares)
    p_mid = _r2(eq_mid / shares)
    p_high = _r2(eq_high / shares)

    en = lang == "en"
    return UnifiedAnchorBand(
        anchor_id="anchor_sotp",
        anchor_num="SOTP" if en else "补充 SOTP",
        name="Sum-of-the-Parts (SOTP)" if en else "分部加总估值 (SOTP)",
        category="sotp",
        low=p_low,
        mid=p_mid,
        high=p_high,
        vs_spot_mid_pct=_pct_vs_spot(p_mid, spot_price),
        applicability="primary",
        applicability_note=(
            "User-defined segment sum minus net debt divided by diluted shares."
            if en
            else "用户自定义多业务分部加总，扣减净债务后除以稀释股数。"
        ),
        headline_metric=(
            (f"{len(sotp.segments)} segments · Mid ${p_mid}" if p_mid else "SOTP Model")
            if en
            else (f"{len(sotp.segments)} 个分部 · 中枢 ${p_mid}" if p_mid else "SOTP 分部模型")
        ),
        sub_detail=sotp.notes or ("Manual SOTP valuation" if en else "手工分部估值"),
        provenance=Provenance(
            source="User Manual SOTP Model",
            as_of=utc_now_iso()[:10],
            cache_layer="USER_MANUAL",
            cache_hit=True,
            formula=(
                "SUM(Segment Metric × Multiple[Low/Mid/High]) − Net Debt ÷ Diluted Shares"
                if en
                else "SUM(分部指标 × 倍数[Low/Mid/High]) − 净债务 ÷ 稀释股数"
            ),
            raw_inputs={
                "segments": [s.model_dump() for s in sotp.segments],
                "net_debt_usd": net_debt,
                "diluted_shares": shares,
            },
        ),
    )


def synthesize_football_field(
    *,
    valuation_report: dict[str, Any] | None,
    forensic_report: dict[str, Any] | None,
    spot: SpotQuote,
    consensus: ForwardConsensusData,
    peer_comps: PeerCompsSummary,
    capital_efficiency: CapitalEfficiencySummary,
    sotp: SOTPModelPayload | None,
    l1_val_cache_hit: bool,
    l1_val_fetched_at: str | None,
    l2_consensus_cache_hit: bool,
    l2_peers_cache_hit: bool,
    l2_spot_cache_hit: bool = False,
    lang: str = "zh",
) -> FootballFieldSummary:
    """Assemble all 7 valuation anchors (+ optional SOTP) onto a single per-share price axis."""
    en = lang == "en"
    val = valuation_report or {}
    spot_price = spot.price or _f(val.get("current_price"))
    price_as_of = spot.as_of or (val.get("market_data") or {}).get("price_as_of")
    price_source = spot.source if spot.price is not None else (val.get("market_data") or {}).get("price_source")
    as_of_filing = val.get("as_of_filing_date") or (forensic_report or {}).get("as_of_filing_date")
    method = str(val.get("valuation_method") or "skipped")
    val_fetched = l1_val_fetched_at or val.get("generated_at") or utc_now_iso()

    bands: list[UnifiedAnchorBand] = []

    # ------------------------------------------------------------------
    # Anchor 1: Market-Implied Expectations (Reverse DCF / Implied ROE / Implied FFO)
    # ------------------------------------------------------------------
    implied_g = _f(val.get("implied_growth_or_roe"))
    hist_g = _f(val.get("historical_growth_or_roe"))
    exp_gap = _f(val.get("expectations_gap_pp"))
    rev_raw = val.get("reverse_dcf") or val.get("reverse_implied_roe") or val.get("reverse_ffo") or {}
    is_roe = method == "residual_income"
    metric_word = (
        ("Implied Terminal ROE" if is_roe else ("Implied FFO CAGR" if method == "ffo_dcf" else "Implied 5Y FCF CAGR"))
        if en
        else ("隐含永续 ROE" if is_roe else ("隐含 FFO CAGR" if method == "ffo_dcf" else "隐含 5Y FCF CAGR"))
    )

    if implied_g is not None:
        imp_str = f"{implied_g * 100:.1f}%"
        hist_str = f"{hist_g * 100:.1f}%" if hist_g is not None else "N/A"
        gap_str = f"{exp_gap:+.1f}pp" if exp_gap is not None else "N/A"
        a1_headline = (
            f"{metric_word} {imp_str} vs Hist {hist_str} ({gap_str})"
            if en
            else f"{metric_word} {imp_str} vs 历史 {hist_str} ({gap_str})"
        )
    else:
        a1_headline = (
            f"{metric_word}: did not converge or insufficient data"
            if en
            else f"{metric_word}: 无法收敛或数据不足"
        )

    solver_status_map = (
        {
            "converged": "Converged",
            "censored_below_min": "Censored below min",
            "censored_above_max": "Censored above max",
            "not_applicable": "N/A",
            "missing_input": "Missing input",
        }
        if en
        else {
            "converged": "已收敛",
            "censored_below_min": "低于下限截断",
            "censored_above_max": "超出上限截断",
            "not_applicable": "不适用",
            "missing_input": "缺少输入",
        }
    )
    st_raw = str(rev_raw.get("status") or "N/A")
    st_lbl = solver_status_map.get(st_raw, st_raw)

    # Anchor 1 sits at current price (what market is pricing in); no fake interval bar,
    # kept as an expectations-card anchor so Football Field focuses price bars cleanly.
    bands.append(
        UnifiedAnchorBand(
            anchor_id="anchor_1",
            anchor_num="Anchor 1" if en else "锚 1",
            name="Market-Implied (Reverse)" if en else "市场隐含预期 (Reverse)",
            category="expectations",
            low=_r2(spot_price),
            mid=_r2(spot_price),
            high=_r2(spot_price),
            vs_spot_mid_pct=0.0 if spot_price else None,
            headline_metric=a1_headline,
            sub_detail=str(
                rev_raw.get("note")
                or (
                    f"Solver: {st_lbl} · Discount rate {(_f(val.get('discount_rate')) or 0)*100:.2f}%"
                    if en
                    else f"求解状态: {st_lbl} · 折现率 {(_f(val.get('discount_rate')) or 0)*100:.2f}%"
                )
            ),
            provenance=Provenance(
                source="Apify:sec-reverse-dcf-valuation (SEC EDGAR XBRL)",
                as_of=as_of_filing,
                fetched_at=val_fetched,
                cache_layer="L1_FUNDAMENTAL",
                cache_hit=l1_val_cache_hit,
                formula=(
                    "Bisection solver finding implied growth or ROE equating model value to current market cap / EV"
                    if en
                    else "二分法反解使模型估值等于当前市值/EV 所需的隐含增速或 ROE"
                ),
                raw_inputs={
                    "implied_growth_or_roe": implied_g,
                    "historical_growth_or_roe": hist_g,
                    "expectations_gap_pp": exp_gap,
                    "discount_rate": _f(val.get("discount_rate")),
                    "solver_status": rev_raw.get("status"),
                },
            ),
        )
    )

    # ------------------------------------------------------------------
    # Anchor 2: Forward Intrinsic Value Model (Bear / Base / Bull)
    # ------------------------------------------------------------------
    model_block = (
        val.get("residual_income")
        if method == "residual_income"
        else (val.get("ffo_dcf") if method == "ffo_dcf" else val.get("adjusted_dcf"))
    ) or {}
    scenarios = model_block.get("scenarios") or []
    bear_v = next((_f(s.get("intrinsic_value_per_share")) for s in scenarios if s.get("label") == "bear"), None)
    base_v = next((_f(s.get("intrinsic_value_per_share")) for s in scenarios if s.get("label") == "base"), None) or _f(val.get("primary_fair_value"))
    bull_v = next((_f(s.get("intrinsic_value_per_share")) for s in scenarios if s.get("label") == "bull"), None)
    a2_name = (
        (
            "Residual Income Intrinsic (RI)"
            if method == "residual_income"
            else ("REIT FFO DCF Value" if method == "ffo_dcf" else "True Owner FCF DCF (ex-SBC)")
        )
        if en
        else (
            "剩余收益内在价值 (RI)"
            if method == "residual_income"
            else ("REIT FFO 折现价值" if method == "ffo_dcf" else "真实现金流 DCF (SBC扣减)")
        )
    )
    sbc_haircut = _f(val.get("sbc_haircut_pct"))
    a2_sub = (
        f"Bear ${bear_v:.2f} / Base ${base_v:.2f} / Bull ${bull_v:.2f}"
        if (bear_v and base_v and bull_v)
        else ("Intrinsic valuation model" if en else "内在价值折现模型")
    )
    if sbc_haircut is not None:
        a2_sub += f" · SBC haircut {sbc_haircut:.1f}%" if en else f" · SBC折价 {sbc_haircut:.1f}%"

    # Single-stage Justified P/B = (ROE - g) / (Ke - g) comparison for residual-income financials
    justified_pb: float | None = None
    actual_pb: float | None = None
    if method == "residual_income":
        ri_bvps = _f(model_block.get("bvps"))
        ri_roe = _first_not_none(
            _f(model_block.get("sustainable_roe")),
            _f(model_block.get("roe")),
            _f(val.get("historical_growth_or_roe")),
        )
        ri_ke = _first_not_none(_f(model_block.get("cost_of_equity")), _f(val.get("discount_rate")))
        ri_g = _first_not_none(_f(model_block.get("terminal_growth")), 0.025)
        if ri_roe is not None and ri_roe > 1.5:
            ri_roe /= 100.0
        if ri_ke is not None and ri_ke > 1.0:
            ri_ke /= 100.0
        if ri_g is not None and ri_g > 0.5:
            ri_g /= 100.0
        if ri_roe is not None and ri_ke is not None and ri_g is not None and ri_roe > ri_g and (ri_ke - ri_g) >= 0.005:
            justified_pb = round((ri_roe - ri_g) / (ri_ke - ri_g), 2)
        if consensus.price_to_book is not None and consensus.price_to_book > 0:
            actual_pb = round(consensus.price_to_book, 2)
        elif spot_price and ri_bvps and ri_bvps > 0:
            actual_pb = round(spot_price / ri_bvps, 2)
        if justified_pb is not None:
            pb_cmp = f"Justified P/B {justified_pb:.2f}x"
            if actual_pb is not None:
                pb_cmp += f" vs Actual {actual_pb:.2f}x" if en else f" vs 实际 {actual_pb:.2f}x"
            a2_sub += f" · {pb_cmp}" if en else f" · 合理P/B {justified_pb:.2f}x" + (f" vs 实际 {actual_pb:.2f}x" if actual_pb is not None else "")

    ev_shares, _ = _extract_shares_and_net_debt(val)
    share_check: dict[str, Any] = {}
    if ev_shares and ev_shares > 0 and consensus.implied_shares_outstanding and consensus.implied_shares_outstanding > 0:
        diff_pct = (consensus.implied_shares_outstanding - ev_shares) / ev_shares * 100.0
        share_check = {
            "actor_diluted_shares": round(ev_shares, 0),
            "yahoo_implied_shares": round(consensus.implied_shares_outstanding, 0),
            "diff_pct": round(diff_pct, 2),
        }

    bands.append(
        UnifiedAnchorBand(
            anchor_id="anchor_2",
            anchor_num="Anchor 2" if en else "锚 2",
            name=a2_name,
            category="intrinsic",
            low=_r2(bear_v),
            mid=_r2(base_v),
            high=_r2(bull_v),
            vs_spot_mid_pct=_pct_vs_spot(base_v, spot_price),
            headline_metric=f"Base ${base_v:.2f}" if base_v else ("N/A" if en else "不适用/缺失"),
            sub_detail=a2_sub,
            provenance=Provenance(
                source="Apify:sec-reverse-dcf-valuation (SEC EDGAR XBRL)",
                as_of=as_of_filing,
                fetched_at=val_fetched,
                cache_layer="L1_FUNDAMENTAL",
                cache_hit=l1_val_cache_hit,
                formula=(
                    f"Two-stage DCF ({method}) · Basis={model_block.get('cash_flow_basis', method)} · Terminal={model_block.get('terminal_method', 'gordon')}"
                    if en
                    else f"两阶段折现 ({method}) · 口径={model_block.get('cash_flow_basis', method)} · 终值={model_block.get('terminal_method', 'gordon')}"
                ),
                raw_inputs={
                    "bear": bear_v,
                    "base": base_v,
                    "bull": bull_v,
                    "discount_rate": _f(val.get("discount_rate")),
                    "sbc_haircut_pct": sbc_haircut,
                    "sbc_treatment": model_block.get("sbc_treatment"),
                    "capex_basis": model_block.get("capex_basis"),
                    **({"justified_pb": justified_pb, "actual_pb": actual_pb} if justified_pb is not None else {}),
                    **({"share_count_check": share_check} if share_check else {}),
                },
            ),
        )
    )

    # ------------------------------------------------------------------
    # Anchor 3: Zero-Growth / Asset Floor (EPV / BVPS / TBVPS / NCAV)
    # ------------------------------------------------------------------
    epv = val.get("epv_floor") or {}
    ri_block = val.get("residual_income") or {}
    ffo_block = val.get("ffo_dcf") or {}

    floor_mid = _f(val.get("floor_value_per_share"))
    if method == "residual_income":
        f_tbv = _f(ri_block.get("tbvps"))
        f_bv = _f(ri_block.get("bvps"))
        f_ni = _f(ri_block.get("ni_no_growth_floor_per_share"))
        cands = [x for x in (f_tbv, f_bv, f_ni) if x is not None and x > 0]
        floor_lo = min(cands) if cands else floor_mid
        floor_hi = max(cands) if cands else floor_mid
        floor_mid = f_bv or floor_mid
        a3_name = "Zero-Excess / Book Floor (BV/TBV)" if en else "零超额/净资产底线 (BV/TBV)"
        a3_formula = (
            "TBVPS / BVPS / (Normalized NI ÷ Ke) zero-excess return floor"
            if en
            else "TBVPS / BVPS / (Normalized NI ÷ Ke) 零超额收益底线"
        )
    elif method == "ffo_dcf":
        f_z = _f(ffo_block.get("zero_growth_ffo_floor_per_share"))
        floor_lo = floor_mid = floor_hi = f_z or floor_mid
        a3_name = "Zero-Growth FFO Floor" if en else "零增长 FFO 底线"
        a3_formula = (
            "TTM FFO ÷ Cost of Equity (zero-growth perpetuity floor)"
            if en
            else "TTM FFO ÷ Cost of Equity (零增长永续底线)"
        )
    else:
        f_epv = _f(epv.get("epv_per_share")) or floor_mid
        f_tbv = _f(epv.get("tangible_book_value_per_share"))
        f_ncav = _f(epv.get("ncav_per_share"))
        pos_assets = [x for x in (f_ncav, f_tbv, f_epv) if x is not None and x > 0]
        floor_lo = min(pos_assets) if pos_assets else f_epv
        floor_mid = f_epv
        floor_hi = max(pos_assets) if pos_assets else f_epv
        a3_name = "Zero-Growth Floor (EPV/TBV)" if en else "零增长盈利底线 (EPV/TBV)"
        a3_formula = (
            "Greenwald EPV = (Normalized NOPAT ÷ WACC − Net Debt) ÷ Shares, alongside TBVPS/NCAV"
            if en
            else "Greenwald EPV = (Normalized NOPAT ÷ WACC − 净债务) ÷ 股数，辅以 TBVPS/NCAV"
        )

    bands.append(
        UnifiedAnchorBand(
            anchor_id="anchor_3",
            anchor_num="Anchor 3" if en else "锚 3",
            name=a3_name,
            category="floor",
            low=_r2(floor_lo),
            mid=_r2(floor_mid),
            high=_r2(floor_hi),
            vs_spot_mid_pct=_pct_vs_spot(floor_mid, spot_price),
            headline_metric=(
                (f"Floor ${floor_mid:.2f}" if floor_mid else "N/A / Negative")
                if en
                else (f"底线 ${floor_mid:.2f}" if floor_mid else "不适用/负值")
            ),
            sub_detail=(
                (
                    f"Growth premium in spot {((spot_price - floor_mid)/spot_price*100):.1f}%"
                    if en
                    else f"现价含成长溢价 {((spot_price - floor_mid)/spot_price*100):.1f}%"
                )
                if (spot_price and floor_mid and spot_price > 0)
                else ("Zero-growth safety floor" if en else "零增长安全边际底线")
            ),
            provenance=Provenance(
                source="Apify:sec-reverse-dcf-valuation (SEC EDGAR XBRL)",
                as_of=as_of_filing,
                fetched_at=val_fetched,
                cache_layer="L1_FUNDAMENTAL",
                cache_hit=l1_val_cache_hit,
                formula=a3_formula,
                raw_inputs={
                    "epv_per_share": _f(epv.get("epv_per_share")),
                    "tbvps": _f(epv.get("tangible_book_value_per_share")) or _f(ri_block.get("tbvps")),
                    "bvps": _f(ri_block.get("bvps")),
                    "ncav_per_share": _f(epv.get("ncav_per_share")),
                },
            ),
        )
    )

    # ------------------------------------------------------------------
    # Anchor 4: Own 5Y Zero-Lookahead Historical Percentiles (P25 / Med / P75)
    # ------------------------------------------------------------------
    hp = val.get("historical_percentiles") or {}
    h_p25 = _f(hp.get("composite_implied_price_p25"))
    h_med = _f(hp.get("composite_implied_price")) or _f(val.get("historical_median_implied_price"))
    h_p75 = _f(hp.get("composite_implied_price_p75"))
    h_avg_pct = _f(hp.get("average_percentile")) or _f(val.get("historical_avg_percentile"))

    # Backward compatibility with v1.1 where composite p25/p75 might not be populated
    if (h_p25 is None or h_p75 is None) and isinstance(hp.get("multiples"), dict):
        p25s = [_f(m.get("implied_fair_price_at_p25")) for m in hp["multiples"].values() if isinstance(m, dict)]
        p75s = [_f(m.get("implied_fair_price_at_p75")) for m in hp["multiples"].values() if isinstance(m, dict)]
        p25s_c = [x for x in p25s if x is not None and x > 0]
        p75s_c = [x for x in p75s if x is not None and x > 0]
        if h_p25 is None and p25s_c:
            h_p25 = statistics.median(p25s_c)
        if h_p75 is None and p75s_c:
            h_p75 = statistics.median(p75s_c)

    bands.append(
        UnifiedAnchorBand(
            anchor_id="anchor_4",
            anchor_num="Anchor 4" if en else "锚 4",
            name="Own 5Y Historical Range" if en else "自身 5Y 历史分位区间",
            category="historical",
            low=_r2(h_p25),
            mid=_r2(h_med),
            high=_r2(h_p75),
            vs_spot_mid_pct=_pct_vs_spot(h_med, spot_price),
            headline_metric=(
                (
                    f"5Y Avg Pct {h_avg_pct:.0f}% · Mid ${h_med:.2f}"
                    if (h_avg_pct is not None and h_med is not None)
                    else (f"Mid ${h_med:.2f}" if h_med else "Insufficient history")
                )
                if en
                else (
                    f"5Y 均值分位 {h_avg_pct:.0f}% · 中位价 ${h_med:.2f}"
                    if (h_avg_pct is not None and h_med is not None)
                    else (f"中位价 ${h_med:.2f}" if h_med else "历史数据不足")
                )
            ),
            sub_detail=(
                f"Zero-lookahead SEC filing-date aligned ({hp.get('lookback_years', 5)}Y P25–P75)"
                if en
                else f"零前视财报披露日锚定 ({hp.get('lookback_years', 5)}Y P25–P75)"
            ),
            provenance=Provenance(
                source="Apify:sec-reverse-dcf-valuation (SEC + 5Y Monthly Split-Adjusted)",
                as_of=as_of_filing,
                fetched_at=val_fetched,
                cache_layer="L1_FUNDAMENTAL",
                cache_hit=l1_val_cache_hit,
                formula=(
                    "Aligns 5Y monthly split-adjusted prices to actual SEC filed dates; maps multiple P25/Median/P75 to implied price"
                    if en
                    else "以 SEC 财报实际 filed 日期对齐 5Y 月度复权股价，取各倍数 P25/中位数/P75 反推每股价格"
                ),
                raw_inputs={
                    "average_percentile": h_avg_pct,
                    "multiples": {
                        k: {
                            "current": m.get("current_value"),
                            "p25": m.get("p25"),
                            "median": m.get("median"),
                            "p75": m.get("p75"),
                            "percentile": m.get("percentile"),
                        }
                        for k, m in (hp.get("multiples") or {}).items()
                        if isinstance(m, dict)
                    },
                },
            ),
        )
    )

    # ------------------------------------------------------------------
    # Anchor 5: Peer Comps Horizontal Anchor
    # ------------------------------------------------------------------
    bands.append(
        UnifiedAnchorBand(
            anchor_id="anchor_5",
            anchor_num="Anchor 5" if en else "锚 5",
            name="Peer Comps (Horizontal)" if en else "横向同行可比锚 (Peers)",
            category="peer",
            low=peer_comps.composite_low,
            mid=peer_comps.composite_mid,
            high=peer_comps.composite_high,
            vs_spot_mid_pct=_pct_vs_spot(peer_comps.composite_mid, spot_price),
            headline_metric=(
                (
                    f"Peer median implied ${peer_comps.composite_mid:.2f} ({len(peer_comps.peers)} peers)"
                    if peer_comps.composite_mid
                    else "Peer comps unavailable"
                )
                if en
                else (
                    f"同行中位隐含 ${peer_comps.composite_mid:.2f} ({len(peer_comps.peers)} 家)"
                    if peer_comps.composite_mid
                    else "同行可比数据缺失"
                )
            ),
            sub_detail=peer_comps.note,
            provenance=Provenance(
                source=f"Multi-source Peers ({peer_comps.peer_source})",
                as_of=spot.as_of,
                fetched_at=utc_now_iso(),
                cache_layer="L2_MARKET_DAILY",
                cache_hit=l2_peers_cache_hit,
                formula=(
                    f"Peer {peer_comps.primary_multiple_name} P25/Median/P75 × target fundamentals (less net debt ÷ shares for EV multiples)"
                    if en
                    else f"取同行 {peer_comps.primary_multiple_name} 的 P25/Median/P75 × 本标的对应基本面（EV 倍数扣除净债务后除以股数）"
                ),
                raw_inputs={
                    "peer_tickers": peer_comps.peer_tickers,
                    "multiple_stats": peer_comps.multiple_stats,
                    "implied_prices_by_multiple": peer_comps.implied_prices_by_multiple,
                },
            ),
        )
    )

    # ------------------------------------------------------------------
    # Anchor 6: Forward Consensus Anchor (Analyst Targets + Forward EPS x Ref PE)
    # ------------------------------------------------------------------
    t_low = consensus.target_low
    t_mid = consensus.target_median or consensus.target_mean
    t_high = consensus.target_high
    # Cross-check: Forward EPS * own 5Y median PE (if available)
    own_pe_med = _f(((hp.get("multiples") or {}).get("P/E") or {}).get("median"))
    fwd_eps_x_own_pe = _r2(consensus.forward_eps * own_pe_med) if (consensus.forward_eps and consensus.forward_eps > 0 and own_pe_med and own_pe_med > 0) else None
    live_fwd_pe = _r2(spot_price / consensus.forward_eps) if (spot_price and consensus.forward_eps and consensus.forward_eps > 0) else _r2(consensus.forward_pe)

    a6_parts: list[str] = []
    if live_fwd_pe is not None:
        a6_parts.append(f"Fwd P/E {live_fwd_pe:.1f}x")
    if consensus.forward_eps is not None:
        a6_parts.append(f"Fwd EPS ${consensus.forward_eps:.2f}")
    if consensus.analyst_count:
        a6_parts.append(f"{consensus.analyst_count} analysts" if en else f"{consensus.analyst_count} 位分析师")
    if fwd_eps_x_own_pe is not None:
        a6_parts.append(
            f"Fwd EPS×5Y Med PE=${fwd_eps_x_own_pe:.2f}"
            if en
            else f"Fwd EPS×5Y中位PE=${fwd_eps_x_own_pe:.2f}"
        )

    bands.append(
        UnifiedAnchorBand(
            anchor_id="anchor_6",
            anchor_num="Anchor 6" if en else "锚 6",
            name="Forward Consensus" if en else "前瞻一致预期 (Consensus)",
            category="forward",
            low=_r2(t_low),
            mid=_r2(t_mid),
            high=_r2(t_high),
            vs_spot_mid_pct=_pct_vs_spot(t_mid, spot_price),
            headline_metric=(
                (
                    f"Target ${t_mid:.2f}" + (f" (Fwd P/E {live_fwd_pe:.1f}x)" if live_fwd_pe else "")
                    if t_mid
                    else (f"Fwd P/E {live_fwd_pe:.1f}x" if live_fwd_pe else "Consensus unavailable")
                )
                if en
                else (
                    f"一致目标价 ${t_mid:.2f}" + (f" (Fwd P/E {live_fwd_pe:.1f}x)" if live_fwd_pe else "")
                    if t_mid
                    else (f"Fwd P/E {live_fwd_pe:.1f}x" if live_fwd_pe else "一致预期缺失")
                )
            ),
            sub_detail=" · ".join(a6_parts) if a6_parts else ("Wall Street forward consensus" if en else "华尔街前瞻一致预期"),
            provenance=Provenance(
                source=consensus.source,
                as_of=consensus.as_of,
                fetched_at=consensus.fetched_at,
                cache_layer="L2_MARKET_DAILY",
                cache_hit=l2_consensus_cache_hit,
                formula=(
                    "12M analyst target Low/Median(Mean)/High cross-checked with Forward EPS × own 5Y median P/E"
                    if en
                    else "分析师 12M 目标价 Low/Median(Mean)/High，辅以 Forward EPS × 自身5Y中位 P/E 交叉校验"
                ),
                fallback_chain=consensus.fallback_chain,
                raw_inputs={
                    "target_low": t_low,
                    "target_mean": consensus.target_mean,
                    "target_median": consensus.target_median,
                    "target_high": t_high,
                    "forward_eps": consensus.forward_eps,
                    "live_forward_pe": live_fwd_pe,
                    "fwd_eps_x_own_5y_pe": fwd_eps_x_own_pe,
                    "analyst_count": consensus.analyst_count,
                    "recommendation": consensus.recommendation_key,
                },
            ),
        )
    )

    # ------------------------------------------------------------------
    # Anchor 7: Capital Efficiency & Net Shareholder Return Yield Anchor
    # ------------------------------------------------------------------
    a7_parts: list[str] = []
    if capital_efficiency.roic_pct is not None:
        a7_parts.append(f"ROIC {capital_efficiency.roic_pct:.1f}%")
    if capital_efficiency.roic_wacc_spread_pp is not None:
        a7_parts.append(f"ROIC-WACC {capital_efficiency.roic_wacc_spread_pp:+.1f}pp")
    if capital_efficiency.owner_earnings_fcf_yield_pct is not None:
        a7_parts.append(
            f"True FCF Yield {capital_efficiency.owner_earnings_fcf_yield_pct:.2f}%"
            if en
            else f"真实FCF收益率 {capital_efficiency.owner_earnings_fcf_yield_pct:.2f}%"
        )
    if capital_efficiency.net_shareholder_yield_pct is not None:
        a7_parts.append(
            f"Net Yield {capital_efficiency.net_shareholder_yield_pct:+.2f}%"
            if en
            else f"净股东回报 {capital_efficiency.net_shareholder_yield_pct:+.2f}%"
        )

    bands.append(
        UnifiedAnchorBand(
            anchor_id="anchor_7",
            anchor_num="Anchor 7" if en else "锚 7",
            name="Capital Efficiency & Yield" if en else "资本效率与股东回报锚",
            category="capital_yield",
            low=capital_efficiency.implied_price_low,
            mid=capital_efficiency.implied_price_mid,
            high=capital_efficiency.implied_price_high,
            vs_spot_mid_pct=_pct_vs_spot(capital_efficiency.implied_price_mid, spot_price),
            headline_metric=" · ".join(a7_parts[:2]) if a7_parts else ("Capital efficiency & cash yield" if en else "资本效率与现金回报"),
            sub_detail=" · ".join(a7_parts[2:]) if len(a7_parts) > 2 else capital_efficiency.source_note,
            provenance=Provenance(
                source="SEC XBRL Capital Allocation + Live Spot Re-anchor",
                as_of=price_as_of or as_of_filing,
                fetched_at=spot.fetched_at,
                cache_layer="DERIVED",
                cache_hit=bool(l1_val_cache_hit and l2_spot_cache_hit),
                formula=(
                    "True Owner Earnings/Share ÷ Target Cash Yield Band [Rf+3.5%, Rf+2.0%, Rf+1.0%]; Net Yield = Div + Buyback − SBC Dilution"
                    if en
                    else "True Owner Earnings / Share ÷ 目标现金回报率带 [Rf+3.5%, Rf+2.0%, Rf+1.0%]；净股东回报 = 股息率 + 回购率 − SBC稀释拖累"
                ),
                raw_inputs=capital_efficiency.model_dump(),
            ),
        )
    )

    # Optional SOTP Band
    sotp_band = compute_sotp_band(sotp=sotp, valuation_report=val, spot_price=spot_price, lang=lang)
    if sotp_band is not None:
        bands.append(sotp_band)

    # ------------------------------------------------------------------
    # Aggregate across valid price bands (excluding Anchor 1 spot marker)
    # ------------------------------------------------------------------
    price_bands = [b for b in bands if b.anchor_id != "anchor_1" and b.mid is not None and b.mid > 0]
    mids = [b.mid for b in price_bands if b.mid is not None]
    lows = [b.low for b in price_bands if b.low is not None and b.low > 0]
    highs = [b.high for b in price_bands if b.high is not None and b.high > 0]

    all_low = _r2(min(lows)) if lows else (_r2(min(mids)) if mids else None)
    all_med = _r2(statistics.median(mids)) if mids else None
    all_high = _r2(max(highs)) if highs else (_r2(max(mids)) if mids else None)

    # Identify which two rulers disagree the most
    div_note = ""
    if len(price_bands) >= 2:
        sorted_by_mid = sorted(price_bands, key=lambda b: float(b.mid or 0.0))
        lowest_b = sorted_by_mid[0]
        highest_b = sorted_by_mid[-1]
        if lowest_b.mid and highest_b.mid and lowest_b.mid > 0:
            spread_ratio = (highest_b.mid - lowest_b.mid) / lowest_b.mid * 100.0
            if spread_ratio >= 50.0:
                div_note = (
                    f"Key divergence: [{highest_b.name}] (${highest_b.mid:.2f}) sits {spread_ratio:.0f}% above "
                    f"[{lowest_b.name}] (${lowest_b.mid:.2f}); verify which underlying assumption drives the gap."
                    if en
                    else (
                        f"核心分歧：【{highest_b.name}】(${highest_b.mid:.2f}) 显著高于"
                        f"【{lowest_b.name}】(${lowest_b.mid:.2f})，相差 {spread_ratio:.0f}%，需重点辨别驱动逻辑。"
                    )
                )
            else:
                div_note = (
                    f"Tight anchor convergence: midpoints cluster between [{lowest_b.name}] (${lowest_b.mid:.2f}) "
                    f"and [{highest_b.name}] (${highest_b.mid:.2f})."
                    if en
                    else (
                        f"多锚收敛度良好：区间分布在【{lowest_b.name}】(${lowest_b.mid:.2f}) 至"
                        f"【{highest_b.name}】(${highest_b.mid:.2f}) 之间。"
                    )
                )

    cv = val.get("cross_validation") or {}
    regime = str(val.get("valuation_regime") or cv.get("regime") or "INCOMPLETE_ANCHORS")
    disp_cv = _first_not_none(_f(val.get("anchor_dispersion_cv")), _f(cv.get("anchor_dispersion_cv")))

    # Consume structured `regime_triggers` from sec-reverse-dcf-valuation (Build 1.1.3+),
    # with deterministic fallback for older cached payloads & demo snapshots.
    triggers: list[RegimeTriggerItem] = []
    raw_triggers = cv.get("regime_triggers")
    if isinstance(raw_triggers, list) and raw_triggers:
        for item in raw_triggers:
            if isinstance(item, dict) and item.get("code"):
                triggers.append(
                    RegimeTriggerItem(
                        code=str(item["code"]),
                        metric=str(item["metric"]) if item.get("metric") is not None else None,
                        actual=item.get("actual"),
                        threshold=item.get("threshold"),
                        message=str(item.get("message") or ""),
                    )
                )
    elif regime == "EXTREME_EXPECTATIONS_DIVERGENCE":
        if st_raw == "censored_above_max":
            triggers.append(
                RegimeTriggerItem(
                    code="REVERSE_SOLVER_CENSORED_ABOVE_MAX",
                    metric="solver_status",
                    actual="censored_above_max",
                    threshold="search_upper_bound",
                    message="Reverse solver hit upper search boundary (censored_above_max).",
                )
            )
        elif st_raw == "censored_below_min":
            triggers.append(
                RegimeTriggerItem(
                    code="REVERSE_SOLVER_CENSORED_BELOW_MIN",
                    metric="solver_status",
                    actual="censored_below_min",
                    threshold="search_lower_bound",
                    message="Reverse solver hit lower search boundary (censored_below_min).",
                )
            )
        if exp_gap is not None and exp_gap >= 12.0:
            triggers.append(
                RegimeTriggerItem(
                    code="EXPECTATIONS_GAP_HIGH",
                    metric="expectations_gap_pp",
                    actual=round(exp_gap, 2),
                    threshold=12.0,
                    message=f"Implied expectations exceed history by {exp_gap:+.1f}pp (>= +12.0pp).",
                )
            )
        if disp_cv is not None and disp_cv >= 0.65:
            triggers.append(
                RegimeTriggerItem(
                    code="ANCHOR_DISPERSION_HIGH",
                    metric="anchor_dispersion_cv",
                    actual=round(disp_cv, 3),
                    threshold=0.65,
                    message=f"Independent anchors diverge sharply (CV = {disp_cv:.3f} >= 0.65).",
                )
            )

    regime_reason = cv.get("regime_reason")
    if triggers and (not raw_triggers or not en):
        localized_parts: list[str] = []
        for t in triggers:
            if t.code == "REVERSE_SOLVER_CENSORED_ABOVE_MAX":
                localized_parts.append(
                    "Reverse solver hit upper bound (censored_above_max)" if en else "反向求解触及上限边界 (超出上限截断)"
                )
            elif t.code == "REVERSE_SOLVER_CENSORED_BELOW_MIN":
                localized_parts.append(
                    "Reverse solver hit lower bound (censored_below_min)" if en else "反向求解触及下限边界 (低于下限截断)"
                )
            elif t.code == "EXPECTATIONS_GAP_HIGH":
                act = _f(t.actual)
                thr = _f(t.threshold) or 12.0
                act_s = f"{act:+.1f}pp" if act is not None else str(t.actual)
                localized_parts.append(
                    f"Expectations gap {act_s} >= +{thr:.0f}pp" if en else f"预期差 {act_s}（≥ +{thr:.0f}pp）"
                )
            elif t.code == "ANCHOR_DISPERSION_HIGH":
                act = _f(t.actual)
                thr = _f(t.threshold) or 0.65
                act_s = f"{act:.2f}" if act is not None else str(t.actual)
                localized_parts.append(
                    f"Anchor dispersion CV {act_s} >= {thr:.2f}" if en else f"三锚离散度 CV {act_s}（≥ {thr:.2f}）"
                )
            elif t.message:
                localized_parts.append(t.message)
        if localized_parts:
            regime_reason = (" · " if not en else "; ").join(localized_parts)

    return FootballFieldSummary(
        current_price=_r2(spot_price),
        price_as_of=price_as_of,
        price_source=price_source,
        currency=str(val.get("currency") or spot.currency or "USD"),
        bands=bands,
        all_anchors_low=all_low,
        all_anchors_median=all_med,
        all_anchors_high=all_high,
        vs_median_pct=_pct_vs_spot(all_med, spot_price),
        fifty_two_week_low=_r2(consensus.fifty_two_week_low),
        fifty_two_week_high=_r2(consensus.fifty_two_week_high),
        max_divergence_note=div_note,
        valuation_regime=regime,
        regime_reason=regime_reason,
        regime_triggers=triggers,
        anchor_dispersion_cv=round(disp_cv, 3) if disp_cv is not None else None,
    )
