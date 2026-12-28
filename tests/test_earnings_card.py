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


class FakeTranscriptApifyClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run_earnings_transcripts(
        self,
        ticker: str,
        *,
        quarters: int = 2,
        output_mode: str = "slices_only",
        max_tokens: int = 5000,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        self.calls.append(
            {
                "ticker": ticker,
                "quarters": quarters,
                "output_mode": output_mode,
                "max_tokens": max_tokens,
            }
        )
        q3_item: dict[str, Any] = {
            "ticker": ticker,
            "cik": "0001045810",
            "fiscal_quarter": "Q3 FY2027",
            "fiscal_year": 2027,
            "quarter_number": 3,
            "period_end": "2026-10-27",
            "call_date": "2026-11-18",
            "filing_date": "2026-11-18",
            "status": "ok",
            "coverage_level": "full_transcript",
            "primary_source": "roic_ai",
            "sources_tried": ["roic_ai"],
            "transcript_url": "https://www.roic.ai/transcripts/NVDA",
            "word_count": 9850,
            "qa_exchange_count": 14,
            "topic_slice_count": 18,
            "llm_pack_tokens": 3920,
            "sec_aligned": True,
            "qoq_tone_verdict": "more_confident",
            "llm_context_pack": (
                "### NVDA Q3 FY2027 — AI Research Slices\n"
                "- [PR-02] CFO: Gross margin reached 74.6% with Blackwell ramping rapidly.\n"
                "- [QA-07] CEO: Demand for AI factories continues to exceed supply.\n"
            ),
        }
        q2_item: dict[str, Any] = {
            "ticker": ticker,
            "cik": "0001045810",
            "fiscal_quarter": "Q2 FY2027",
            "fiscal_year": 2027,
            "quarter_number": 2,
            "period_end": "2026-07-27",
            "call_date": "2026-08-26",
            "filing_date": "2026-08-26",
            "status": "ok",
            "coverage_level": "full_transcript",
            "primary_source": "motley_fool",
            "sources_tried": ["motley_fool"],
            "transcript_url": "https://www.fool.com/earnings/call-transcripts/nvda-q2",
            "word_count": 9100,
            "qa_exchange_count": 12,
            "topic_slice_count": 16,
            "llm_pack_tokens": 3600,
            "sec_aligned": True,
            "qoq_tone_verdict": "stable",
            "sec_press_summary": {
                "form": "8-K",
                "accession": "0001045810-26-000088",
                "filing_date": "2026-08-26",
                "period_end": "2026-07-27",
                "release_url": "https://www.sec.gov/Archives/edgar/data/1045810/q2.htm",
                "revenue_m": 30040.0,
                "eps_diluted": 0.67,
                "gross_margin_pct": 75.1,
                "guidance_snippet": "Q3 revenue expected to be $32.5 billion.",
            },
            "llm_context_pack": (
                "### NVDA Q2 FY2027 — AI Research Slices\n"
                "- [PR-02] CFO: Q2 revenue reached $30.04 billion.\n"
            ),
        }
        if output_mode == "full_and_slices":
            q3_item["full_text"] = "[PR-01] Operator: Welcome.\n[PR-02] CFO: Full verbatim transcript text..."
            q2_item["full_text"] = "[PR-01] Operator: Q2 Welcome.\n[PR-02] CFO: Q2 full text..."
        items = [q3_item, q2_item][:quarters]
        return items, {
            "actor_id": "galore_star~sec-earnings-call-transcripts",
            "run_id": f"run_tr_{len(self.calls)}",
            "duration_ms": 4200,
        }


def test_earnings_transcript_actor_api_cache_and_modes(tmp_path: Path) -> None:
    cfg = Settings(db_path=tmp_path / "api_tr.db")
    db = WorkbenchDB(cfg.db_path)
    fake_apify = FakeTranscriptApifyClient()
    app = create_app(
        settings=cfg,
        db=db,
        apify_client=fake_apify,  # type: ignore[arg-type]
        edgar_press=FakePressClient(),  # type: ignore[arg-type]
        market_client=FakeSurpriseMarketClient(),  # type: ignore[arg-type]
    )
    client = TestClient(app)

    # 1. Before any fetch, cached_only returns not_cached without invoking Apify
    r0 = client.get("/api/stock/NVDA/earnings/transcript?cached_only=true")
    assert r0.status_code == 200
    assert r0.json()["status"] == "not_cached"
    assert len(fake_apify.calls) == 0

    # 2. Fetch slices mode via Actor -> caches both Q3 & Q2 in L1 and returns latest (Q3)
    r1 = client.post(
        "/api/stock/NVDA/earnings/transcript/fetch",
        json={"mode": "slices", "force": False, "quarters": 2, "max_tokens": 5000},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["cache_hit"] is False
    assert d1["is_latest_quarter"] is True
    assert len(d1["quarters_available"]) == 2
    assert d1["quarters_available"][0]["fiscal_quarter"] == "Q3 FY2027"
    assert d1["quarters_available"][1]["fiscal_quarter"] == "Q2 FY2027"
    assert d1["coverage_level"] == "full_transcript"
    assert d1["primary_source"] == "roic_ai"
    assert d1["sec_aligned"] is True
    assert d1["qoq_tone_verdict"] == "more_confident"
    assert "[QA-07]" in d1["paste_text"]
    assert fake_apify.calls[-1]["output_mode"] == "slices_only"

    # 3. Switching to prior quarter Q2 hits SQLite L1 cache with zero extra Actor calls
    r_q2 = client.get("/api/stock/NVDA/earnings/transcript?cached_only=true&mode=slices&quarter_key=Q2%20FY2027")
    assert r_q2.status_code == 200
    d_q2 = r_q2.json()
    assert d_q2["cache_hit"] is True
    assert d_q2["is_latest_quarter"] is False
    assert d_q2["fiscal_quarter"] == "Q2 FY2027"
    assert "$30.04 billion" in d_q2["paste_text"]
    assert len(fake_apify.calls) == 1

    # 4. Historical quarter prompt isolates latest Q3 8-K press release and uses Q2 sec_press_summary
    # Save a newer Q3 card first to ensure Q3 is NOT mistakenly used as Q2's prior baseline
    client.post(
        "/api/stock/NVDA/earnings/cards",
        json={"raw_content": "## Q3 Note", "fiscal_quarter": "Q3 FY2027", "period_end": "2026-10-27"},
    )
    r_hist_prompt = client.post(
        "/api/stock/NVDA/earnings/prompt?lang=zh",
        json={
            "transcript_text": d_q2["paste_text"],
            "target_quarter": "Q2 FY2027",
            "target_period_end": "2026-07-27",
            "target_call_date": "2026-08-26",
            "is_historical_quarter": True,
        },
    )
    assert r_hist_prompt.status_code == 200
    hp = r_hist_prompt.json()
    assert hp["has_prev_baseline"] is False  # newer Q3 card was NOT used as prior baseline for Q2
    assert "历史季度补录模式" in hp["prompt_markdown"]
    assert "$30,040.0M" in hp["prompt_markdown"]  # Q2's own sec_press_summary embedded
    assert "Quarterly revenue was $38.5 billion" not in hp["prompt_markdown"]  # latest Q3 8-K isolated!

    # 5. Second latest fetch hits SQLite L1 cache with zero extra Actor calls
    r2 = client.post(
        "/api/stock/NVDA/earnings/transcript/fetch",
        json={"mode": "slices", "force": False, "quarters": 2, "max_tokens": 5000},
    )
    assert r2.status_code == 200
    assert r2.json()["cache_hit"] is True
    assert len(fake_apify.calls) == 1

    # 6. Switching to full mode calls Actor with full_and_slices and returns full_text
    r_full = client.post(
        "/api/stock/NVDA/earnings/transcript/fetch",
        json={"mode": "full", "force": False, "quarters": 2, "max_tokens": 5000},
    )
    assert r_full.status_code == 200
    assert r_full.json()["mode"] == "full"
    assert "Full verbatim transcript text" in r_full.json()["paste_text"]
    assert fake_apify.calls[-1]["output_mode"] == "full_and_slices"
    assert len(fake_apify.calls) == 2

    # 7. Audit log recorded both real Actor runs
    runs = db.list_audit_runs("NVDA")
    tr_runs = [r for r in runs if r["action"] == "fetch_earnings_transcript"]
    assert len(tr_runs) == 2


@pytest.mark.asyncio
async def test_transcript_date_mismatch_warning_and_prompt_limit(tmp_path: Path) -> None:
    cfg = Settings(db_path=tmp_path / "tr_warn.db")
    db = WorkbenchDB(cfg.db_path)

    # Seed a newer 8-K draft (2026-11-18) while the Actor returns an older quarter call (2026-08-26)
    db.upsert_earnings_draft(
        "NVDA",
        accession="0001045810-26-000123",
        filing_date="2026-11-18",
        form="8-K",
        period_end="2026-10-27",
        fiscal_label="Q3 FY2027",
        release_url="https://www.sec.gov/example.htm",
        press_text="Revenue $38.5B",
        extracted={},
        surprises=[],
    )

    class StaleQuarterApifyClient:
        async def run_earnings_transcripts(self, ticker: str, **kwargs: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            return (
                [
                    {
                        "ticker": ticker,
                        "fiscal_quarter": "Q2 FY2027",
                        "call_date": "2026-08-26",
                        "status": "ok",
                        "coverage_level": "full_transcript",
                        "primary_source": "motley_fool",
                        "llm_context_pack": "Older Q2 slices",
                    }
                ],
                {"actor_id": "galore_star~sec-earnings-call-transcripts", "run_id": "run_stale", "duration_ms": 1500},
            )

    svc = EarningsCardService(
        cfg,
        db,
        FakePressClient(),  # type: ignore[arg-type]
        FakeSurpriseMarketClient(),  # type: ignore[arg-type]
        apify_client=StaleQuarterApifyClient(),  # type: ignore[arg-type]
    )
    res = await svc.get_or_fetch_transcript("NVDA", mode="slices", force=True, lang="zh")
    assert any("季度日期偏差提醒" in w for w in res.warnings)

    # Verify transcripts > 16,000 chars (up to 32,000) are preserved intact in earnings prompt
    long_slices = "A" * 20000 + "TAIL_MARKER_QA_99"
    prompt_res = await svc.build_earnings_prompt("NVDA", EarningsPromptRequest(transcript_text=long_slices))
    assert "TAIL_MARKER_QA_99" in prompt_res["prompt_markdown"]


@pytest.mark.asyncio
async def test_apify_client_run_earnings_transcripts_picks_latest_quarter(tmp_path: Path) -> None:
    from backend.clients.apify_client import ApifyActorClient

    captured_input: dict[str, Any] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "/acts/galore_star~sec-earnings-call-transcripts/runs" in request.url.path:
            captured_input.update(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                201,
                json={"data": {"id": "run_tr_abc", "status": "SUCCEEDED", "defaultDatasetId": "ds_tr_1"}},
            )
        if request.method == "GET" and "/datasets/ds_tr_1/items" in request.url.path:
            # Return older quarter first to verify client sorts newest-first while preserving all quarters
            return httpx.Response(
                200,
                json=[
                    {
                        "ticker": "AAPL",
                        "fiscal_quarter": "Q3 FY2026",
                        "fiscal_year": 2026,
                        "quarter_number": 3,
                        "call_date": "2026-08-01",
                        "coverage_level": "full_transcript",
                        "llm_context_pack": "Older Q3",
                    },
                    {
                        "ticker": "AAPL",
                        "fiscal_quarter": "Q4 FY2026",
                        "fiscal_year": 2026,
                        "quarter_number": 4,
                        "call_date": "2026-11-01",
                        "coverage_level": "full_transcript",
                        "llm_context_pack": "Latest Q4 slices",
                    },
                ],
            )
        return httpx.Response(404, json={"error": "not found"})

    cfg = Settings(
        db_path=tmp_path / "apify_tr.db",
        apify_token="apify_api_test_token",
        fmp_api_key="fmp_secret",
    )
    cli = ApifyActorClient(cfg, transport=httpx.MockTransport(_handler))
    try:
        items, meta = await cli.run_earnings_transcripts("aapl", quarters=2, output_mode="slices_only", max_tokens=4500)
    finally:
        await cli.aclose()

    assert captured_input["tickers"] == ["AAPL"]
    assert captured_input["quarters"] == 2
    assert captured_input["outputMode"] == "slices_only"
    assert captured_input["maxTokens"] == 4500
    assert captured_input["includeQoqDiff"] is True
    assert captured_input["fmpApiKey"] == "fmp_secret"
    assert len(items) == 2
    assert items[0]["fiscal_quarter"] == "Q4 FY2026"
    assert items[1]["fiscal_quarter"] == "Q3 FY2026"
    assert meta["items_returned"] == 2
