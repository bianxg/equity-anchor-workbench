"""End-to-end FastAPI TestClient tests with mocked Apify & Market clients."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx

from backend.clients.apify_client import ApifyAuthInfo
from backend.config import Settings
from backend.main import create_app
from backend.models import ForwardConsensusData, PeerSnapshot, SpotQuote, ValuationRequestOptions
from backend.storage.db import WorkbenchDB


class FakeApifyClient:
    def __init__(self) -> None:
        self.forensic_calls = 0
        self.valuation_calls = 0
        self.sec_checks = 0

    def auth_info(self) -> ApifyAuthInfo:
        return ApifyAuthInfo(token="fake_tok", source="apify_cli:~/.apify/auth.json", username="galore_star")

    async def run_forensic_screener(self, ticker: str, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        self.forensic_calls += 1
        return (
            {
                "ticker": ticker,
                "cik": "0000320193",
                "company_name": "Apple Inc.",
                "sic": "3571",
                "status": "ok",
                "currency": "USD",
                "as_of_filing_date": "2026-10-30",
                "final_quality_score": 85.6,
                "raw_quality_score": 91.6,
                "quality_grade": "A",
                "piotroski_f_score": 9,
                "beneish_m_score": -2.51,
                "beneish_risk_level": "LOW_RISK",
                "altman_z_double_prime": 3.2,
                "altman_zone": "SAFE",
                "restatement_severity": "NONE",
                "red_flag_count": 0,
                "veto_triggered": False,
                "quality": {
                    "dimensions": [
                        {"key": "profitability_moat", "label": "Profitability & Moat", "weight": 20, "score": 94.0, "metrics": {"roic_pct": 48.5}}
                    ],
                    "piotroski_f_score": {"signals": {"positive_roa": True, "positive_cfo": True}},
                },
                "forensics": {"red_flags": [], "sbc_dilution": {"sbc_to_fcf_pct": 11.0, "buyback_offset_ratio": 7.5}},
                "tag_lineage": {"revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax"]},
                "qa_flags": [],
            },
            {"actor_id": "galore_star~sec-forensic-screener", "run_id": f"f_run_{self.forensic_calls}", "duration_ms": 120},
        )

    async def run_valuation_engine(
        self,
        ticker: str,
        *,
        forensic_report: dict[str, Any] | None = None,
        options: ValuationRequestOptions | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self.valuation_calls += 1
        return (
            {
                "ticker": ticker,
                "cik": "0000320193",
                "company_name": "Apple Inc.",
                "sic": "3571",
                "industry_group": "operating",
                "valuation_profile": "profitable_compounder",
                "valuation_method": "dcf",
                "as_of_filing_date": "2026-10-30",
                "latest_period_end": "2026-09-26",
                "currency": "USD",
                "current_price": 225.0,
                "discount_rate": 0.088,
                "implied_growth_or_roe": 0.11,
                "historical_growth_or_roe": 0.09,
                "expectations_gap_pp": 2.0,
                "primary_fair_value": 210.0,
                "floor_value_per_share": 130.0,
                "historical_median_implied_price": 205.0,
                "historical_avg_percentile": 62.0,
                "valuation_regime": "FAIR_VALUE_RANGE",
                "ev_bridge": {"diluted_shares": 15_000_000_000.0, "net_debt": 45_000_000_000.0},
                "adjusted_dcf": {
                    "standard_fcf_ttm": 108_000_000_000.0,
                    "sbc_ttm": 11_000_000_000.0,
                    "owner_earnings_fcf_ttm": 97_000_000_000.0,
                    "scenarios": [
                        {"label": "bear", "intrinsic_value_per_share": 175.0},
                        {"label": "base", "intrinsic_value_per_share": 210.0},
                        {"label": "bull", "intrinsic_value_per_share": 248.0},
                    ],
                },
                "epv_floor": {"epv_per_share": 130.0, "tangible_book_value_per_share": 4.5},
                "historical_percentiles": {
                    "lookback_years": 5.0,
                    "average_percentile": 62.0,
                    "composite_implied_price_p25": 180.0,
                    "composite_implied_price": 205.0,
                    "composite_implied_price_p75": 232.0,
                },
                "quarterly_series": [
                    {
                        "period_end": "2026-09-26",
                        "fiscal_label": "2026-Q4",
                        "period_type": "Q",
                        "revenue": 100_000_000_000.0,
                        "gross_profit": 46_000_000_000.0,
                        "operating_income": 31_000_000_000.0,
                        "net_income": 25_000_000_000.0,
                        "cfo": 28_000_000_000.0,
                        "capex": 3_000_000_000.0,
                        "fcf": 25_000_000_000.0,
                        "sbc": 2_800_000_000.0,
                        "shares_diluted": 15_000_000_000.0,
                        "filed": "2026-10-30",
                    }
                ],
                "qa_flags": [],
                "tag_lineage": {},
            },
            {"actor_id": "galore_star~sec-reverse-dcf-valuation", "run_id": f"v_run_{self.valuation_calls}", "duration_ms": 150},
        )

    async def check_sec_latest_filing_date(self, cik: str) -> str | None:
        self.sec_checks += 1
        return "2026-10-30"


class FakeMarketClient:
    def __init__(self) -> None:
        self.spot_price = 228.0

    async def fetch_spot_quote(self, ticker: str) -> SpotQuote:
        return SpotQuote(
            ticker=ticker,
            price=self.spot_price,
            change_pct=1.2,
            as_of="2026-12-26",
            source="yfinance",
            fallback_chain=["yfinance:ok"],
            risk_free_rate_10y=0.042,
        )

    async def fetch_forward_consensus(self, ticker: str) -> ForwardConsensusData:
        return ForwardConsensusData(
            ticker=ticker,
            forward_eps=8.2,
            forward_pe=27.8,
            ebitda_ttm=142_000_000_000.0,
            target_low=200.0,
            target_median=245.0,
            target_high=275.0,
            analyst_count=38,
            source="yfinance",
            fallback_chain=["yfinance:ok"],
        )

    async def fetch_peer_snapshot(self, peer_ticker: str) -> PeerSnapshot:
        return PeerSnapshot(
            ticker=peer_ticker,
            company_name=f"{peer_ticker} Corp",
            forward_pe=26.0,
            ev_to_ebitda=19.0,
            source="yfinance",
            as_of="2026-12-26",
        )

    async def discover_peers(self, ticker: str) -> tuple[list[str], str]:
        return ["MSFT", "GOOGL", "QCOM"], "preset_catalog"

    def get_archetype_tags(self, ticker: str) -> list[str]:
        return []


def test_full_api_workflow_and_zero_apify_spot_refresh(tmp_path: Path) -> None:
    cfg = Settings(db_path=tmp_path / "test.db")
    db = WorkbenchDB(cfg.db_path)
    apify = FakeApifyClient()
    market = FakeMarketClient()
    app = create_app(settings=cfg, db=db, apify_client=apify, market_client=market)  # type: ignore[arg-type]
    client = TestClient(app)

    # 1. Health check
    rh = client.get("/api/health")
    assert rh.status_code == 200
    assert rh.json()["apify"]["username"] == "galore_star"

    # 2. First fetch triggers Apify once
    r1 = client.get("/api/stock/AAPL")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ticker"] == "AAPL"
    assert d1["football_field"]["current_price"] == 228.0
    assert len(d1["football_field"]["bands"]) == 7
    assert apify.forensic_calls == 1 and apify.valuation_calls == 1

    # 3. Second fetch hits L1 + L2 cache (zero Apify calls)
    r2 = client.get("/api/stock/AAPL")
    assert r2.status_code == 200
    assert apify.forensic_calls == 1 and apify.valuation_calls == 1

    # 4. Spot-only refresh updates live price without re-running Apify!
    market.spot_price = 240.0
    r3 = client.get("/api/stock/AAPL?refresh_mode=spot")
    assert r3.status_code == 200
    assert r3.json()["football_field"]["current_price"] == 240.0
    assert apify.forensic_calls == 1 and apify.valuation_calls == 1

    # 5. Custom SOTP overlays onto Football Field
    rsotp = client.put(
        "/api/stock/AAPL/sotp",
        json={
            "segments": [
                {"name": "Products", "metric_type": "ebitda", "metric_value_musd": 90000, "multiple_low": 14, "multiple_mid": 16, "multiple_high": 18},
                {"name": "Services", "metric_type": "ebitda", "metric_value_musd": 52000, "multiple_low": 26, "multiple_mid": 30, "multiple_high": 34},
            ],
            "notes": "Test SOTP",
        },
    )
    assert rsotp.status_code == 200
    r4 = client.get("/api/stock/AAPL")
    assert len(r4.json()["football_field"]["bands"]) == 8

    # 6. Prompt assembly & manual AI note archiving
    rp = client.post("/api/stock/AAPL/prompt", json={"template": "decision", "quarters_count": 8})
    assert rp.status_code == 200
    prompt_md = rp.json()["prompt_markdown"]
    assert "AAPL" in prompt_md and "严禁自行编造" in prompt_md and "一站式七锚估值全景" in prompt_md

    rn = client.post(
        "/api/stock/AAPL/notes",
        json={"template_type": "decision", "title": "My AI Analysis", "ai_response_md": "Hold near fair value."},
    )
    assert rn.status_code == 200
    notes = client.get("/api/stock/AAPL/notes").json()
    assert len(notes) == 1 and notes[0]["title"] == "My AI Analysis"

    # 7. Audit endpoint returns full lineage, active valuation params_hash, and run logs
    ra = client.get("/api/stock/AAPL/audit")
    assert ra.status_code == 200
    aud = ra.json()
    assert aud["cache_entries"]["forensic"]["present"] is True
    assert aud["cache_entries"]["valuation_active"]["present"] is True
    assert len(aud["cache_entries"]["all_l1_variants"]) >= 2
    assert len(aud["audit_runs"]) >= 2


def test_prompt_generate_llm_missing_key_and_success(tmp_path: Path) -> None:
    # 1. Without OPENAI_API_KEY, endpoint cleanly rejects with 400
    settings_no_key = Settings(db_path=tmp_path / "no_key.db", openai_api_key="")
    app_no_key = create_app(
        settings=settings_no_key,
        db=WorkbenchDB(settings_no_key.db_path),
        apify_client=FakeApifyClient(),
        market_client=FakeMarketClient(),
    )
    c_no_key = TestClient(app_no_key)
    r_err = c_no_key.post("/api/stock/AAPL/prompt/generate-llm", json={"template": "decision"})
    assert r_err.status_code == 400

    # 2. With OPENAI_API_KEY + mocked OpenAI-compatible transport, generates & archives note
    settings_ok = Settings(
        db_path=tmp_path / "with_key.db",
        openai_api_key="sk-test-local",
        openai_base_url="https://api.example.test/v1",
        openai_model="gpt-test-mini",
    )
    app_ok = create_app(
        settings=settings_ok,
        db=WorkbenchDB(settings_ok.db_path),
        apify_client=FakeApifyClient(),
        market_client=FakeMarketClient(),
    )

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "## 一、生意质地与排雷结论\nAAPL 护城河稳固，F-Score 9/9。",
                        }
                    }
                ]
            },
        )

    app_ok.state.earnings_service._llm_transport = httpx.MockTransport(_mock_handler)
    c_ok = TestClient(app_ok)
    r_gen = c_ok.post(
        "/api/stock/AAPL/prompt/generate-llm",
        json={"template": "bear_skeptic", "title": "AAPL Red Team Test", "custom_focus": "Check SBC"},
    )
    assert r_gen.status_code == 200
    payload = r_gen.json()
    assert payload["model_used"] == "gpt-test-mini"
    assert payload["note"]["title"] == "AAPL Red Team Test"
    assert payload["note"]["template_type"] == "bear_skeptic"
    assert "护城河稳固" in payload["note"]["ai_response_md"]
    assert "AAPL" in payload["prompt_markdown"]

    notes = c_ok.get("/api/stock/AAPL/notes").json()
    assert len(notes) == 1
    assert notes[0]["title"] == "AAPL Red Team Test"
    assert notes[0]["prompt_snapshot"] == payload["prompt_markdown"]

    # 3. Empty LLM response cleanly surfaces 400
    app_ok.state.earnings_service._llm_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"choices": [{"message": {"content": "   "}}]})
    )
    r_empty = c_ok.post("/api/stock/AAPL/prompt/generate-llm", json={"template": "decision"})
    assert r_empty.status_code == 400
