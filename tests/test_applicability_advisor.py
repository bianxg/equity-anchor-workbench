"""Tests for Valuation Anchor Applicability & Blind-Spot Diagnosis Engine."""

from __future__ import annotations

from backend.models import FootballFieldSummary, Provenance, SOTPModelPayload, SOTPSegment, UnifiedAnchorBand
from backend.services.applicability_advisor import diagnose_applicability


def _band(aid: str, name: str, mid: float | None) -> UnifiedAnchorBand:
    return UnifiedAnchorBand(
        anchor_id=aid,
        anchor_num=aid,
        name=name,
        category="intrinsic",
        low=mid * 0.8 if mid else None,
        mid=mid,
        high=mid * 1.2 if mid else None,
        provenance=Provenance(source="test"),
    )


def _ff(spot: float, dcf: float | None, epv: float | None, peer: float | None) -> FootballFieldSummary:
    return FootballFieldSummary(
        current_price=spot,
        bands=[
            _band("anchor_1", "Reverse", spot),
            _band("anchor_2", "DCF", dcf),
            _band("anchor_3", "EPV", epv),
            _band("anchor_4", "5Y Hist", 100.0),
            _band("anchor_5", "Peers", peer),
            _band("anchor_6", "Forward", 110.0),
            _band("anchor_7", "CapEff", 95.0),
        ],
    )


def test_mature_compounder_is_sufficient() -> None:
    ff = _ff(spot=105.0, dcf=100.0, epv=75.0, peer=108.0)
    diag = diagnose_applicability(
        ticker="COST",
        valuation_report={
            "industry_group": "operating",
            "valuation_profile": "profitable_compounder",
            "valuation_method": "dcf",
            "sic": "5331",
            "historical_avg_percentile": 55.0,
        },
        football_field=ff,
        archetype_tags=[],
        sotp_model=None,
    )
    assert diag.verdict_level == "sufficient"
    assert diag.sector_bubble_warning is None


def test_multi_segment_giant_recommends_sotp_until_added() -> None:
    ff = _ff(spot=200.0, dcf=190.0, epv=120.0, peer=205.0)
    val = {
        "industry_group": "operating",
        "valuation_profile": "profitable_compounder",
        "valuation_method": "dcf",
        "sic": "5961",
    }
    diag_no_sotp = diagnose_applicability(
        ticker="AMZN",
        valuation_report=val,
        football_field=ff,
        archetype_tags=["multi_segment"],
        sotp_model=None,
    )
    assert diag_no_sotp.verdict_level == "needs_supplement"
    assert any("SOTP" in m for m in diag_no_sotp.missing_specialized_anchors)

    sotp = SOTPModelPayload(
        segments=[SOTPSegment(name="AWS", metric_type="ebitda", metric_value_musd=50000, multiple_low=15, multiple_mid=18, multiple_high=22)]
    )
    diag_with_sotp = diagnose_applicability(
        ticker="AMZN",
        valuation_report=val,
        football_field=ff,
        archetype_tags=["multi_segment"],
        sotp_model=sotp,
    )
    assert diag_with_sotp.verdict_level == "sufficient"


def test_biotech_and_sector_bubble_warnings() -> None:
    ff_bio = _ff(spot=50.0, dcf=None, epv=None, peer=55.0)
    diag_bio = diagnose_applicability(
        ticker="CRSP",
        valuation_report={
            "industry_group": "operating",
            "valuation_profile": "growth_pre_profit",
            "valuation_method": "revenue_dcf",
            "sic": "2836",
        },
        football_field=ff_bio,
        archetype_tags=["biotech_pipeline"],
        sotp_model=None,
    )
    assert diag_bio.verdict_level == "structural_gap"
    assert any("rNPV" in m for m in diag_bio.missing_specialized_anchors)

    # Sector bubble: spot=200, peers=210 (looks cheap vs peers), but DCF=130, EPV=90, 5Y pct=85%
    ff_bub = _ff(spot=200.0, dcf=130.0, epv=90.0, peer=210.0)
    diag_bub = diagnose_applicability(
        ticker="HOT",
        valuation_report={
            "industry_group": "operating",
            "valuation_profile": "profitable_compounder",
            "valuation_method": "dcf",
            "historical_avg_percentile": 85.0,
        },
        football_field=ff_bub,
        archetype_tags=[],
        sotp_model=None,
    )
    assert diag_bub.sector_bubble_warning is not None
    assert "行业同步高估" in diag_bub.sector_bubble_warning
