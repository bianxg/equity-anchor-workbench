"""Strongly-typed Pydantic schemas for the Equity Anchor Workbench."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Audit & Provenance
# ---------------------------------------------------------------------------


class Provenance(BaseModel):
    """Zero-black-box metadata attached to every valuation anchor & key metric."""

    source: str
    as_of: str | None = None
    fetched_at: str = Field(default_factory=utc_now_iso)
    cache_layer: Literal[
        "L1_FUNDAMENTAL",
        "L2_MARKET_DAILY",
        "L2_SPOT",
        "DERIVED",
        "USER_MANUAL",
    ] = "DERIVED"
    cache_hit: bool = False
    formula: str = ""
    fallback_chain: list[str] = Field(default_factory=list)
    raw_inputs: dict[str, Any] = Field(default_factory=dict)


class CacheLayerStatus(BaseModel):
    layer: str
    key: str
    hit: bool
    revalidated: bool = False
    fetched_at: str | None = None
    expires_at: str | None = None
    as_of: str | None = None
    source: str | None = None


# ---------------------------------------------------------------------------
# Request / Configuration Models
# ---------------------------------------------------------------------------


class ValuationRequestOptions(BaseModel):
    """User-tunable valuation assumptions passed to Apify valuation actor or local anchor calc."""

    sbc_treatment: Literal["deduct_from_fcf", "ignore"] = "deduct_from_fcf"
    capex_basis: Literal["total_capex", "maintenance_proxy"] = "total_capex"
    terminal_method: Literal["gordon_growth", "exit_multiple"] = "gordon_growth"
    global_wacc: float | None = Field(default=None, ge=0.04, le=0.25)
    exit_multiple_override: float | None = Field(default=None, ge=3.0, le=60.0)
    target_fcf_yield_mid: float | None = Field(
        default=None,
        ge=0.015,
        le=0.20,
        description="Optional override for Anchor 7 target Owner-Earnings FCF Yield midpoint (decimal, e.g. 0.06).",
    )

    def l1_params_dict(self) -> dict[str, Any]:
        """Parameters that actually affect the Apify Valuation Actor output."""
        return {
            "sbc_treatment": self.sbc_treatment,
            "capex_basis": self.capex_basis,
            "terminal_method": self.terminal_method,
            "global_wacc": round(self.global_wacc, 4) if self.global_wacc is not None else None,
            "exit_multiple_override": (
                round(self.exit_multiple_override, 2)
                if self.exit_multiple_override is not None
                else None
            ),
        }


class PeersUpdateRequest(BaseModel):
    peers: list[str] = Field(default_factory=list)

    @field_validator("peers")
    @classmethod
    def clean_peers(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for item in value:
            sym = item.strip().upper()
            if sym and sym not in seen:
                out.append(sym)
                seen.add(sym)
        return out[:12]


class SOTPSegment(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    metric_type: Literal["revenue", "ebit", "ebitda", "net_income", "fcf", "book_value", "custom_ev"] = "ebitda"
    metric_value_musd: float = Field(..., description="Metric value in USD millions (or direct EV if custom_ev).")
    multiple_low: float = Field(default=1.0, ge=0.0)
    multiple_mid: float = Field(default=1.0, ge=0.0)
    multiple_high: float = Field(default=1.0, ge=0.0)
    note: str = ""


class SOTPModelPayload(BaseModel):
    segments: list[SOTPSegment] = Field(default_factory=list)
    notes: str = ""


class WatchlistAddRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=16)
    name: str = ""
    tags: list[str] = Field(default_factory=list)


class PromptBuildRequest(BaseModel):
    template: Literal["decision", "bear_skeptic", "quarterly_review"] = "decision"
    include_quality: bool = True
    include_anchors: bool = True
    include_applicability: bool = True
    include_financials: bool = True
    include_earnings_card: bool = True
    include_ecosystem: bool = True
    include_sentiment: bool = True
    quarters_count: int = Field(default=8, ge=4, le=20)
    custom_focus: str = ""


class PromptLLMGenerateRequest(PromptBuildRequest):
    title: str = ""


class AINoteCreateRequest(BaseModel):
    template_type: str = "decision"
    title: str = ""
    prompt_snapshot: str = ""
    ai_response_md: str = Field(..., min_length=1)
    structured_json: dict[str, Any] | None = None


class AINoteRecord(BaseModel):
    id: int
    ticker: str
    template_type: str
    title: str
    prompt_snapshot: str
    ai_response_md: str
    structured_json: dict[str, Any] | None = None
    created_at: str


# ---------------------------------------------------------------------------
# Market Data & Supplemental Anchors
# ---------------------------------------------------------------------------


class SpotQuote(BaseModel):
    ticker: str
    price: float | None = None
    previous_close: float | None = None
    change_pct: float | None = None
    market_cap: float | None = None
    currency: str = "USD"
    as_of: str | None = None
    source: str = "missing"
    fallback_chain: list[str] = Field(default_factory=list)
    risk_free_rate_10y: float | None = None
    risk_free_source: str = "missing"
    fetched_at: str = Field(default_factory=utc_now_iso)


class ForwardConsensusData(BaseModel):
    ticker: str
    forward_eps: float | None = None
    trailing_eps: float | None = None
    forward_pe: float | None = None
    trailing_pe: float | None = None
    peg_ratio: float | None = None
    ev_to_ebitda: float | None = None
    ev_to_sales: float | None = None
    price_to_book: float | None = None
    ebitda_ttm: float | None = None
    financial_currency: str | None = None
    revenue_next_y: float | None = None
    eps_next_y: float | None = None
    revenue_growth_est_pct: float | None = None
    revenue_growth_next_y_pct: float | None = None
    earnings_growth_est_pct: float | None = None
    eps_growth_next_y_pct: float | None = None
    implied_shares_outstanding: float | None = None
    fifty_two_week_low: float | None = None
    fifty_two_week_high: float | None = None
    target_low: float | None = None
    target_mean: float | None = None
    target_median: float | None = None
    target_high: float | None = None
    analyst_count: int | None = None
    recommendation_key: str | None = None
    recommendation_mean: float | None = None
    as_of: str | None = None
    source: str = "missing"
    fallback_chain: list[str] = Field(default_factory=list)
    fetched_at: str = Field(default_factory=utc_now_iso)


class PeerSnapshot(BaseModel):
    ticker: str
    company_name: str | None = None
    price: float | None = None
    market_cap: float | None = None
    forward_pe: float | None = None
    trailing_pe: float | None = None
    ev_to_ebitda: float | None = None
    ev_to_sales: float | None = None
    price_to_book: float | None = None
    operating_margin_pct: float | None = None
    revenue_growth_pct: float | None = None
    revenue_growth_next_y_pct: float | None = None
    roic_or_roe_pct: float | None = None
    source: str = "missing"
    as_of: str | None = None
    fallback_chain: list[str] = Field(default_factory=list)


class RecommendationTrendPoint(BaseModel):
    period: str
    strong_buy: int | None = None
    buy: int | None = None
    hold: int | None = None
    sell: int | None = None
    strong_sell: int | None = None


class SentimentPositioningData(BaseModel):
    """Market expectations revisions & positioning (zero extra API keys, L2 daily cache)."""

    ticker: str
    eps_next_fy: float | None = None
    eps_rev_30d_pct: float | None = None
    eps_rev_90d_pct: float | None = None
    eps_up_30d: int | None = None
    eps_down_30d: int | None = None
    eps_up_7d: int | None = None
    eps_down_7d: int | None = None
    recommendations_trend: list[RecommendationTrendPoint] = Field(default_factory=list)
    short_pct_float: float | None = None
    short_days_to_cover: float | None = None
    short_change_mom_pct: float | None = None
    insider_purchases: int | None = None
    insider_sales: int | None = None
    insider_net_shares: int | None = None
    insider_net_pct: float | None = None
    as_of: str | None = None
    source: str = "missing"
    fallback_chain: list[str] = Field(default_factory=list)
    fetched_at: str = Field(default_factory=utc_now_iso)


class PeerGrowthFit(BaseModel):
    """OLS regression of Forward P/E on revenue growth (pp) across peer group + target."""

    slope: float
    intercept: float
    r2: float | None = None
    n: int
    growth_basis: Literal["forward_next_y", "mixed_with_trailing"] = "forward_next_y"
    points: list[dict[str, Any]] = Field(default_factory=list)


class PeerCompsSummary(BaseModel):
    peers: list[PeerSnapshot] = Field(default_factory=list)
    peer_tickers: list[str] = Field(default_factory=list)
    peer_source: str = "preset"
    primary_multiple_name: str = "Forward P/E"
    multiple_stats: dict[str, dict[str, float | int | None]] = Field(default_factory=dict)
    implied_prices_by_multiple: dict[str, dict[str, float | None]] = Field(default_factory=dict)
    composite_low: float | None = None
    composite_mid: float | None = None
    composite_high: float | None = None
    pe_growth_fit: PeerGrowthFit | None = None
    note: str = ""


class CapitalEfficiencySummary(BaseModel):
    roic_pct: float | None = None
    wacc_pct: float | None = None
    roic_wacc_spread_pp: float | None = None
    standard_fcf_yield_pct: float | None = None
    owner_earnings_fcf_yield_pct: float | None = None
    maint_fcf_yield_pct: float | None = None
    ev_fcf_yield_pct: float | None = None
    ffo_yield_pct: float | None = None
    dividend_yield_pct: float | None = None
    buyback_yield_pct: float | None = None
    sbc_dilution_drag_pct: float | None = None
    gross_shareholder_yield_pct: float | None = None
    net_shareholder_yield_pct: float | None = None
    owner_earnings_per_share: float | None = None
    target_yield_band_pct: list[float] = Field(default_factory=list)
    implied_price_low: float | None = None
    implied_price_mid: float | None = None
    implied_price_high: float | None = None
    source_note: str = ""


# ---------------------------------------------------------------------------
# Unified 7-Anchor Football Field & Applicability Models
# ---------------------------------------------------------------------------


class UnifiedAnchorBand(BaseModel):
    anchor_id: str
    anchor_num: str
    name: str
    category: Literal[
        "expectations",
        "intrinsic",
        "floor",
        "historical",
        "peer",
        "forward",
        "capital_yield",
        "sotp",
    ]
    low: float | None = None
    mid: float | None = None
    high: float | None = None
    vs_spot_mid_pct: float | None = None
    applicability: Literal["primary", "secondary", "caution", "not_applicable"] = "primary"
    applicability_note: str = ""
    headline_metric: str = ""
    sub_detail: str = ""
    provenance: Provenance


class AnchorApplicabilityItem(BaseModel):
    anchor_id: str
    anchor_name: str
    status: Literal["primary", "secondary", "caution", "not_applicable"]
    reason: str


class ApplicabilityDiagnosis(BaseModel):
    verdict_level: Literal["sufficient", "needs_supplement", "structural_gap"]
    verdict_title: str
    summary: str
    detected_archetypes: list[str] = Field(default_factory=list)
    missing_specialized_anchors: list[str] = Field(default_factory=list)
    sector_bubble_warning: str | None = None
    anchor_matrix: list[AnchorApplicabilityItem] = Field(default_factory=list)


class RegimeTriggerItem(BaseModel):
    code: str
    metric: str | None = None
    actual: Any = None
    threshold: Any = None
    message: str = ""


class FootballFieldSummary(BaseModel):
    current_price: float | None = None
    price_as_of: str | None = None
    price_source: str | None = None
    currency: str = "USD"
    bands: list[UnifiedAnchorBand] = Field(default_factory=list)
    all_anchors_low: float | None = None
    all_anchors_median: float | None = None
    all_anchors_high: float | None = None
    vs_median_pct: float | None = None
    fifty_two_week_low: float | None = None
    fifty_two_week_high: float | None = None
    max_divergence_note: str = ""
    valuation_regime: str = "INCOMPLETE_ANCHORS"
    regime_reason: str | None = None
    regime_triggers: list[RegimeTriggerItem] = Field(default_factory=list)
    anchor_dispersion_cv: float | None = None


# ---------------------------------------------------------------------------
# Normalized Financial Series Table Model
# ---------------------------------------------------------------------------


class FinancialPeriodRow(BaseModel):
    period_end: str
    fiscal_label: str
    period_type: Literal["Q", "FY"]
    form: str = ""
    filed: str = ""
    is_derived_q4: bool = False
    derived_q4_unreliable: bool = False

    revenue: float | None = None
    revenue_yoy_pct: float | None = None
    revenue_qoq_pct: float | None = None
    gross_profit: float | None = None
    gross_margin_pct: float | None = None
    operating_income: float | None = None
    operating_margin_pct: float | None = None
    operating_income_yoy_pct: float | None = None
    net_income: float | None = None
    net_margin_pct: float | None = None
    eps_diluted: float | None = None
    cfo: float | None = None
    capex: float | None = None
    fcf: float | None = None
    fcf_margin_pct: float | None = None
    sbc: float | None = None
    owner_earnings_fcf: float | None = None
    sbc_pct_of_rev: float | None = None
    cash_total: float | None = None
    total_debt: float | None = None
    stockholders_equity: float | None = None
    shares_diluted: float | None = None


class FinancialsSeriesPayload(BaseModel):
    currency: str = "USD"
    native_currency: str | None = None
    fx_rate_used: float | None = None
    quarterly: list[FinancialPeriodRow] = Field(default_factory=list)
    annual: list[FinancialPeriodRow] = Field(default_factory=list)
    source: str = "SEC EDGAR XBRL (via Apify)"
    tag_lineage: dict[str, list[str]] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Top-Level Workbench Response
# ---------------------------------------------------------------------------


class StockWorkbenchResponse(BaseModel):
    ticker: str
    company_name: str | None = None
    is_demo: bool = False
    demo_snapshot_date: str | None = None
    cik: str | None = None
    sic: str | None = None
    sic_description: str | None = None
    industry_group: str = "unknown"
    valuation_profile: str = "unknown"
    valuation_method: str = "skipped"
    filer_type: str | None = None
    currency: str = "USD"
    native_currency: str | None = None
    fx_rate_used: float | None = None
    adr_ratio_used: float | None = None
    as_of_filing_date: str | None = None
    latest_period_end: str | None = None
    generated_at: str = Field(default_factory=utc_now_iso)

    spot: SpotQuote
    consensus: ForwardConsensusData
    sentiment: SentimentPositioningData | None = None
    peer_comps: PeerCompsSummary
    capital_efficiency: CapitalEfficiencySummary
    sotp_model: SOTPModelPayload | None = None

    football_field: FootballFieldSummary
    applicability: ApplicabilityDiagnosis

    # Detailed raw sections from Apify actors (cleaned for frontend cards)
    forensic_report: dict[str, Any] | None = None
    valuation_report: dict[str, Any] | None = None
    financials: FinancialsSeriesPayload

    cache_status: list[CacheLayerStatus] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    options_used: ValuationRequestOptions = Field(default_factory=ValuationRequestOptions)


# ---------------------------------------------------------------------------
# Phase 2: Earnings Comparison Cards & Ecosystem Radar Models
# ---------------------------------------------------------------------------


class EarningsSurpriseItem(BaseModel):
    period: str | None = None
    report_date: str | None = None
    eps_actual: float | None = None
    eps_estimate: float | None = None
    eps_surprise_pct: float | None = None
    revenue_actual: float | None = None
    revenue_estimate: float | None = None
    revenue_surprise_pct: float | None = None
    source: str = "missing"


class EarningsDraftRecord(BaseModel):
    ticker: str
    accession: str = ""
    filing_date: str = ""
    form: str = ""
    period_end: str | None = None
    fiscal_label: str | None = None
    release_url: str | None = None
    press_text: str = ""
    press_char_count: int = 0
    extracted: dict[str, Any] = Field(default_factory=dict)
    surprises: list[EarningsSurpriseItem] = Field(default_factory=list)
    fetched_at: str = Field(default_factory=utc_now_iso)
    source: str = "SEC EDGAR 8-K / 6-K"
    warnings: list[str] = Field(default_factory=list)


class EarningsKPIRow(BaseModel):
    metric: str
    actual: str = ""
    consensus: str = ""
    yoy: str = ""
    beat_miss: Literal["beat", "meet", "miss", "na"] = "na"
    note: str = ""


class EarningsGuidanceDelta(BaseModel):
    next_quarter_rev: str = ""
    next_quarter_margin: str = ""
    full_year_change: Literal["raised", "maintained", "lowered", "none"] = "none"
    summary: str = ""


class EarningsManagementQuote(BaseModel):
    topic: str = "其他"
    speaker: str = ""
    quote_en: str = ""
    summary_zh: str = ""


class EarningsPrevQuarterDiff(BaseModel):
    incremental_improvements: list[str] = Field(default_factory=list)
    regressions_or_risks: list[str] = Field(default_factory=list)
    tone_shift: str = "中性"


class EarningsCardPayload(BaseModel):
    fiscal_quarter: str = ""
    period_end: str | None = None
    report_date: str | None = None
    overall_verdict: Literal["beat_and_raise", "beat_and_maintain", "mixed", "miss_or_cut"] = "mixed"
    one_line_takeaway: str = ""
    kpi_scorecard: list[EarningsKPIRow] = Field(default_factory=list)
    guidance_delta: EarningsGuidanceDelta = Field(default_factory=EarningsGuidanceDelta)
    management_quotes: list[EarningsManagementQuote] = Field(default_factory=list)
    vs_prev_quarter: EarningsPrevQuarterDiff = Field(default_factory=EarningsPrevQuarterDiff)


class EarningsPromptRequest(BaseModel):
    transcript_text: str = ""
    custom_focus: str = ""
    force_refresh_draft: bool = False
    target_quarter: str | None = None
    target_period_end: str | None = None
    target_call_date: str | None = None
    is_historical_quarter: bool = False


class EarningsTranscriptFetchRequest(BaseModel):
    mode: Literal["slices", "full"] = "slices"
    force: bool = False
    quarters: int = Field(default=2, ge=1, le=4)
    max_tokens: int = Field(default=5000, ge=1000, le=24000)
    quarter_key: str | None = None


class EarningsTranscriptQuarterSummary(BaseModel):
    quarter_key: str
    fiscal_quarter: str
    period_end: str | None = None
    call_date: str | None = None
    filing_date: str | None = None
    coverage_level: str = "not_found"
    primary_source: str | None = None
    word_count: int = 0
    qa_exchange_count: int = 0
    llm_pack_tokens: int = 0
    is_latest: bool = False


class EarningsTranscriptResponse(BaseModel):
    ticker: str
    selected_quarter_key: str | None = None
    is_latest_quarter: bool = True
    quarters_available: list[EarningsTranscriptQuarterSummary] = Field(default_factory=list)
    fiscal_quarter: str | None = None
    period_end: str | None = None
    call_date: str | None = None
    filing_date: str | None = None
    status: str = "not_cached"
    coverage_level: str = "not_found"
    primary_source: str | None = None
    sources_tried: list[str] = Field(default_factory=list)
    transcript_url: str | None = None
    word_count: int = 0
    qa_exchange_count: int = 0
    topic_slice_count: int = 0
    llm_pack_tokens: int = 0
    sec_aligned: bool = False
    qoq_tone_verdict: str | None = None
    mode: Literal["slices", "full"] = "slices"
    output_mode: str = "slices_only"
    paste_text: str = ""
    llm_context_pack: str = ""
    full_text: str | None = None
    cache_hit: bool = False
    fetched_at: str = Field(default_factory=utc_now_iso)
    actor_run_id: str | None = None
    warnings: list[str] = Field(default_factory=list)


class EarningsCardSaveRequest(BaseModel):
    raw_content: str = Field(..., min_length=1)
    fiscal_quarter: str = ""
    period_end: str | None = None
    report_date: str | None = None
    overall_verdict: Literal["beat_and_raise", "beat_and_maintain", "mixed", "miss_or_cut"] | None = None
    prompt_snapshot: str = ""
    source_accession: str | None = None


class EarningsCardRecord(BaseModel):
    id: int
    ticker: str
    fiscal_quarter: str
    period_end: str | None = None
    report_date: str | None = None
    overall_verdict: str = "mixed"
    card: EarningsCardPayload | None = None
    raw_markdown: str = ""
    prompt_snapshot: str = ""
    source_accession: str | None = None
    created_at: str


class EcosystemMapPayload(BaseModel):
    suppliers: list[str] = Field(default_factory=list)
    customers: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    taiwan_supply_codes: list[str] = Field(default_factory=list)
    source: str = "default"

    @field_validator("suppliers", "customers", "competitors", "taiwan_supply_codes")
    @classmethod
    def clean_symbols(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for item in value:
            s = str(item).strip().upper()
            if s and s not in seen:
                out.append(s)
                seen.add(s)
        return out[:10]


class EcosystemItemRecord(BaseModel):
    id: int
    root_ticker: str
    related_ticker: str
    relation: Literal["self", "supplier", "customer", "competitor", "peer"] = "competitor"
    item_type: Literal["news", "earnings_filing"] = "news"
    title: str
    title_zh: str = ""
    summary: str = ""
    url: str = ""
    source: str = ""
    published_at: str = ""
    is_starred: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)
    fetched_at: str = ""


class TaiwanMonthlyRow(BaseModel):
    code: str
    name: str
    role: str = ""
    month: str | None = None
    revenue_ntd_b: float | None = None
    mom_pct: float | None = None
    yoy_pct: float | None = None
    yoy_3m_avg: float | None = None
    source: str = "FinMind"


class EcosystemOverviewResponse(BaseModel):
    ticker: str
    ecosystem_map: EcosystemMapPayload
    items: list[EcosystemItemRecord] = Field(default_factory=list)
    taiwan_supply: list[TaiwanMonthlyRow] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)
    last_synced_at: str | None = None
    warnings: list[str] = Field(default_factory=list)
