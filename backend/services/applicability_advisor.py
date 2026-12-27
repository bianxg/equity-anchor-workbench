"""Valuation Anchor Applicability & Blind-Spot Diagnosis Engine.

Explicitly tells the analyst:
1. Whether 4+3 anchors are sufficient (mature single-business / banks / REITs / utilities)
2. Where structural blind spots exist (cyclical inflection, multi-segment SOTP,
   early biotech rNPV / resource NAV, or sector-wide valuation bubble)
3. Per-anchor applicability status (`primary` / `secondary` / `caution` / `not_applicable`).
"""

from __future__ import annotations

from typing import Any

from backend.models import (
    AnchorApplicabilityItem,
    ApplicabilityDiagnosis,
    FootballFieldSummary,
    SOTPModelPayload,
)

# SIC prefix helpers for automatic industry blind-spot detection
_BIOTECH_SICS = {"2833", "2834", "2835", "2836"}
_RESOURCE_SIC_PREFIXES = ("10", "12", "13", "14")
_CYCLICAL_SIC_PREFIXES = ("3674", "3559", "33", "37", "44", "45")


def diagnose_applicability(
    *,
    ticker: str,
    valuation_report: dict[str, Any] | None,
    football_field: FootballFieldSummary,
    archetype_tags: list[str],
    sotp_model: SOTPModelPayload | None,
    lang: str = "zh",
) -> ApplicabilityDiagnosis:
    en = lang == "en"
    val = valuation_report or {}
    industry_group = str(val.get("industry_group") or "unknown")
    profile = str(val.get("valuation_profile") or "unknown")
    method = str(val.get("valuation_method") or "skipped")
    sic = str(val.get("sic") or "")
    cv_disp = val.get("anchor_dispersion_cv")
    hist_pct = val.get("historical_avg_percentile")

    tags = set(archetype_tags)
    archetypes: list[str] = []
    missing_anchors: list[str] = []

    is_cyclical = (
        profile == "cyclical_or_volatile"
        or "cyclical_strong" in tags
        or "cyclical_capex_wave" in tags
        or any(sic.startswith(p) for p in _CYCLICAL_SIC_PREFIXES)
    )
    is_multi_segment = "multi_segment" in tags
    is_pre_profit = profile == "growth_pre_profit" or method == "revenue_dcf"
    is_biotech = "biotech_pipeline" in tags or (sic in _BIOTECH_SICS and is_pre_profit)
    is_resource = "resource_nav" in tags or any(sic.startswith(p) for p in _RESOURCE_SIC_PREFIXES)
    is_distressed = profile == "distressed_negative_equity" or method == "diagnostic_only"

    if is_multi_segment:
        archetypes.append("Multi-Segment Conglomerate" if en else "多业务复合巨头")
        if not (sotp_model and sotp_model.segments):
            missing_anchors.append(
                "SOTP sum-of-the-parts anchor (manual editor available below)"
                if en
                else "SOTP 分部加总锚（已在右侧提供手工录入入口）"
            )
    if is_cyclical:
        archetypes.append("Cyclical / CapEx Wave" if en else "强周期 / 资本开支浪潮型")
        missing_anchors.append(
            "Forward earnings inflection check (increase weight on Anchor 6 Forward)"
            if en
            else "周期拐点前瞻盈利验证（请提高锚 6 Forward 权重）"
        )
    if is_biotech:
        archetypes.append("Biotech Pipeline Optionality" if en else "医药管线期权型")
        missing_anchors.append("Risk-adjusted pipeline NPV (rNPV) anchor" if en else "管线风险调整净现值 rNPV 锚")
    if is_resource:
        archetypes.append("Upstream Energy / Resource" if en else "上游能源 / 矿产资源型")
        missing_anchors.append(
            "Reserve Net Asset Value (NAV) anchor (commodity-price sensitive)"
            if en
            else "储量净资产值 NAV 锚（对大宗商品价格敏感）"
        )
    if is_pre_profit:
        archetypes.append("Pre-Profit High-Growth" if en else "尚未稳定盈利成长股")
    if is_distressed:
        archetypes.append("Distressed / Negative Equity" if en else "困境 / 负净资产标的")
    if not archetypes:
        if industry_group == "financial_bank_insurer":
            archetypes.append("Financials / Bank & Insurer (Residual Income)" if en else "传统金融 / 银行保险（剩余收益路由）")
        elif industry_group == "reit":
            archetypes.append("REITs (FFO Discount Route)" if en else "REITs（FFO 折现路由）")
        elif industry_group == "utility":
            archetypes.append("Regulated Utility (Residual Income)" if en else "公用事业（剩余收益路由）")
        else:
            archetypes.append("Mature Single-Business Compounder" if en else "成熟稳健单主业公司")

    # Sector-wide bubble check: peers look cheap/fair while own 5Y percentile & DCF warn expensive
    band_map = {b.anchor_id: b for b in football_field.bands}
    spot = football_field.current_price
    b_dcf = band_map.get("anchor_2")
    b_epv = band_map.get("anchor_3")
    b_peer = band_map.get("anchor_5")

    sector_bubble_warning: str | None = None
    if (
        spot
        and b_peer
        and b_peer.mid
        and b_dcf
        and b_dcf.mid
        and hist_pct is not None
        and hist_pct >= 75.0
        and b_peer.mid >= spot * 0.90
        and spot > b_dcf.mid * 1.25
        and (b_epv is None or b_epv.mid is None or spot > b_epv.mid * 1.40)
    ):
        sector_bubble_warning = (
            f"Sector-wide valuation expansion risk: Peer median implied price (${b_peer.mid:.2f}) appears to support spot (${spot:.2f}), "
            f"but own 5Y historical percentile is {hist_pct:.0f}% and spot sits well above intrinsic DCF Base (${b_dcf.mid:.2f})."
            if en
            else (
                f"警惕行业同步高估：同行中位隐含价 (${b_peer.mid:.2f}) 看似支持当前股价 (${spot:.2f})，"
                f"但自身 5Y 历史分位已达 {hist_pct:.0f}% 且明显高出内在 DCF Base (${b_dcf.mid:.2f})，可能属于整个板块估值扩张。"
            )
        )

    # Build per-anchor applicability matrix
    matrix: list[AnchorApplicabilityItem] = []
    for band in football_field.bands:
        aid = band.anchor_id
        status: str = "primary"
        reason = "Core decision anchor for this profile." if en else "适用且为核心决策参考。"

        if band.mid is None and aid != "anchor_1":
            status = "not_applicable"
            reason = (
                "Required fundamentals missing or model inapplicable; excluded from composite median."
                if en
                else "当前缺少必要基础数据或模型不适用，未参与价格中枢。"
            )
        elif aid == "anchor_1":
            if is_distressed:
                status = "not_applicable"
                reason = (
                    "Negative-equity / distressed profiles cannot reliably back-solve implied growth."
                    if en
                    else "负净资产/困境企业无法可靠反解隐含增速。"
                )
            elif is_cyclical:
                status = "caution"
                reason = (
                    "Peak/trough cyclical base distorts implied growth; cross-check with normalized cash flows."
                    if en
                    else "周期顶/底基数会导致隐含增速失真，需结合周期归一化现金流解读。"
                )
            else:
                status = "primary"
                reason = (
                    "Reveals the exact growth/ROE bet priced in today vs. historical track record."
                    if en
                    else "清晰揭示当前股价隐含的市场增长/ROE 赌注与历史实绩的预期差。"
                )
        elif aid == "anchor_2":
            if is_biotech or is_resource or is_distressed:
                status = "caution"
                reason = (
                    "Cash flows depend heavily on pipeline approval or commodity cycles; treat static DCF as a rough floor."
                    if en
                    else "现金流高度依赖管线审批或大宗周期，静态 DCF 误差大，仅作下限参考。"
                )
            elif is_cyclical:
                status = "secondary"
                reason = (
                    "Sensitive to CapEx waves and cycles; compare Maintenance-CapEx mode and sensitivity heatmaps."
                    if en
                    else "受周期波动与资本开支浪潮影响，建议切换 Maintenance-CapEx 或对比敏感性矩阵。"
                )
            elif is_multi_segment:
                status = "secondary"
                reason = (
                    "Consolidated DCF blends divergent segment growth & margins; cross-check against SOTP."
                    if en
                    else "合并报表综合折现会掩盖各业务增速与利润率差异，建议对照 SOTP。"
                )
            else:
                status = "primary"
                reason = (
                    "SBC-deducted True Owner Earnings DCF (or RI / FFO DCF) serves as the core intrinsic anchor."
                    if en
                    else "扣除 SBC 的真实所有者盈余折现（或金融 RI / REIT FFO），为绝对估值核心尺子。"
                )
        elif aid == "anchor_3":
            if is_pre_profit or is_biotech:
                status = "not_applicable"
                reason = (
                    "Earnings have not yet scaled; zero-growth EPV severely understates asset/pipeline value."
                    if en
                    else "成长期/研发期盈利尚未释放，零增长 EPV 远低于真实资产与管线价值。"
                )
            elif industry_group in ("financial_bank_insurer", "utility"):
                status = "primary"
                reason = (
                    "Book / tangible book value (BVPS/TBVPS) forms the hardest downside floor for financials & utilities."
                    if en
                    else "净资产（BVPS/TBVPS）为金融/公用事业最硬的下行安全垫。"
                )
            else:
                status = "primary"
                reason = (
                    "Zero-growth earnings power floor; measures how much growth premium is embedded in spot price."
                    if en
                    else "剥离未来成长预期后的盈利能力底线，衡量股价中包含多少成长溢价。"
                )
        elif aid == "anchor_4":
            if is_cyclical:
                status = "caution"
                reason = (
                    "Cyclicals exhibit the classic 'low P/E at cycle peak' trap; historical multiples can mislead."
                    if en
                    else "强周期股常见‘高PE买、低PE卖’陷阱，自身历史分位易在周期顶点显得‘很便宜’。"
                )
            elif is_pre_profit:
                status = "secondary"
                reason = (
                    "Rapid business-model evolution; reference EV/Sales history selectively."
                    if en
                    else "商业模式演变快，仅参考 EV/Sales 历史区间。"
                )
            else:
                status = "primary"
                reason = (
                    "Zero-lookahead 5Y valuation range aligned to SEC filing dates shows longitudinal valuation position."
                    if en
                    else "零前视财报披露日对齐的 5Y 估值分布，准确刻画自身纵向贵贱位置。"
                )
        elif aid == "anchor_5":
            if is_multi_segment:
                status = "caution"
                reason = (
                    "Multi-segment conglomerates lack pure-play peers; pair peer medians with SOTP."
                    if en
                    else "多业务巨头缺乏完全可比单一同行，同行中位数需结合 SOTP 修正。"
                )
            elif sector_bubble_warning:
                status = "caution"
                reason = (
                    "Whole sector looks stretched; appearing cheap vs. peers does not imply absolute margin of safety."
                    if en
                    else "板块整体可能偏贵，同行便宜不代表绝对安全。"
                )
            else:
                status = "primary"
                reason = (
                    "Horizontal comparison against 3–5 core peers checks relative mispricing."
                    if en
                    else "横向对比 3–5 家核心同行，校验相对定价是否偏离行业中枢。"
                )
        elif aid == "anchor_6":
            if is_cyclical or is_pre_profit:
                status = "primary"
                reason = (
                    "Critical forward ruler during cyclical inflections or rapid growth to offset backward-looking filings."
                    if en
                    else "强周期拐点与高成长阶段最关键的前瞻尺子，弥补历史财报滞后性。"
                )
            else:
                status = "primary"
                reason = (
                    "Incorporates NTM Wall Street consensus to cross-check historical filing anchors."
                    if en
                    else "引入未来 12 个月华尔街一致预期，与历史财报四锚形成前瞻交叉验证。"
                )
        elif aid == "anchor_7":
            if industry_group == "financial_bank_insurer":
                status = "secondary"
                reason = (
                    "Traditional ROIC/FCF Yield does not apply to banks/insurers; focus on dividend + buyback net yield."
                    if en
                    else "金融股不适用传统 ROIC/FCF Yield，重点关注股息+回购净股东回报率。"
                )
            elif is_pre_profit:
                status = "caution"
                reason = (
                    "FCF is not yet sustainably positive; focus on tracking SBC dilution drag."
                    if en
                    else "自由现金流尚未转正，暂重点追踪 SBC 稀释拖累。"
                )
            else:
                status = "primary"
                reason = (
                    "Evaluates capital allocation via ROIC–WACC spread and true SBC-adjusted shareholder return yield."
                    if en
                    else "以 ROIC-WACC 价差与扣除 SBC 后的真实股东回报率检验资本配置效率。"
                )
        elif aid == "anchor_sotp":
            status = "primary"
            reason = (
                "Custom segment-level SOTP valuation closing the conglomerate consolidation blind spot."
                if en
                else "针对多业务结构手工拆分的分部加总估值，补齐合并报表盲区。"
            )

        # Sync back onto the UnifiedAnchorBand for frontend badge rendering
        band.applicability = status  # type: ignore[assignment]
        band.applicability_note = reason
        matrix.append(
            AnchorApplicabilityItem(
                anchor_id=aid,
                anchor_name=f"{band.anchor_num} · {band.name}",
                status=status,  # type: ignore[assignment]
                reason=reason,
            )
        )

    # Determine overall verdict level
    if is_biotech or is_resource or is_distressed or is_pre_profit:
        verdict_level = "structural_gap"
        verdict_title = (
            "Structural Valuation Blind Spot (Specialized Anchor Needed)"
            if en
            else "存在结构性估值盲区（需补充行业专用锚）"
        )
        summary = (
            f"{ticker} fits [{ ' / '.join(archetypes) }]. Standard 4+3 anchors cannot fully capture pipeline optionality or reserve value; "
            f"missing: {'; '.join(missing_anchors) or 'specialized sector valuation anchor'}. Lean on peer EV/Sales, forward consensus, and custom models."
            if en
            else (
                f"{ticker} 属于「{' / '.join(archetypes)}」，常规 4+3 锚无法完全覆盖其核心期权/储量价值，"
                f"缺失：{'; '.join(missing_anchors) or '专用行业估值锚'}。建议以同行 EV/Sales、前瞻预期与手工模型为主。"
            )
        )
    elif is_multi_segment and not (sotp_model and sotp_model.segments):
        verdict_level = "needs_supplement"
        verdict_title = "Add SOTP Breakdown Recommended" if en else "建议补齐 SOTP 分部估值锚"
        summary = (
            f"{ticker} is a multi-segment conglomerate. The 7 anchors establish a consolidated baseline, "
            "but segment margin and growth divergence make adding a manual SOTP breakdown strongly recommended."
            if en
            else (
                f"{ticker} 为多业务复合巨头，历史财报四锚 + 横向/前瞻补充锚已给出整体轮廓，"
                "但不同业务利润率差异大，强烈建议在下方补充 SOTP 分部估值以消除合并口径偏差。"
            )
        )
    elif is_cyclical or sector_bubble_warning or (cv_disp is not None and float(cv_disp) >= 0.65):
        verdict_level = "needs_supplement"
        verdict_title = (
            "Cross-Check Forward Consensus & Cycle Position"
            if en
            else "需重点结合前瞻预期与周期位置判断"
        )
        summary = (
            f"{ticker} shows [{ ' / '.join(archetypes) }] traits with notable dispersion across anchors. "
            "Avoid relying solely on trailing TTM multiples; focus on Anchor 6 (Forward Consensus), Anchor 2 sensitivity heatmaps, and Anchor 7 capital returns."
            if en
            else (
                f"{ticker} 呈现「{' / '.join(archetypes)}」特征，各锚点间存在一定分歧。"
                "请避免单看静态 TTM 倍数，重点对照锚 6（Forward 一致预期）、锚 2 敏感性矩阵与锚 7 资本回报率。"
            )
        )
    else:
        verdict_level = "sufficient"
        verdict_title = (
            "7-Anchor Framework Highly Applicable"
            if en
            else "七锚体系高度适用（可形成闭环决策）"
        )
        summary = (
            f"{ticker} fits [{ ' / '.join(archetypes) }] with a clear earnings model. "
            "Anchors 1–4 map expectations, intrinsic value, asset floor, and 5Y history, while Anchors 5–7 add peer comps, forward consensus, and true shareholder yield."
            if en
            else (
                f"{ticker} 属于「{' / '.join(archetypes)}」，业务结构与盈利模式清晰。"
                "锚 1–4 完整刻画预期/内在价值/安全底线/历史位置，锚 5–7 补齐同行横向、前瞻一致预期与真实股东回报。"
            )
        )

    return ApplicabilityDiagnosis(
        verdict_level=verdict_level,
        verdict_title=verdict_title,
        summary=summary,
        detected_archetypes=archetypes,
        missing_specialized_anchors=missing_anchors,
        sector_bubble_warning=sector_bubble_warning,
        anchor_matrix=matrix,
    )
