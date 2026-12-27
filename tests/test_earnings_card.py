"""Tests for Phase 2 Earnings Comparison Cards (8-K parsing, Prompt, JSON/MD save, Local LLM)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.clients.edgar_press_client import clean_html_to_text, extract_press_highlights
from backend.config import Settings
from backend.main import create_app
from backend.models import EarningsCardSaveRequest, EarningsPromptRequest, EarningsSurpriseItem
from backend.services.earnings_card_service import EarningsCardService, extract_json_payload
from backend.storage.db import WorkbenchDB


def test_html_cleaning_and_heuristic_extraction() -> None:
    raw_html = """
    <html><body><script>var x=1;</script>
    <h1>NVIDIA Announces Financial Results for Third Quarter Ended October 27, 2026</h1>
    <p>Quarterly revenue was $38.5 billion, up 94% from a year ago. GAAP gross margin was 74.6%.</p>
    <p>GAAP diluted earnings per share was $0.89.</p>
    <p>Outlook for the fourth quarter: revenue is expected to be $41.0 billion, plus or minus 2%.</p>
    </body></html>
    """
    txt = clean_html_to_text(raw_html)
    assert "var x=1" not in txt
    hl = extract_press_highlights(txt)
    assert hl["quarter_end"] == "2026-10-27"
    assert hl["revenue_m"] == 38500.0
    assert hl["gross_margin_pct"] == 74.6
    assert hl["eps_diluted"] == 0.89
    assert hl["guidance_snippet"] is not None and "41.0 billion" in hl["guidance_snippet"]


def test_extract_json_payload_fenced_and_fallback() -> None:
    fenced = """Here is the structured card:
```json
{
  "fiscal_quarter": "Q3 FY2027",
  "period_end": "2026-10-27",
  "report_date": "2026-11-18",
  "overall_verdict": "beat_and_raise",
  "one_line_takeaway": "数据中心超预期放量，毛利率稳健。",
  "kpi_scorecard": [
    {"metric": "总营收", "actual": "$38.5B", "consensus": "$36.2B", "yoy": "+94%", "beat_miss": "beat", "note": "全面超预期"}
  ],
  "guidance_delta": {
    "next_quarter_rev": "$41.0B vs 预期 $39.5B",
    "next_quarter_margin": "74.0%",
    "full_year_change": "raised",
    "summary": "下季指引再超一致预期"
  },
  "management_quotes": [
    {"topic": "需求", "speaker": "CEO", "quote_en": "Demand remains insane.", "summary_zh": "需求极度强劲"}
  ],
  "vs_prev_quarter": {
    "incremental_improvements": ["Blackwell 产能爬坡加速"],
    "regressions_or_risks": ["毛利率环比微降 50bps"],
    "tone_shift": "更乐观"
  }
}
```
"""
    card, err = extract_json_payload(fenced)
    assert err is None and card is not None
    assert card.fiscal_quarter == "Q3 FY2027"
    assert card.overall_verdict == "beat_and_raise"
    assert len(card.kpi_scorecard) == 1

    # Non-JSON plain Markdown degrades cleanly
    card2, err2 = extract_json_payload("## Plain Markdown Summary\n- Beat on EPS.")
    assert card2 is None and err2 is not None


class FakePressClient:
    async def fetch_latest_earnings_release(self, ticker: str, **kwargs: Any) -> dict[str, Any]:
        return {
            "ticker": ticker,
            "cik": "0001045810",
            "accession": "0001045810-26-000123",
            "filing_date": "2026-11-18",
            "form": "8-K",
            "period_end": "2026-10-27",
            "release_url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000123/pr.htm",
            "press_text": "Quarterly revenue was $38.5 billion. CEO said: Demand for AI compute remains extraordinary.",
            "extracted": {"revenue_m": 38500.0, "gross_margin_pct": 74.6},
        }


class FakeSurpriseMarketClient:
    async def fetch_earnings_surprises(self, ticker: str, limit: int = 6) -> list[EarningsSurpriseItem]:
        return [
            EarningsSurpriseItem(
                report_date="2026-11-18",
                eps_actual=0.89,
                eps_estimate=0.81,
                eps_surprise_pct=9.88,
                source="Finnhub:/stock/earnings",
            )
        ]


@pytest.mark.asyncio
async def test_earnings_prompt_baseline_and_local_llm_one_click(tmp_path: Path) -> None:
    cfg = Settings(
        db_path=tmp_path / "earn.db",
        openai_api_key="sk-test-local",
        openai_base_url="https://mock-llm.local/v1",
        openai_model="test-model",
    )
    db = WorkbenchDB(cfg.db_path)

    mock_llm_payload = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "fiscal_quarter": "Q3 FY2027",
                            "period_end": "2026-10-27",
                            "report_date": "2026-11-18",
                            "overall_verdict": "beat_and_raise",
                            "one_line_takeaway": "营收与 EPS 双双大超预期",
                            "kpi_scorecard": [
                                {"metric": "EPS", "actual": "$0.89", "consensus": "$0.81", "yoy": "+80%", "beat_miss": "beat", "note": "GAAP"}
                            ],
                            "guidance_delta": {"full_year_change": "raised", "summary": "指引上调"},
                            "management_quotes": [
                                {"topic": "需求", "speaker": "CEO", "quote_en": "Demand for AI compute remains extraordinary.", "summary_zh": "AI 算力需求强劲"}
                            ],
                            "vs_prev_quarter": {
                                "incremental_improvements": ["营收再创新高"],
                                "regressions_or_risks": ["供应仍偏紧"],
                                "tone_shift": "更乐观",
                            },
                        },
                        ensure_ascii=False,
                    )
                }
            }
        ]
    }

    def _llm_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(200, json=mock_llm_payload)

    svc = EarningsCardService(
        cfg,
        db,
        FakePressClient(),  # type: ignore[arg-type]
        FakeSurpriseMarketClient(),  # type: ignore[arg-type]
        llm_transport=httpx.MockTransport(_llm_handler),
    )

    # First save a previous quarter card so prompt automatically embeds baseline
    svc.save_card_from_response(
        "NVDA",
        EarningsCardSaveRequest(
            raw_content=json.dumps(
                {
                    "fiscal_quarter": "Q2 FY2027",
                    "period_end": "2026-07-27",
                    "report_date": "2026-08-26",
                    "overall_verdict": "beat_and_maintain",
                    "one_line_takeaway": "上季稳健达标",
                    "vs_prev_quarter": {"regressions_or_risks": ["封装产能受限"]},
                },
                ensure_ascii=False,
            )
        ),
    )

    prompt_res = await svc.build_earnings_prompt("NVDA", EarningsPromptRequest(transcript_text="CFO: CapEx discipline holds."))
    assert prompt_res["has_prev_baseline"] is True
    assert "Q2 FY2027" in prompt_res["prompt_markdown"]
    assert "封装产能受限" in prompt_res["prompt_markdown"]
    assert "CFO: CapEx discipline holds." in prompt_res["prompt_markdown"]

    # Test optional local LLM one-click generation
    llm_res = await svc.generate_card_via_local_llm("NVDA", EarningsPromptRequest())
    assert llm_res["structured_parsed"] is True
    assert llm_res["card"]["fiscal_quarter"] == "Q3 FY2027"
    assert len(db.list_earnings_cards("NVDA")) == 2


def test_earnings_api_endpoints(tmp_path: Path) -> None:
    cfg = Settings(db_path=tmp_path / "api_earn.db")
    db = WorkbenchDB(cfg.db_path)
    app = create_app(
        settings=cfg,
        db=db,
        edgar_press=FakePressClient(),  # type: ignore[arg-type]
        market_client=FakeSurpriseMarketClient(),  # type: ignore[arg-type]
    )
    client = TestClient(app)

    # Before fetching, cached_only returns not_cached cleanly without hitting SEC
    r_empty = client.get("/api/stock/NVDA/earnings/draft?cached_only=true")
    assert r_empty.status_code == 200
    assert r_empty.json()["source"] == "not_cached"

    r_draft = client.get("/api/stock/NVDA/earnings/draft")
    assert r_draft.status_code == 200
    assert r_draft.json()["form"] == "8-K"

    # Subsequent cached_only read returns the persisted 8-K draft from SQLite!
    r_cached = client.get("/api/stock/NVDA/earnings/draft?cached_only=true")
    assert r_cached.status_code == 200
    assert r_cached.json()["form"] == "8-K"
    assert "cached" in r_cached.json()["source"]

    r_save = client.post(
        "/api/stock/NVDA/earnings/cards",
        json={"raw_content": "## Q3 Note\nStrong beat.", "fiscal_quarter": "Q3 FY2027"},
    )
    assert r_save.status_code == 200
    cid = r_save.json()["card"]["id"]
    assert len(client.get("/api/stock/NVDA/earnings/cards").json()) == 1
    assert client.delete(f"/api/earnings/cards/{cid}").status_code == 200
    assert len(client.get("/api/stock/NVDA/earnings/cards").json()) == 0
