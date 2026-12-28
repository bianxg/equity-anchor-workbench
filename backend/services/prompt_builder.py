"""Anti-hallucination Markdown Prompt Builder for manual copy-paste to external AI models."""

from __future__ import annotations

from typing import Any

import httpx

from backend.config import Settings
from backend.models import (
    EarningsCardRecord,
    EcosystemItemRecord,
    PromptBuildRequest,
    StockWorkbenchResponse,
)
from backend.proxy_env import httpx_proxy_url


def _fmt_num(val: float | None, suffix: str = "", prefix: str = "", decimals: int = 2) -> str:
    if val is None:
        return "N/A"
    return f"{prefix}{val:,.{decimals}f}{suffix}"


def _fmt_musd(val: float | None) -> str:
    if val is None:
        return "N/A"
    return f"${val / 1e6:,.1f}M"


TEMPLATE_HEADERS: dict[str, tuple[str, str]] = {
    "decision": (
        "深度投资决策与估值锚定分析",
        """你是一位严谨的机构级买方基本面研究总监。请严格基于下方提供的精确结构化数据（含来源与日期），对标的进行独立、客观的投资决策分析。

**严格防幻觉规则：**
1. 严禁自行编造、篡改或重新估算下方未提供的历史财务数字；引用数据时必须保留对应口径与日期。
2. 如数据标注缺失或存在估值盲区（如缺 SOTP / rNPV / NAV），必须明确指出信息缺口，不得拍脑袋补全。
3. 请重点输出：
   - **一、生意质地与排雷结论**：结合五维质量分、F-Score、M-Score、Z''-Score 与红旗项，判断护城河是否稳固、财报含金量如何。
   - **二、七锚估值碰撞与分歧拆解**：为什么不同尺子（隐含预期 vs DCF vs EPV vs 历史分位 vs 同行 vs Forward vs 股东回报）存在价差？市场当前在赌什么核心假设？
   - **三、适用场景边界检查**：哪些锚对该标的失效？应赋予哪两把尺子最高权重？
   - **四、关键证伪条件与买卖赔率区间**：给出「理想击球区 / 观察持有区 / 减仓警示区」的逻辑依据，以及未来 2–4 个季度最需要跟踪的 3 个证伪指标。""",
    ),
    "bear_skeptic": (
        "做空/排雷质疑者视角（Red Team Challenge）",
        """你是一位极其苛刻的机构做空与风控质疑官（Bear Skeptic）。请严格基于下方精确数据源，专门寻找该标的的多头盲区、估值陷阱与财务隐患。

**严格防幻觉规则：**
1. 所有质疑必须锚定下方已提供的具体财务指标、SBC 稀释比例、预期差或同行差距，不得臆造未给出的数字。
2. 请重点输出：
   - **一、财务与治理隐患扫描**：拆解红旗项、SBC 占 FCF 比例、真实现金流转化率与营运资本背离风险。
   - **二、预期差反向拷问**：当前股价在锚 1 隐含了怎样的增速/ROE？如果未来增速回落至历史中枢或利润率均值回归，下行空间有多大（对照锚 3 底线）？
   - **三、周期/行业共振陷阱**：是否存在“同行看起来便宜但全行业高估”或周期顶点低 P/E 陷阱？
   - **四、一票否决与止损红线**：列出 3 条一旦触发就应立刻推翻多头逻辑的硬指标。""",
    ),
    "quarterly_review": (
        "多季度财报趋势与盈利拐点复盘",
        """你是一位专注于财报趋势与盈利质量分析的买方分析师。请严格基于下方近多个季度的 SEC XBRL 精确财务明细与估值锚，完成趋势复盘。

**严格防幻觉规则：**
1. 严禁自行修改季度数据；对标注 `[Derived Q4]` 的推算四季度保持谨慎说明。
2. 请重点输出：
   - **一、收入与利润增速轨迹**：识别加速、平台期还是减速拐点（对比 YoY 与 QoQ）。
   - **二、利润率与现金流质量变化**：毛利率、营业利润率、FCF 利润率及 SBC 占比的边际改善与退步。
   - **三、资本开支与股东回报评估**：CapEx 扩张是否侵蚀自由现金流？回购能否完全对冲 SBC 稀释？
   - **四、下季度核心观察清单**：列出 3–5 个决定下一季财报后估值重估方向的核心 KPI。""",
    ),
}

TEMPLATE_HEADERS_EN: dict[str, tuple[str, str]] = {
    "decision": (
        "Deep Investment Decision & 7-Anchor Valuation Analysis",
        """You are a rigorous institutional buy-side Director of Equity Research. Base your analysis strictly on the verified structured data below (with sources and dates).

**Strict Anti-Hallucination Rules:**
1. NEVER fabricate, alter, or guess any historical financial figure not explicitly provided below; preserve exact definitions and dates when citing numbers.
2. Whenever data is marked `N/A` or a valuation blind spot exists (e.g., missing SOTP / rNPV / NAV), flag the gap explicitly instead of guessing.
3. Structure your memo around:
   - **1. Business Quality & Forensic Verdict**: Synthesize the 5-dimension quality score, F-Score, M-Score, Z''-Score, and red flags to judge moat durability and earnings quality.
   - **2. 7-Anchor Valuation Clash & Divergence**: Explain why the rulers (Implied Expectations vs. DCF vs. EPV vs. 5Y History vs. Peers vs. Forward vs. Capital Yield) disagree and what core assumption the market is pricing in today.
   - **3. Applicability Boundaries**: Identify which anchors break down for this company and which 2 anchors deserve the highest weight.
   - **4. Falsification Triggers & Risk/Reward Zones**: Define clear rationale for an Accumulate / Hold-Watch / Trim zone, plus the top 3 KPIs over the next 2–4 quarters that would falsify the thesis.""",
    ),
    "bear_skeptic": (
        "Short / Forensic Red-Team Challenge",
        """You are an unforgiving institutional short-seller and risk officer (Bear Skeptic). Using strictly the verified data below, hunt for bull blind spots, valuation traps, and accounting risks.

**Strict Anti-Hallucination Rules:**
1. Every critique must anchor to specific provided figures (SBC dilution, expectations gap, peer divergence, red flags); never invent numbers.
2. Focus your red-team memo on:
   - **1. Accounting & Governance Vulnerabilities**: Dissect red flags, SBC-to-FCF burden, cash conversion, and working-capital divergence.
   - **2. Reverse Expectations Stress Test**: What growth/ROE is Anchor 1 pricing in today? What is the downside toward Anchor 3 (zero-growth floor) if growth or margins mean-revert?
   - **3. Cycle & Sector-Bubble Traps**: Check for peak-cycle low-P/E illusions or sector-wide multiple inflation.
   - **4. Hard Thesis Kill-Switches**: List 3 concrete metrics that, if breached, invalidate the bull case immediately.""",
    ),
    "quarterly_review": (
        "Multi-Quarter Financial Trend & Inflection Review",
        """You are a buy-side analyst specializing in financial trends and earnings quality. Complete a multi-quarter review strictly from the SEC XBRL table and valuation anchors below.

**Strict Anti-Hallucination Rules:**
1. Never alter reported quarterly figures; treat rows tagged `[Derived Q4]` with explicit caveat.
2. Focus your review on:
   - **1. Revenue & Profit Trajectory**: Identify acceleration, plateau, or deceleration inflections (YoY & QoQ).
   - **2. Margins & Cash Quality**: Track marginal expansion/compression in gross margin, operating margin, FCF margin, and SBC load.
   - **3. CapEx & Capital Allocation**: Assess whether CapEx is compressing FCF and whether buybacks truly offset SBC dilution.
   - **4. Next-Quarter Watchlist**: Define 3–5 decisive KPIs that will drive post-earnings re-rating.""",
    ),
}


def build_research_prompt(
    data: StockWorkbenchResponse,
    req: PromptBuildRequest,
    *,
    latest_earnings_card: EarningsCardRecord | None = None,
    ecosystem_items: list[EcosystemItemRecord] | None = None,
    lang: str = "zh",
) -> dict[str, Any]:
    en = lang == "en"
    headers = TEMPLATE_HEADERS_EN if en else TEMPLATE_HEADERS
    title, instructions = headers.get(req.template, headers["decision"])
    ff = data.football_field
    fr = data.forensic_report or {}
    ce = data.capital_efficiency

    if en:
        sections: list[str] = [
            f"# {data.ticker} ({data.company_name or data.ticker}) — {title}",
            "",
            instructions,
            "",
            "---",
            "## Company Profile & Latest Snapshot",
            f"- **Ticker**: `{data.ticker}` | {data.company_name or 'N/A'} | CIK: `{data.cik or 'N/A'}` | SIC: `{data.sic or 'N/A'}` ({data.sic_description or 'N/A'})",
            f"- **Industry Route & Model**: `{data.industry_group}` / `{data.valuation_profile}` / Primary model `{data.valuation_method}`",
            f"- **Spot Price**: {_fmt_num(ff.current_price, prefix='$')} `[Source: {ff.price_source or 'N/A'} | Date: {ff.price_as_of or 'N/A'}]`",
            f"- **Latest Filing Baseline**: Period end `{data.latest_period_end or 'N/A'}` · Filed `{data.as_of_filing_date or 'N/A'}` · Currency `{data.currency}`",
        ]
    else:
        sections = [
            f"# {data.ticker} ({data.company_name or data.ticker}) — {title}",
            "",
            instructions,
            "",
            "---",
            "## 基础档案与最新快照",
            f"- **标的**：`{data.ticker}` | {data.company_name or 'N/A'} | CIK: `{data.cik or 'N/A'}` | SIC: `{data.sic or 'N/A'}` ({data.sic_description or 'N/A'})",
            f"- **行业路由与模型**：`{data.industry_group}` / `{data.valuation_profile}` / 主估值模型 `{data.valuation_method}`",
            f"- **当前股价**：{_fmt_num(ff.current_price, prefix='$')} `[来源: {ff.price_source or 'N/A'} | 日期: {ff.price_as_of or 'N/A'}]`",
            f"- **最新财报基准**：报告期末 `{data.latest_period_end or 'N/A'}` · 披露日 `{data.as_of_filing_date or 'N/A'}` · 币种 `{data.currency}`",
        ]

    if req.include_quality and fr:
        dims = ((fr.get("quality") or {}).get("dimensions")) or []
        red_flags = ((fr.get("forensics") or {}).get("red_flags")) or []
        if en:
            sections.extend(
                [
                    "",
                    "## 1. Quality Assessment & Forensic Screening `[Source: Apify sec-forensic-screener / SEC EDGAR XBRL]`",
                    f"- **White-Box Quality Score**: {_fmt_num(fr.get('final_quality_score'), '/100')} (Raw {_fmt_num(fr.get('raw_quality_score'))}, Grade `{fr.get('quality_grade') or 'N/A'}`)",
                    f"- **Forensic Signals**: Piotroski F-Score = `{fr.get('piotroski_f_score')}/9` | Beneish M-Score = `{fr.get('beneish_m_score')}` (`{fr.get('beneish_risk_level')}`) | Altman Z'' = `{fr.get('altman_z_double_prime')}` (`{fr.get('altman_zone')}`)",
                    f"- **Restatement Tier**: `{fr.get('restatement_severity') or 'N/A'}` | Red Flags: `{fr.get('red_flag_count', 0)}` | Veto Cap: `{fr.get('veto_triggered', False)}`",
                ]
            )
            if dims:
                sections.append("- **5-Dimension Breakdown**:")
                for d in dims:
                    dim_score = d.get("raw_score_pct") if d.get("raw_score_pct") is not None else d.get("score")
                    sections.append(
                        f"  - {d.get('label') or d.get('key')}: {_fmt_num(dim_score)}/100 (Weight {_fmt_num(d.get('weight'), '%')})"
                    )
            if red_flags:
                sections.append("- **Triggered Forensic Red Flags**:")
                for rf in red_flags[:8]:
                    sections.append(f"  - [{rf.get('severity')}] {rf.get('title')}: {rf.get('detail')}")
        else:
            sections.extend(
                [
                    "",
                    "## 一、质地评估与财务排雷 `[来源: Apify sec-forensic-screener / SEC EDGAR XBRL]`",
                    f"- **白盒质量总分**：{_fmt_num(fr.get('final_quality_score'), '/100')} (原始分 {_fmt_num(fr.get('raw_quality_score'))}, 等级 `{fr.get('quality_grade') or 'N/A'}`)",
                    f"- **经典排雷指标**：Piotroski F-Score = `{fr.get('piotroski_f_score')}/9` | Beneish M-Score = `{fr.get('beneish_m_score')}` (`{fr.get('beneish_risk_level')}`) | Altman Z'' = `{fr.get('altman_z_double_prime')}` (`{fr.get('altman_zone')}`)",
                    f"- **重述分级**：`{fr.get('restatement_severity') or 'N/A'}` | 红旗数：`{fr.get('red_flag_count', 0)}` | 否决封顶：`{fr.get('veto_triggered', False)}`",
                ]
            )
            if dims:
                sections.append("- **五维质地得分**：")
                for d in dims:
                    dim_score = d.get("raw_score_pct") if d.get("raw_score_pct") is not None else d.get("score")
                    sections.append(
                        f"  - {d.get('label') or d.get('key')}: {_fmt_num(dim_score)}/100 (权重 {_fmt_num(d.get('weight'), '%')})"
                    )
            if red_flags:
                sections.append("- **已触发财务红旗**：")
                for rf in red_flags[:8]:
                    sections.append(f"  - [{rf.get('severity')}] {rf.get('title')}: {rf.get('detail')}")

    if req.include_anchors:
        regime_extra = f" ({ff.regime_reason})" if ff.regime_reason else ""
        if en:
            sections.extend(
                [
                    "",
                    "## 2. 7-Anchor Valuation Panorama (Unified Per-Share Price Axis)",
                    f"- **Composite Anchor Median**: {_fmt_num(ff.all_anchors_median, prefix='$')} (Range {_fmt_num(ff.all_anchors_low, prefix='$')} – {_fmt_num(ff.all_anchors_high, prefix='$')}, vs Spot {_fmt_num(ff.vs_median_pct, '%')})",
                    f"- **Valuation Regime**: `{ff.valuation_regime}`{regime_extra} — {ff.max_divergence_note}",
                    "",
                    "| Anchor | Name | Low ($) | Mid ($) | High ($) | vs Spot | Headline Metric | Applicability | Source & Date |",
                    "|---|---|---:|---:|---:|---:|---|---|---|",
                ]
            )
        else:
            sections.extend(
                [
                    "",
                    "## 二、一站式七锚估值全景（统一映射每股价格轴）",
                    f"- **综合锚点中枢**：{_fmt_num(ff.all_anchors_median, prefix='$')}（区间 {_fmt_num(ff.all_anchors_low, prefix='$')} – {_fmt_num(ff.all_anchors_high, prefix='$')}，较现价 {_fmt_num(ff.vs_median_pct, '%')}）",
                    f"- **客观估值状态**：`{ff.valuation_regime}`{regime_extra} — {ff.max_divergence_note}",
                    "",
                    "| 锚点 | 名称 | 低位 ($) | 中枢 ($) | 高位 ($) | 较现价 | 核心指标 | 适用性 | 来源与日期 |",
                    "|---|---|---:|---:|---:|---:|---|---|---|",
                ]
            )
        for b in ff.bands:
            sections.append(
                f"| {b.anchor_num} | {b.name} | {_fmt_num(b.low, prefix='$')} | {_fmt_num(b.mid, prefix='$')} | "
                f"{_fmt_num(b.high, prefix='$')} | {_fmt_num(b.vs_spot_mid_pct, '%')} | {b.headline_metric} | "
                f"`{b.applicability}` | {b.provenance.source} ({b.provenance.as_of or 'N/A'}) |"
            )

        if en:
            sections.extend(
                [
                    "",
                    "### Capital Efficiency & Net Shareholder Return Breakdown (Anchor 7)",
                    f"- ROIC: {_fmt_num(ce.roic_pct, '%')} vs WACC: {_fmt_num(ce.wacc_pct, '%')} → Spread `{_fmt_num(ce.roic_wacc_spread_pp, 'pp')}`",
                    f"- Standard FCF Yield: {_fmt_num(ce.standard_fcf_yield_pct, '%')} | True Owner FCF Yield (ex-SBC): {_fmt_num(ce.owner_earnings_fcf_yield_pct, '%')} | Maint-CapEx FCF Yield: {_fmt_num(ce.maint_fcf_yield_pct, '%')} | EV/FCF Yield: {_fmt_num(ce.ev_fcf_yield_pct, '%')}",
                    f"- Shareholder Return: Dividend {_fmt_num(ce.dividend_yield_pct, '%')} + Buyback {_fmt_num(ce.buyback_yield_pct, '%')} − SBC Dilution {_fmt_num(ce.sbc_dilution_drag_pct, '%')} = **Net Shareholder Yield {_fmt_num(ce.net_shareholder_yield_pct, '%')}**",
                ]
            )
        else:
            sections.extend(
                [
                    "",
                    "### 资本效率与真实股东回报拆解（锚 7 细项）",
                    f"- ROIC: {_fmt_num(ce.roic_pct, '%')} vs WACC: {_fmt_num(ce.wacc_pct, '%')} → 价差 `{_fmt_num(ce.roic_wacc_spread_pp, 'pp')}`",
                    f"- 标准 FCF Yield: {_fmt_num(ce.standard_fcf_yield_pct, '%')} | 扣 SBC 真实 FCF Yield: {_fmt_num(ce.owner_earnings_fcf_yield_pct, '%')} | 维持 CapEx FCF Yield: {_fmt_num(ce.maint_fcf_yield_pct, '%')} | EV/FCF Yield: {_fmt_num(ce.ev_fcf_yield_pct, '%')} ",
                    f"- 股东回报：股息率 {_fmt_num(ce.dividend_yield_pct, '%')} + 回购率 {_fmt_num(ce.buyback_yield_pct, '%')} − SBC 稀释拖累 {_fmt_num(ce.sbc_dilution_drag_pct, '%')} = **净股东回报率 {_fmt_num(ce.net_shareholder_yield_pct, '%')}**",
                ]
            )

        if data.peer_comps.peers:
            if en:
                sections.extend(
                    [
                        "",
                        f"### Horizontal Peer Comps ({data.peer_comps.primary_multiple_name})",
                        "| Peer | Fwd P/E | EV/EBITDA | EV/Sales | P/B | Op Margin | Rev Growth | Source |",
                        "|---|---:|---:|---:|---:|---:|---:|---|",
                    ]
                )
            else:
                sections.extend(
                    [
                        "",
                        f"### 横向同行可比明细（{data.peer_comps.primary_multiple_name}）",
                        "| 同行 | Fwd P/E | EV/EBITDA | EV/Sales | P/B | 营业利润率 | 营收增速 | 来源 |",
                        "|---|---:|---:|---:|---:|---:|---:|---|",
                    ]
                )
            for p in data.peer_comps.peers:
                g_val = p.revenue_growth_next_y_pct if p.revenue_growth_next_y_pct is not None else p.revenue_growth_pct
                sections.append(
                    f"| {p.ticker} | {_fmt_num(p.forward_pe, 'x')} | {_fmt_num(p.ev_to_ebitda, 'x')} | "
                    f"{_fmt_num(p.ev_to_sales, 'x')} | {_fmt_num(p.price_to_book, 'x')} | "
                    f"{_fmt_num(p.operating_margin_pct, '%')} | {_fmt_num(g_val, '%')} | {p.source} |"
                )
            if data.peer_comps.pe_growth_fit is not None:
                fit = data.peer_comps.pe_growth_fit
                if en:
                    sections.append(
                        f"- OLS Fit (Fwd P/E vs Rev Growth, n={fit.n}, basis=`{fit.growth_basis}`): "
                        f"`PE = {fit.slope:+.3f} × Growth(%) + {fit.intercept:.2f}`, R² = `{_fmt_num(fit.r2, decimals=3)}`"
                    )
                else:
                    sections.append(
                        f"- 最小二乘回归（Fwd P/E vs 营收增速, n={fit.n}, 口径=`{fit.growth_basis}`）："
                        f"`PE = {fit.slope:+.3f} × 增速(%) + {fit.intercept:.2f}`，R² = `{_fmt_num(fit.r2, decimals=3)}`"
                    )

        if req.include_sentiment and (data.sentiment is not None or ff.fifty_two_week_low is not None):
            sent = data.sentiment
            if en:
                sections.extend(["", "### Market Expectations Revisions, Positioning & 52W Range"])
                if ff.fifty_two_week_low is not None and ff.fifty_two_week_high is not None:
                    sections.append(
                        f"- 52-Week Trading Range (reference only): {_fmt_num(ff.fifty_two_week_low, prefix='$')} – {_fmt_num(ff.fifty_two_week_high, prefix='$')}"
                    )
                if data.consensus.revenue_growth_next_y_pct is not None or data.consensus.eps_growth_next_y_pct is not None:
                    sections.append(
                        f"- Consensus +1Y Growth: Revenue {_fmt_num(data.consensus.revenue_growth_next_y_pct, '%')} | EPS {_fmt_num(data.consensus.eps_growth_next_y_pct, '%')}"
                    )
                if sent is not None and sent.source != "missing":
                    sections.append(
                        f"- Next-FY EPS Revisions: Current {_fmt_num(sent.eps_next_fy, prefix='$')} | "
                        f"30D {_fmt_num(sent.eps_rev_30d_pct, '%')} | 90D {_fmt_num(sent.eps_rev_90d_pct, '%')} | "
                        f"Analysts Up/Down (30D): {sent.eps_up_30d if sent.eps_up_30d is not None else 'N/A'} / {sent.eps_down_30d if sent.eps_down_30d is not None else 'N/A'}"
                    )
                    sections.append(
                        f"- Short Interest: {_fmt_num(sent.short_pct_float, '%')} of float | "
                        f"Days to Cover {_fmt_num(sent.short_days_to_cover, decimals=1)} | "
                        f"MoM Change {_fmt_num(sent.short_change_mom_pct, '%')}"
                    )
                    if sent.insider_net_shares is not None or sent.insider_net_pct is not None:
                        sections.append(
                            f"- Insider Activity (6M): Net {sent.insider_net_shares if sent.insider_net_shares is not None else 'N/A'} shares "
                            f"({_fmt_num(sent.insider_net_pct, '%')} of prior holdings)"
                        )
            else:
                sections.extend(["", "### 预期修正、仓位情绪与 52 周区间参考"])
                if ff.fifty_two_week_low is not None and ff.fifty_two_week_high is not None:
                    sections.append(
                        f"- 52 周交易区间（仅作市场参考）：{_fmt_num(ff.fifty_two_week_low, prefix='$')} – {_fmt_num(ff.fifty_two_week_high, prefix='$')}"
                    )
                if data.consensus.revenue_growth_next_y_pct is not None or data.consensus.eps_growth_next_y_pct is not None:
                    sections.append(
                        f"- 前瞻 +1Y 一致预期增速：营收 {_fmt_num(data.consensus.revenue_growth_next_y_pct, '%')} | EPS {_fmt_num(data.consensus.eps_growth_next_y_pct, '%')}"
                    )
                if sent is not None and sent.source != "missing":
                    sections.append(
                        f"- 次财年 EPS 预期修正：当前 {_fmt_num(sent.eps_next_fy, prefix='$')} | "
                        f"30 天 {_fmt_num(sent.eps_rev_30d_pct, '%')} | 90 天 {_fmt_num(sent.eps_rev_90d_pct, '%')} | "
                        f"30 天上修/下修家数：{sent.eps_up_30d if sent.eps_up_30d is not None else 'N/A'} / {sent.eps_down_30d if sent.eps_down_30d is not None else 'N/A'}"
                    )
                    sections.append(
                        f"- 空头持仓：占流通股 {_fmt_num(sent.short_pct_float, '%')} | "
                        f"回补天数 {_fmt_num(sent.short_days_to_cover, decimals=1)} | "
                        f"较上月变动 {_fmt_num(sent.short_change_mom_pct, '%')}"
                    )
                    if sent.insider_net_shares is not None or sent.insider_net_pct is not None:
                        sections.append(
                            f"- 内部人交易（近 6 个月）：净变动 {sent.insider_net_shares if sent.insider_net_shares is not None else 'N/A'} 股 "
                            f"（占期初持股 {_fmt_num(sent.insider_net_pct, '%')}）"
                        )

    if req.include_applicability:
        app = data.applicability
        if en:
            sections.extend(
                [
                    "",
                    "## 3. Anchor Applicability & Blind-Spot Diagnosis",
                    f"- **Verdict**: **{app.verdict_title}** (`{app.verdict_level}`)",
                    f"- **Detected Archetypes**: {', '.join(app.detected_archetypes)}",
                    f"- **Summary**: {app.summary}",
                ]
            )
            if app.missing_specialized_anchors:
                sections.append(f"- **Missing Specialized Anchors**: {'; '.join(app.missing_specialized_anchors)}")
            if app.sector_bubble_warning:
                sections.append(f"- **Sector Bubble Warning**: {app.sector_bubble_warning}")
        else:
            sections.extend(
                [
                    "",
                    "## 三、估值锚适用场景与盲区诊断",
                    f"- **结论**：**{app.verdict_title}** (`{app.verdict_level}`)",
                    f"- **画像**：{', '.join(app.detected_archetypes)}",
                    f"- **说明**：{app.summary}",
                ]
            )
            if app.missing_specialized_anchors:
                sections.append(f"- **待补专门锚**：{'; '.join(app.missing_specialized_anchors)}")
            if app.sector_bubble_warning:
                sections.append(f"- **行业泡沫警示**：{app.sector_bubble_warning}")

    if req.include_financials and (data.financials.quarterly or data.financials.annual):
        rows = data.financials.quarterly[: req.quarters_count]
        if en:
            table_title = f"Last {len(rows)} Quarters SEC XBRL Financials"
            if not rows:
                rows = data.financials.annual[:5]
                table_title = f"Last {len(rows)} Fiscal Years SEC XBRL Financials (Form 20-F Annual)"
            sections.extend(
                [
                    "",
                    f"## 4. {table_title} `[Currency: {data.financials.currency} | Source: SEC EDGAR XBRL]`",
                    "| Period | Period End | Revenue | YoY | Gross Margin | Op Income | Op Margin | Net Income | FCF | SBC | Filed |",
                    "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
                ]
            )
        else:
            table_title = f"近 {len(rows)} 个季度精确财报明细"
            if not rows:
                rows = data.financials.annual[:5]
                table_title = f"近 {len(rows)} 个财年精确财报明细（20-F 年度口径）"
            sections.extend(
                [
                    "",
                    f"## 四、{table_title} `[币种: {data.financials.currency} | 来源: SEC EDGAR XBRL]`",
                    "| 报告期 | 期末日 | 营收 | YoY | 毛利率 | 营业利润 | 营业利润率 | 净利润 | FCF | SBC | 披露日 |",
                    "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
                ]
            )
        for r in rows:
            q_tag = f"{r.fiscal_label} [Derived Q4]" if r.is_derived_q4 else r.fiscal_label
            sections.append(
                f"| {q_tag} | {r.period_end} | {_fmt_musd(r.revenue)} | {_fmt_num(r.revenue_yoy_pct, '%')} | "
                f"{_fmt_num(r.gross_margin_pct, '%')} | {_fmt_musd(r.operating_income)} | {_fmt_num(r.operating_margin_pct, '%')} | "
                f"{_fmt_musd(r.net_income)} | {_fmt_musd(r.fcf)} | {_fmt_musd(r.sbc)} | {r.filed or 'N/A'} |"
            )

    if req.include_earnings_card and latest_earnings_card is not None:
        sections.extend(
            [
                "",
                (
                    f"## 5. Latest Post-Earnings Comparison Card ({latest_earnings_card.fiscal_quarter} · Verdict `{latest_earnings_card.overall_verdict}`)"
                    if en
                    else f"## 五、最新财报后对比卡片（{latest_earnings_card.fiscal_quarter} · 定性 `{latest_earnings_card.overall_verdict}`）"
                ),
            ]
        )
        if latest_earnings_card.card is not None:
            c = latest_earnings_card.card
            if c.one_line_takeaway:
                sections.append(f"- **{'Takeaway' if en else '核心结论'}**：{c.one_line_takeaway}")
            if c.kpi_scorecard:
                sections.append(f"- **{'Key KPI Scorecard' if en else '核心 KPI 表现'}**：")
                for row in c.kpi_scorecard[:6]:
                    if en:
                        sections.append(
                            f"  - {row.metric}: Actual {row.actual} vs Est {row.consensus} (YoY {row.yoy}) → `{row.beat_miss}` {row.note}"
                        )
                    else:
                        sections.append(
                            f"  - {row.metric}: 实际 {row.actual} vs 预期 {row.consensus} (YoY {row.yoy}) → `{row.beat_miss}` {row.note}"
                        )
            if c.guidance_delta.summary or c.guidance_delta.next_quarter_rev:
                sections.append(
                    f"- **{'Guidance Delta' if en else '指引变化'}** (`{c.guidance_delta.full_year_change}`): {c.guidance_delta.summary} {c.guidance_delta.next_quarter_rev}"
                )
            if c.vs_prev_quarter.incremental_improvements:
                sections.append(
                    f"- **{'Incremental Improvements vs Prev Q' if en else '较上季增量改善'}**: {'; '.join(c.vs_prev_quarter.incremental_improvements)}"
                )
            if c.vs_prev_quarter.regressions_or_risks:
                sections.append(
                    f"- **{'Regressions / New Risks vs Prev Q' if en else '较上季退步/新风险'}**: {'; '.join(c.vs_prev_quarter.regressions_or_risks)}"
                )
        else:
            sections.append(latest_earnings_card.raw_markdown[:1600])

    if req.include_ecosystem and ecosystem_items:
        top_items = ecosystem_items[:12]
        rel_map = (
            {"self": "Target", "supplier": "Supplier", "customer": "Customer", "competitor": "Competitor", "peer": "Peer"}
            if en
            else {"self": "本标的", "supplier": "上游", "customer": "下游", "competitor": "竞品", "peer": "同行"}
        )
        sections.extend(
            [
                "",
                (
                    f"## 6. Supply-Chain & Competitor Ecosystem Radar ({len(top_items)} items, ⭐ starred first)"
                    if en
                    else f"## 六、上下游与竞争对手近期动态及财报摘要（共纳入 {len(top_items)} 条，⭐ 重点优先）"
                ),
            ]
        )
        for it in top_items:
            star = "⭐" if it.is_starred else ""
            tag = ("Earnings" if it.item_type == "earnings_filing" else "News") if en else ("财报" if it.item_type == "earnings_filing" else "资讯")
            ttl = it.title if en else (it.title_zh or it.title)
            pub = (it.published_at or "")[:10]
            src_lbl = "Source" if en else "来源"
            sections.append(
                f"- {star}[{rel_map.get(it.relation, it.relation)}·{it.related_ticker}·{tag}·{pub}] {ttl} `[{src_lbl}: {it.source}]`"
            )
            if it.item_type == "earnings_filing" and it.summary:
                sections.append(f"  - {'Summary' if en else '摘要'}: {it.summary.splitlines()[0][:240]}")

    if req.custom_focus.strip():
        sections.extend(
            [
                "",
                "## Additional Focus Questions (User Input)" if en else "## 特别关注问题（用户补充）",
                req.custom_focus.strip(),
            ]
        )

    prompt_md = "\n".join(sections).strip() + "\n"
    return {
        "ticker": data.ticker,
        "template": req.template,
        "title": title,
        "char_count": len(prompt_md),
        "approx_tokens": max(1, len(prompt_md) // 3),
        "prompt_markdown": prompt_md,
    }


async def generate_research_note_via_local_llm(
    settings: Settings,
    prompt_md: str,
    *,
    lang: str = "zh",
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str, str]:
    """Optional one-click Markdown analysis via local OPENAI_API_KEY / OPENAI_BASE_URL."""
    if not (settings.openai_api_key and settings.openai_api_key.strip()):
        raise RuntimeError(
            "OPENAI_API_KEY is not configured. Set it in .env or copy the prompt manually."
            if lang == "en"
            else "未检测到 OPENAI_API_KEY，请配置环境变量或使用手工复制 Prompt 模式。"
        )

    base_url = settings.openai_base_url.rstrip("/")
    url = f"{base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": settings.openai_model,
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a rigorous buy-side fundamental equity research director. "
                    "Strictly ground every number in the provided verified data; never fabricate or alter financial figures."
                ),
            },
            {"role": "user", "content": prompt_md},
        ],
    }

    client_kwargs: dict[str, Any] = {"timeout": 120.0, "follow_redirects": True}
    if transport is not None:
        client_kwargs["transport"] = transport
    else:
        proxy = httpx_proxy_url()
        if proxy:
            client_kwargs["proxy"] = proxy

    async with httpx.AsyncClient(**client_kwargs) as client:
        resp = await client.post(url, headers=headers, json=body)
        if resp.status_code >= 400:
            raise RuntimeError(f"LLM API 请求失败 ({resp.status_code}): {resp.text[:300]}")
        data = resp.json()

    choices = data.get("choices") or []
    content = ""
    if choices and isinstance(choices[0], dict):
        content = str((choices[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError(
            "LLM API returned empty content; please verify model settings or use manual copy-paste."
            if lang == "en"
            else "LLM API 返回空内容，请检查模型配置或改用手工复制 Prompt。"
        )
    return content, settings.openai_model
