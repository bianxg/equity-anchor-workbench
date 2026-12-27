"""Tests for SQLite tiered caching, parameter hash isolation, and Apify CLI auth resolution."""

from __future__ import annotations

import json
from pathlib import Path

from backend.clients.apify_client import resolve_apify_auth
from backend.config import Settings
from backend.models import SOTPModelPayload, SOTPSegment
from backend.storage.db import WorkbenchDB, make_params_hash


def test_actor_cache_isolation_and_renewal(tmp_path: Path) -> None:
    db = WorkbenchDB(tmp_path / "wb.db")
    h1 = make_params_hash({"sbc_treatment": "deduct_from_fcf", "capex_basis": "total_capex"})
    h2 = make_params_hash({"sbc_treatment": "ignore", "capex_basis": "total_capex"})
    assert h1 != h2

    db.set_actor_cache(
        "AAPL",
        "valuation",
        {"primary_fair_value": 180.0},
        params_hash=h1,
        ttl_days=7,
        latest_filing_date="2026-10-30",
        cik="0000320193",
        apify_run_id="run_1",
    )
    db.set_actor_cache(
        "AAPL",
        "valuation",
        {"primary_fair_value": 205.0},
        params_hash=h2,
        ttl_days=7,
        latest_filing_date="2026-10-30",
        cik="0000320193",
        apify_run_id="run_2",
    )

    c1 = db.get_actor_cache("aapl", "valuation", h1)
    c2 = db.get_actor_cache("AAPL", "valuation", h2)
    assert c1 is not None and c1["is_fresh"] is True
    assert c1["payload"]["primary_fair_value"] == 180.0
    assert c2 is not None and c2["payload"]["primary_fair_value"] == 205.0

    # Force expire h1, then renew via extend_actor_cache_ttl
    db.set_actor_cache("AAPL", "valuation", {"primary_fair_value": 180.0}, params_hash=h1, ttl_days=-1)
    expired = db.get_actor_cache("AAPL", "valuation", h1)
    assert expired is not None and expired["is_fresh"] is False

    db.extend_actor_cache_ttl("AAPL", "valuation", params_hash=h1, ttl_days=7)
    renewed = db.get_actor_cache("AAPL", "valuation", h1)
    assert renewed is not None and renewed["is_fresh"] is True


def test_watchlist_peers_sotp_and_notes_crud(tmp_path: Path) -> None:
    db = WorkbenchDB(tmp_path / "wb.db")
    db.upsert_watchlist("nvda", name="NVIDIA Corp", tags=["semi"])
    wl = db.list_watchlist()
    assert len(wl) == 1 and wl[0]["ticker"] == "NVDA" and wl[0]["name"] == "NVIDIA Corp"

    db.set_custom_peers("NVDA", ["AMD", "AVGO", "MRVL"])
    assert db.get_custom_peers("NVDA") == ["AMD", "AVGO", "MRVL"]

    sotp = SOTPModelPayload(
        segments=[
            SOTPSegment(
                name="AWS",
                metric_type="ebitda",
                metric_value_musd=50000,
                multiple_low=15,
                multiple_mid=20,
                multiple_high=25,
            )
        ],
        notes="Test SOTP",
    )
    db.set_sotp_model("AMZN", sotp)
    loaded = db.get_sotp_model("AMZN")
    assert loaded is not None and len(loaded.segments) == 1 and loaded.segments[0].name == "AWS"

    note = db.add_ai_note(
        "NVDA",
        template_type="decision",
        title="Q4 Review",
        prompt_snapshot="prompt",
        ai_response_md="## Conclusion\nStrong moat.",
    )
    assert note.id > 0
    notes = db.list_ai_notes("NVDA")
    assert len(notes) == 1 and notes[0].title == "Q4 Review"
    assert db.delete_ai_note(note.id) is True
    assert db.list_ai_notes("NVDA") == []


def test_apify_auth_resolution_v2_and_env_override(tmp_path: Path) -> None:
    auth_file = tmp_path / "auth.json"
    auth_file.write_text(
        json.dumps(
            {
                "version": 2,
                "activeProfile": "prof_1",
                "profiles": {
                    "prof_1": {
                        "username": "galore_star",
                        "authMethod": "oauth",
                        "token": "cli_secret_token_123",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    s_cli = Settings(apify_token=None, apify_auth_path=auth_file)
    info_cli = resolve_apify_auth(s_cli)
    assert info_cli.configured is True
    assert info_cli.token == "cli_secret_token_123"
    assert info_cli.username == "galore_star"
    assert info_cli.source.startswith("apify_cli:")

    s_env = Settings(apify_token="env_override_token", apify_auth_path=auth_file)
    info_env = resolve_apify_auth(s_env)
    assert info_env.token == "env_override_token"
    assert info_env.source == "env:APIFY_TOKEN"
