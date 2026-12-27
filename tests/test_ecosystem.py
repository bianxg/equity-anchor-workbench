"""Tests for Phase 2 Ecosystem Radar: Star permanent keep, Soft-delete no-resurrection,
Adaptive 7d/15d pruning, Sync deduplication, and API routes.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.models import EcosystemMapPayload, TaiwanMonthlyRow
from backend.storage.db import WorkbenchDB


def _iso_days_ago(days: int) -> str:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def test_ecosystem_star_soft_delete_and_adaptive_7d_15d_pruning(tmp_path: Path) -> None:
    db = WorkbenchDB(tmp_path / "eco.db")

    # 1. Insert sparse dataset (<= 40 items): 10d old item SHOULD be kept (15d window), 18d old item pruned
    sparse_items = [
        {"related_ticker": "TSM", "relation": "supplier", "item_type": "news", "dedup_key": "u_old_18d", "title": "18d old", "published_at": _iso_days_ago(18)},
        {"related_ticker": "TSM", "relation": "supplier", "item_type": "news", "dedup_key": "u_mid_10d", "title": "10d old", "published_at": _iso_days_ago(10)},
        {"related_ticker": "AMD", "relation": "competitor", "item_type": "news", "dedup_key": "u_star_30d", "title": "30d starred", "published_at": _iso_days_ago(30)},
        {"related_ticker": "MSFT", "relation": "customer", "item_type": "news", "dedup_key": "u_del_1d", "title": "to delete", "published_at": _iso_days_ago(1)},
    ]
    ins, skip = db.upsert_ecosystem_items("NVDA", sparse_items)
    assert ins == 4 and skip == 0

    all_rows = db.list_ecosystem_items("NVDA")
    by_title = {r.title: r for r in all_rows}
    # Star the 30-day-old item and soft-delete the 1-day-old item
    assert db.set_ecosystem_item_starred(by_title["30d starred"].id, True) is True
    assert db.soft_delete_ecosystem_item(by_title["to delete"].id) is True

    # Prune under normal (<=40) threshold -> effective window = 15d
    p1 = db.prune_ecosystem_items("NVDA", normal_keep_days=15, dense_keep_days=7, dense_threshold=40)
    assert p1["effective_retention_days"] == 15
    assert p1["pruned_unstarred"] == 1  # only 18d old pruned
    titles_after_p1 = {r.title for r in db.list_ecosystem_items("NVDA")}
    assert "30d starred" in titles_after_p1  # starred NEVER pruned!
    assert "10d old" in titles_after_p1      # kept within 15d window
    assert "18d old" not in titles_after_p1
    assert "to delete" not in titles_after_p1

    # Re-syncing the deleted item MUST NOT resurrect it!
    ins2, skip2 = db.upsert_ecosystem_items("NVDA", [sparse_items[3]])
    assert ins2 == 0 and skip2 == 1
    assert "to delete" not in {r.title for r in db.list_ecosystem_items("NVDA")}

    # 2. Now flood with 45 recent items (> 40 dense threshold) -> window tightens to 7d, pruning the 10d old item!
    dense_batch = [
        {
            "related_ticker": "AMD",
            "relation": "competitor",
            "item_type": "news",
            "dedup_key": f"dense_{i}",
            "title": f"Recent {i}",
            "published_at": _iso_days_ago(2),
        }
        for i in range(45)
    ]
    db.upsert_ecosystem_items("NVDA", dense_batch)
    p2 = db.prune_ecosystem_items("NVDA", normal_keep_days=15, dense_keep_days=7, dense_threshold=40)
    assert p2["effective_retention_days"] == 7
    titles_after_p2 = {r.title for r in db.list_ecosystem_items("NVDA")}
    assert "10d old" not in titles_after_p2      # pruned under 7d dense cutoff!
    assert "30d starred" in titles_after_p2      # starred STILL preserved!


class FakeEcoClient:
    def get_default_ecosystem_map(self, ticker: str, fallback_peers: list[str] | None = None) -> EcosystemMapPayload:
        return EcosystemMapPayload(
            suppliers=["TSM"],
            customers=["MSFT"],
            competitors=["AMD"],
            taiwan_supply_codes=["2330"],
            source="preset_ecosystem",
        )

    async def fetch_finnhub_company_news(self, ticker: str, **kwargs: Any) -> list[dict[str, Any]]:
        return [
            {
                "dedup_key": f"https://news.example/{ticker}/1",
                "title": f"{ticker} expands AI packaging capacity",
                "summary": "Capacity up 30%",
                "url": f"https://news.example/{ticker}/1",
                "source": "Finnhub (Reuters)",
                "published_at": _iso_days_ago(1),
            }
        ]

    async def fetch_seekingalpha_rss(self, ticker: str, **kwargs: Any) -> list[dict[str, Any]]:
        return [
            {
                "dedup_key": f"https://seekingalpha.com/article/{ticker}-1",
                "title": f"{ticker}: Deep Dive On Margins",
                "summary": "",
                "url": f"https://seekingalpha.com/article/{ticker}-1",
                "source": "Seeking Alpha RSS",
                "published_at": _iso_days_ago(1),
            }
        ]

    async def fetch_yfinance_news(self, ticker: str, **kwargs: Any) -> list[dict[str, Any]]:
        return []

    async def translate_title_zh(self, title: str) -> str:
        return f"【中】{title}"

    async def fetch_taiwan_monthly_supply(self, codes: list[str]) -> list[TaiwanMonthlyRow]:
        return [
            TaiwanMonthlyRow(
                code="2330",
                name="台积电",
                role="晶圆代工",
                month="2026-11",
                revenue_ntd_b=295.4,
                mom_pct=3.1,
                yoy_pct=34.2,
                yoy_3m_avg=36.0,
            )
        ]


class FakeEcoPressClient:
    async def fetch_latest_earnings_release(self, ticker: str, **kwargs: Any) -> dict[str, Any] | None:
        if ticker == "AMD":
            return {
                "ticker": "AMD",
                "accession": "0000002488-26-000099",
                "filing_date": dt.date.today().isoformat(),
                "form": "8-K",
                "period_end": "2026-09-28",
                "release_url": "https://sec.gov/amd-pr.htm",
                "press_text": "Revenue was $7.2 billion.",
                "extracted": {"revenue_m": 7200.0, "gross_margin_pct": 53.5, "lead_summary": "Strong EPYC and MI350 growth."},
            }
        return None


class FakeEcoMarket:
    async def discover_peers(self, ticker: str) -> tuple[list[str], str]:
        return ["AMD"], "preset"

    async def fetch_earnings_surprises(self, ticker: str, limit: int = 1) -> list[Any]:
        return []


def test_ecosystem_api_sync_star_delete_and_map(tmp_path: Path) -> None:
    cfg = Settings(db_path=tmp_path / "api_eco.db")
    db = WorkbenchDB(cfg.db_path)
    app = create_app(
        settings=cfg,
        db=db,
        ecosystem_client=FakeEcoClient(),  # type: ignore[arg-type]
        edgar_press=FakeEcoPressClient(),  # type: ignore[arg-type]
        market_client=FakeEcoMarket(),  # type: ignore[arg-type]
    )
    client = TestClient(app)

    # Trigger manual sync from web endpoint (includes self NVDA + TSM + MSFT + AMD = 4 targets)
    r_sync = client.post("/api/stock/NVDA/ecosystem/sync")
    assert r_sync.status_code == 200
    sync_data = r_sync.json()
    assert sync_data["related_count"] == 4
    assert sync_data["inserted"] == 9  # 4*(1 FH + 1 SA) + 1 AMD 8-K earnings

    # Fetch overview -> verify self NVDA is placed at the VERY TOP, with SA prioritized above Finnhub!
    r_get = client.get("/api/stock/NVDA/ecosystem")
    assert r_get.status_code == 200
    ov = r_get.json()
    assert len(ov["items"]) == 9
    assert ov["items"][0]["relation"] == "self"
    assert ov["items"][0]["related_ticker"] == "NVDA"
    assert ov["items"][0]["source"] == "Seeking Alpha RSS"  # SA prioritized above Finnhub for self!
    assert ov["items"][1]["relation"] == "self"
    assert any(it["item_type"] == "earnings_filing" and it["related_ticker"] == "AMD" for it in ov["items"])
    assert any(it["title_zh"].startswith("【中】") for it in ov["items"] if it["item_type"] == "news")
    assert len(ov["taiwan_supply"]) == 1 and ov["taiwan_supply"][0]["code"] == "2330"

    # Verify SA-only filter & limit
    r_sa = client.get("/api/stock/NVDA/ecosystem?source_filter=sa&limit=5")
    assert len(r_sa.json()["items"]) == 4
    assert all(it["source"] == "Seeking Alpha RSS" for it in r_sa.json()["items"])

    # Star a competitor item & delete second item -> starred item jumps above self!
    comp_item = next(it for it in ov["items"] if it["relation"] != "self")
    second_id = ov["items"][1]["id"]
    assert client.patch(f"/api/ecosystem/items/{comp_item['id']}/star", json={"starred": True}).status_code == 200
    assert client.delete(f"/api/ecosystem/items/{second_id}").status_code == 200

    # Filter starred_only returns exactly 1
    r_star = client.get("/api/stock/NVDA/ecosystem?starred_only=true")
    assert len(r_star.json()["items"]) == 1
    assert r_star.json()["items"][0]["id"] == comp_item["id"]

    # Re-sync does not duplicate or resurrect deleted item
    r_sync2 = client.post("/api/stock/NVDA/ecosystem/sync")
    assert r_sync2.json()["inserted"] == 0
    assert len(client.get("/api/stock/NVDA/ecosystem").json()["items"]) == 8
