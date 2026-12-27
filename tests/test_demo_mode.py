"""Tests for bundled offline demo fixtures and zero-API-key demo mode."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.services.demo_fixtures import list_demo_tickers, load_demo_fixture

FORBIDDEN_KEYS = {"apify_run_id", "dataset_id", "run_id", "username", "auth_source", "user_agent", "userAgent"}


def _assert_no_forbidden_keys(obj: object) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k not in FORBIDDEN_KEYS, f"Sensitive/internal key leaked in demo fixture: {k}"
            _assert_no_forbidden_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_forbidden_keys(item)


def test_demo_fixtures_present_and_sanitized() -> None:
    tickers = list_demo_tickers()
    assert {"AAPL", "NVDA", "TSM"}.issubset(set(tickers))
    for tk in tickers:
        fx = load_demo_fixture(tk)
        assert fx is not None
        assert fx.get("is_demo") is True
        assert fx.get("ticker") == tk
        assert fx.get("snapshot_date")
        assert isinstance(fx.get("forensic_report"), dict)
        assert isinstance(fx.get("valuation_report"), dict)
        _assert_no_forbidden_keys(fx)


def test_demo_fixture_rejects_path_traversal() -> None:
    assert load_demo_fixture("../config") is None
    assert load_demo_fixture("AAPL/../../etc") is None
    assert load_demo_fixture("") is None


def test_offline_demo_api_flow_zero_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        db_path=tmp_path / "demo_test.db",
        apify_token=None,
        apify_auth_path=tmp_path / "missing_auth.json",
        openai_api_key=None,
        finnhub_api_key=None,
        fmp_api_key=None,
        demo_mode=False,
    )
    app = create_app(settings=settings)

    # Ensure zero network calls occur even if someone triggers spot/market client methods.
    async def _boom(*_args, **_kwargs):
        raise AssertionError("External client should never be called in offline demo mode!")

    with TestClient(app) as client:
        monkeypatch.setattr(app.state.service.apify, "run_forensic_screener", _boom)
        monkeypatch.setattr(app.state.service.apify, "run_valuation_engine", _boom)
        monkeypatch.setattr(app.state.service.market, "fetch_spot_quote", _boom)
        monkeypatch.setattr(app.state.service.market, "fetch_forward_consensus", _boom)
        monkeypatch.setattr(app.state.service.market, "fetch_peer_snapshot", _boom)

        health = client.get("/api/health").json()
        assert health["apify"]["configured"] is False
        assert {"AAPL", "NVDA", "TSM"}.issubset(set(health["demo"]["available_tickers"]))

        for tk in ("AAPL", "NVDA", "TSM"):
            res = client.get(f"/api/stock/{tk}")
            assert res.status_code == 200
            body = res.json()
            assert body["is_demo"] is True
            assert body["demo_snapshot_date"]
            assert body["cache_status"][0]["layer"] == "DEMO_SNAPSHOT"
            assert body["football_field"]["current_price"] is not None
            assert len(body["football_field"]["bands"]) >= 6
            assert body["forensic_report"] is not None
            assert any("离线演示快照" in w for w in body["warnings"])

            audit = client.get(f"/api/stock/{tk}/audit")
            assert audit.status_code == 200
            assert audit.json()["is_demo"] is True

        # Prompt workshop also works cleanly offline on demo data.
        pr = client.post("/api/stock/NVDA/prompt", json={"template": "decision"})
        assert pr.status_code == 200
        assert "NVDA" in pr.json()["prompt_markdown"]

        # English mode (lang=en) returns native English anchors, diagnosis, demo banner, and prompts.
        res_en = client.get("/api/stock/NVDA?lang=en")
        assert res_en.status_code == 200
        body_en = res_en.json()
        assert body_en["is_demo"] is True
        assert any("offline demo snapshot" in w.lower() for w in body_en["warnings"])
        anchor_nums_en = [b["anchor_num"] for b in body_en["football_field"]["bands"]]
        assert "Anchor 1" in anchor_nums_en and "Anchor 2" in anchor_nums_en
        assert "Anchor" in body_en["applicability"]["anchor_matrix"][0]["anchor_name"]

        pr_en = client.post("/api/stock/NVDA/prompt?lang=en", json={"template": "decision"})
        assert pr_en.status_code == 200
        md_en = pr_en.json()["prompt_markdown"]
        assert "Strict Anti-Hallucination Rules" in md_en
        assert "7-Anchor Valuation Panorama" in md_en

        # Interactive guide route serves docs/user_guide.html
        guide = client.get("/guide")
        assert guide.status_code == 200
        assert "Equity Anchor Workbench" in guide.text

        # Demo views do not pollute watchlist.
        wl = client.get("/api/watchlist").json()
        assert wl["items"] == []
