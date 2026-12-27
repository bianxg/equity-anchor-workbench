"""Resilience & Integration tests covering:
1. WorkbenchService free SEC submissions L1 renewal (0 Apify calls on expiry)
2. ApifyActorClient 401 OAuth refresh retry via `apify info`
3. MarketDataClient waterfall fallback (FMP 402 -> Finnhub -> yfinance) & 0.0 preservation
4. EarningsCardService LLM 500/empty errors, surprises-only caching, duplicate quarter warning
5. EcosystemService skipping surprise API on existing 8-K & UTC timestamp normalization
6. scripts/sync_ecosystem.py non-zero exit code & flock guard
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest

from backend.clients.apify_client import ApifyActorClient
from backend.clients.ecosystem_client import _normalize_iso_utc
from backend.clients.market_client import MarketDataClient
from backend.config import Settings
from backend.models import (
    EarningsCardSaveRequest,
    EarningsPromptRequest,
    EarningsSurpriseItem,
    EcosystemMapPayload,
    ForwardConsensusData,
    PeerSnapshot,
    SpotQuote,
    ValuationRequestOptions,
)
from backend.services.earnings_card_service import EarningsCardService
from backend.services.ecosystem_service import EcosystemService
from backend.services.workbench_service import WorkbenchService
from backend.storage.db import WorkbenchDB, make_params_hash

_SYNC_PATH = Path(__file__).resolve().parent.parent / "scripts" / "sync_ecosystem.py"
_SPEC = importlib.util.spec_from_file_location("sync_ecosystem", _SYNC_PATH)
assert _SPEC and _SPEC.loader
_SYNC_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_SYNC_MOD)
acquire_sync_lock = _SYNC_MOD.acquire_sync_lock
run_sync = _SYNC_MOD.run_sync


class CountingApify:
    def __init__(self, sec_date: str = "2026-10-30") -> None:
        self.forensic_runs = 0
        self.valuation_runs = 0
        self.sec_checks = 0
        self.sec_date = sec_date

    async def run_forensic_screener(self, ticker: str, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        self.forensic_runs += 1
        return {"ticker": ticker, "cik": "0000320193", "as_of_filing_date": "2026-10-30"}, {"run_id": "f1"}

    async def run_valuation_engine(self, ticker: str, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        self.valuation_runs += 1
        return {
            "ticker": ticker,
            "cik": "0000320193",
            "as_of_filing_date": "2026-10-30",
            "current_price": 200.0,
            "valuation_method": "dcf",
        }, {"run_id": "v1"}

    async def check_sec_latest_filing_date(self, cik: str) -> str | None:
        self.sec_checks += 1
        return self.sec_date


class StubMarket:
    async def fetch_spot_quote(self, ticker: str) -> SpotQuote:
        return SpotQuote(ticker=ticker, price=210.0, as_of="2026-12-26", source="yfinance", risk_free_rate_10y=0.04)

    async def fetch_forward_consensus(self, ticker: str) -> ForwardConsensusData:
        return ForwardConsensusData(ticker=ticker, source="yfinance")

    async def fetch_peer_snapshot(self, peer_ticker: str) -> PeerSnapshot:
        return PeerSnapshot(ticker=peer_ticker, source="yfinance")

    async def discover_peers(self, ticker: str) -> tuple[list[str], str]:
        return [], "none"

    def get_archetype_tags(self, ticker: str) -> list[str]:
        return []


@pytest.mark.asyncio
async def test_workbench_service_free_sec_revalidation_skips_apify(tmp_path: Path) -> None:
    cfg = Settings(db_path=tmp_path / "sec_reval.db", enable_sec_filing_revalidation=True)
    db = WorkbenchDB(cfg.db_path)
    apify = CountingApify(sec_date="2026-10-30")
    svc = WorkbenchService(cfg, db, apify, StubMarket())  # type: ignore[arg-type]

    opts = ValuationRequestOptions()
    p_hash = make_params_hash(opts.l1_params_dict())

    # Seed EXPIRED L1 cache entries with latest_filing_date == 2026-10-30
    db.set_actor_cache(
        "AAPL", "forensic", {"ticker": "AAPL", "cik": "0000320193", "as_of_filing_date": "2026-10-30"},
        params_hash="default", ttl_days=-1, latest_filing_date="2026-10-30", cik="0000320193",
    )
    db.set_actor_cache(
        "AAPL", "valuation", {"ticker": "AAPL", "cik": "0000320193", "as_of_filing_date": "2026-10-30", "valuation_method": "dcf"},
        params_hash=p_hash, ttl_days=-1, latest_filing_date="2026-10-30", cik="0000320193",
    )

    res = await svc.get_stock_workbench("AAPL", refresh_mode="auto", options=opts)
    # Free SEC check confirmed no new filing -> 0 Apify runs, both L1 entries revalidated & renewed!
    assert apify.sec_checks == 2
    assert apify.forensic_runs == 0 and apify.valuation_runs == 0
    l1_statuses = [c for c in res.cache_status if c.layer == "L1_FUNDAMENTAL"]
    assert len(l1_statuses) == 2 and all(c.hit and c.revalidated for c in l1_statuses)


@pytest.mark.asyncio
async def test_apify_401_oauth_refresh_and_retry(tmp_path: Path) -> None:
    auth_file = tmp_path / "auth.json"
    auth_file.write_text(
        json.dumps({"version": 2, "activeProfile": "p1", "profiles": {"p1": {"token": "expired_tok", "username": "u1"}}}),
        encoding="utf-8",
    )
    cfg = Settings(apify_token=None, apify_auth_path=auth_file)
    seen_auth_headers: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_auth_headers.append(req.headers.get("Authorization", ""))
        if req.headers.get("Authorization") == "Bearer expired_tok":
            return httpx.Response(401, json={"error": "token expired"})
        return httpx.Response(200, json={"ok": True})

    async def fake_refresh() -> bool:
        auth_file.write_text(
            json.dumps({"version": 2, "activeProfile": "p1", "profiles": {"p1": {"token": "fresh_tok", "username": "u1"}}}),
            encoding="utf-8",
        )
        return True

    cli = ApifyActorClient(cfg, transport=httpx.MockTransport(handler))
    try:
        with patch("backend.clients.apify_client._try_refresh_apify_cli_auth", side_effect=fake_refresh):
            data = await cli._request_json("GET", "/users/me")
        assert data == {"ok": True}
        assert seen_auth_headers == ["Bearer expired_tok", "Bearer fresh_tok"]
    finally:
        await cli.aclose()


@pytest.mark.asyncio
async def test_market_client_earnings_surprise_fallback_and_zero_preservation() -> None:
    cfg = Settings(fmp_api_key="fmp_k", finnhub_api_key="fh_k")

    def handler(req: httpx.Request) -> httpx.Response:
        if "financialmodelingprep.com" in str(req.url):
            # Simulate FMP 402 limit error -> must gracefully fall back to Finnhub
            return httpx.Response(402, text="Premium Query Parameter")
        if "finnhub.io" in str(req.url) and "/stock/earnings" in req.url.path:
            return httpx.Response(200, json=[{"period": "2026-09-30", "actual": 0.0, "estimate": 0.05, "surprisePercent": -100.0}])
        return httpx.Response(404)

    mc = MarketDataClient(cfg, transport=httpx.MockTransport(handler))
    try:
        surprises = await mc.fetch_earnings_surprises("TEST", limit=4)
        assert len(surprises) == 1
        assert surprises[0].source == "Finnhub:/stock/earnings"
        assert surprises[0].eps_actual == 0.0  # 0.0 preserved!
    finally:
        await mc.aclose()


@pytest.mark.asyncio
async def test_earnings_card_llm_errors_surprises_cache_and_duplicate_warn(tmp_path: Path) -> None:
    cfg = Settings(
        db_path=tmp_path / "e_res.db",
        openai_api_key="sk-test",
        openai_base_url="https://mock.llm/v1",
        openai_model="test-m",
    )
    db = WorkbenchDB(cfg.db_path)

    class EmptyPress:
        async def fetch_latest_earnings_release(self, ticker: str, **kwargs: Any) -> None:
            return None

    class CountingSurpriseMarket:
        def __init__(self) -> None:
            self.calls = 0

        async def fetch_earnings_surprises(self, ticker: str, limit: int = 6) -> list[EarningsSurpriseItem]:
            self.calls += 1
            return [EarningsSurpriseItem(report_date="2026-11-01", eps_actual=1.5, eps_estimate=1.4, eps_surprise_pct=7.14, source="FMP")]

    mkt = CountingSurpriseMarket()
    # 1. LLM 500 error raises clear RuntimeError
    svc_500 = EarningsCardService(
        cfg, db, EmptyPress(), mkt,  # type: ignore[arg-type]
        llm_transport=httpx.MockTransport(lambda req: httpx.Response(500, text="server error")),
    )
    # Surprises cached even without 8-K HTML!
    d1 = await svc_500.get_or_fetch_draft("FOO", force=False)
    assert len(d1.surprises) == 1 and mkt.calls == 1
    d2 = await svc_500.get_or_fetch_draft("FOO", force=False)
    assert len(d2.surprises) == 1 and mkt.calls == 1  # hit SQLite cache!

    with pytest.raises(RuntimeError, match="LLM API 请求失败"):
        await svc_500.generate_card_via_local_llm("FOO", EarningsPromptRequest())

    # 2. LLM empty content raises clear RuntimeError
    svc_empty = EarningsCardService(
        cfg, db, EmptyPress(), mkt,  # type: ignore[arg-type]
        llm_transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"choices": [{"message": {"content": "   "}}]})),
    )
    with pytest.raises(RuntimeError, match="返回空内容"):
        await svc_empty.generate_card_via_local_llm("FOO", EarningsPromptRequest())

    # 3. Saving same fiscal_quarter twice surfaces duplicate_warning
    _, _, _, dup1 = svc_500.save_card_from_response("FOO", EarningsCardSaveRequest(raw_content="first", fiscal_quarter="Q4 FY2026"))
    assert dup1 is None
    _, _, _, dup2 = svc_500.save_card_from_response("FOO", EarningsCardSaveRequest(raw_content="second", fiscal_quarter="Q4 FY2026"))
    assert dup2 is not None and "Q4 FY2026" in dup2


@pytest.mark.asyncio
async def test_ecosystem_skips_surprise_for_cached_8k_and_utc_normalization(tmp_path: Path) -> None:
    # Verify non-UTC offset normalization
    assert _normalize_iso_utc("2026-12-26T16:00:00+08:00") == "2026-12-26T08:00:00Z"
    assert _normalize_iso_utc("Sat, 26 Dec 2026 08:00:00 GMT") == "2026-12-26T08:00:00Z"

    cfg = Settings(db_path=tmp_path / "eco_quota.db")
    db = WorkbenchDB(cfg.db_path)

    class StubEcoCli:
        def get_default_ecosystem_map(self, ticker: str, fallback_peers: list[str] | None = None) -> EcosystemMapPayload:
            return EcosystemMapPayload(competitors=["AMD"], source="preset")

        async def fetch_seekingalpha_rss(self, ticker: str, **kwargs: Any) -> list[dict[str, Any]]:
            return []

        async def fetch_finnhub_company_news(self, ticker: str, **kwargs: Any) -> list[dict[str, Any]]:
            return []

        async def fetch_yfinance_news(self, ticker: str, **kwargs: Any) -> list[dict[str, Any]]:
            return []

        async def fetch_taiwan_monthly_supply(self, codes: list[str]) -> list[Any]:
            return []

    class StubPress:
        async def fetch_latest_earnings_release(self, ticker: str, **kwargs: Any) -> dict[str, Any] | None:
            return {
                "ticker": ticker,
                "accession": "acc-001",
                "filing_date": "2026-12-20",
                "form": "8-K",
                "release_url": "https://sec.gov/pr.htm",
                "extracted": {"revenue_m": 5000.0},
            }

    class CountingMkt:
        def __init__(self) -> None:
            self.surprise_calls = 0

        async def discover_peers(self, ticker: str) -> tuple[list[str], str]:
            return [], "none"

        async def fetch_earnings_surprises(self, ticker: str, limit: int = 1) -> list[EarningsSurpriseItem]:
            self.surprise_calls += 1
            return []

    mkt = CountingMkt()
    svc = EcosystemService(cfg, db, StubEcoCli(), StubPress(), mkt)  # type: ignore[arg-type]

    # First sync calls surprise API for NVDA (self) + AMD = 2 calls
    await svc.sync_ticker_ecosystem("NVDA")
    assert mkt.surprise_calls == 2
    # Second sync sees both accessions already in existing_keys -> 0 extra surprise calls!
    await svc.sync_ticker_ecosystem("NVDA")
    assert mkt.surprise_calls == 2


@pytest.mark.asyncio
async def test_sync_ecosystem_cli_nonzero_exit_and_flock(tmp_path: Path) -> None:
    lock_file = tmp_path / ".test.lock"
    with acquire_sync_lock(lock_file) as first:
        assert first is True
        with acquire_sync_lock(lock_file) as second:
            assert second is False  # overlapping cron blocked!

    class FailingEcoSvc:
        def __init__(self, db: WorkbenchDB) -> None:
            self.db = db

        async def sync_ticker_ecosystem(self, ticker: str, **kwargs: Any) -> dict[str, Any]:
            if ticker == "BAD":
                raise RuntimeError("boom")
            return {"related_count": 1, "inserted": 0, "skipped": 0, "pruned_unstarred": 0, "effective_retention_days": 15}

    db = WorkbenchDB(tmp_path / "cli.db")
    rc = await run_sync(["GOOD", "BAD"], force=False, no_translate=True, svc=FailingEcoSvc(db), db=db)  # type: ignore[arg-type]
    assert rc == 1
