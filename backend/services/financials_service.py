"""Multi-period quarterly and annual financial statements normalization & margin/growth calculations."""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

from backend.models import FinancialPeriodRow, FinancialsSeriesPayload


def _f(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        x = float(val)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _pct(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or abs(den) < 1e-9:
        return None
    return round(num / den * 100.0, 2)


def _growth_pct(curr: float | None, prev: float | None) -> float | None:
    if curr is None or prev is None or abs(prev) < 1e-9:
        return None
    if prev < 0 and curr > 0:
        return None  # swing from loss to profit; avoid misleading negative %
    return round((curr - prev) / abs(prev) * 100.0, 2)


def _parse_date(date_str: str | None) -> dt.date | None:
    if not date_str:
        return None
    try:
        return dt.date.fromisoformat(str(date_str)[:10])
    except ValueError:
        return None


def _find_prior_by_days(
    ordered: list[dict[str, Any]],
    dates: list[dt.date | None],
    curr_idx: int,
    *,
    target_days: int,
    min_days: int,
    max_days: int,
) -> dict[str, Any] | None:
    """Match prior comparable period by actual calendar day distance instead of fragile array index."""
    curr_dt = dates[curr_idx]
    if curr_dt is None:
        return None
    best_rec: dict[str, Any] | None = None
    best_err: int | None = None
    for j in range(curr_idx - 1, -1, -1):
        prev_dt = dates[j]
        if prev_dt is None:
            continue
        delta = (curr_dt - prev_dt).days
        if delta > max_days:
            break
        if min_days <= delta <= max_days:
            err = abs(delta - target_days)
            if best_err is None or err < best_err:
                best_err = err
                best_rec = ordered[j]
    return best_rec


def _merge_period_lists(
    primary: list[dict[str, Any]],
    secondary: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge PeriodRecord dicts keyed by period_end, preferring non-null fields from primary."""
    by_end: dict[str, dict[str, Any]] = {}
    for rec in secondary:
        end = rec.get("period_end")
        if end:
            by_end[str(end)] = dict(rec)
    for rec in primary:
        end = rec.get("period_end")
        if not end:
            continue
        key = str(end)
        if key not in by_end:
            by_end[key] = dict(rec)
        else:
            merged = dict(by_end[key])
            for k, v in rec.items():
                if v is not None and v != "":
                    merged[k] = v
            by_end[key] = merged
    return [by_end[k] for k in sorted(by_end.keys())]


def _build_rows(raw_periods: list[dict[str, Any]], period_type: str) -> list[FinancialPeriodRow]:
    # Sort ascending to match prior periods by actual date cleanly, then return descending (latest first)
    ordered = sorted(raw_periods, key=lambda r: str(r.get("period_end") or ""))
    dates = [_parse_date(r.get("period_end")) for r in ordered]
    rows: list[FinancialPeriodRow] = []

    for idx, rec in enumerate(ordered):
        rev = _f(rec.get("revenue"))
        gp = _f(rec.get("gross_profit"))
        if gp is None and rev is not None and _f(rec.get("cogs")) is not None:
            gp = rev - float(rec["cogs"])
        op = _f(rec.get("operating_income"))
        ni_common = _f(rec.get("net_income_common"))
        ni = ni_common if ni_common is not None else _f(rec.get("net_income"))
        cfo = _f(rec.get("cfo"))
        capex = _f(rec.get("capex"))
        fcf = _f(rec.get("fcf"))
        if fcf is None and cfo is not None and capex is not None:
            fcf = cfo - abs(capex)
        sbc = _f(rec.get("sbc"))
        oe_fcf = _f(rec.get("fcf_sbc_adjusted"))
        if oe_fcf is None and fcf is not None and sbc is not None:
            oe_fcf = fcf - abs(sbc)

        shares_dil = _f(rec.get("shares_diluted"))
        shares = shares_dil if shares_dil is not None else _f(rec.get("shares_basic"))
        eps = round(ni / shares, 3) if (ni is not None and shares is not None and shares > 0) else None

        cash_eq = _f(rec.get("cash_and_equivalents"))
        st_inv = _f(rec.get("short_term_investments"))
        cash_total = (cash_eq or 0.0) + (st_inv or 0.0) if (cash_eq is not None or st_inv is not None) else None

        debt_combined = _f(rec.get("total_debt_combined"))
        if debt_combined is not None:
            total_debt = debt_combined
        else:
            sd = _f(rec.get("short_term_debt"))
            ld = _f(rec.get("long_term_debt"))
            total_debt = (sd or 0.0) + (ld or 0.0) if (sd is not None or ld is not None) else None

        # Date-anchored YoY (365 ± 45 days) and QoQ (60–125 days) so missing quarters never mismatch
        prev_yoy = _find_prior_by_days(ordered, dates, idx, target_days=365, min_days=320, max_days=410)
        prev_qoq = (
            _find_prior_by_days(ordered, dates, idx, target_days=91, min_days=60, max_days=125)
            if period_type == "Q"
            else None
        )

        rev_yoy = _growth_pct(rev, _f(prev_yoy.get("revenue"))) if prev_yoy else None
        rev_qoq = _growth_pct(rev, _f(prev_qoq.get("revenue"))) if prev_qoq else None
        op_yoy = _growth_pct(op, _f(prev_yoy.get("operating_income"))) if prev_yoy else None

        rows.append(
            FinancialPeriodRow(
                period_end=str(rec.get("period_end") or ""),
                fiscal_label=str(rec.get("fiscal_label") or rec.get("period_end") or ""),
                period_type="Q" if period_type == "Q" else "FY",
                form=str(rec.get("form") or ""),
                filed=str(rec.get("filed") or ""),
                is_derived_q4=bool(rec.get("is_derived_q4", False)),
                derived_q4_unreliable=bool(rec.get("derived_q4_unreliable", False)),
                revenue=rev,
                revenue_yoy_pct=rev_yoy,
                revenue_qoq_pct=rev_qoq,
                gross_profit=gp,
                gross_margin_pct=_pct(gp, rev),
                operating_income=op,
                operating_margin_pct=_pct(op, rev),
                operating_income_yoy_pct=op_yoy,
                net_income=ni,
                net_margin_pct=_pct(ni, rev),
                eps_diluted=eps,
                cfo=cfo,
                capex=capex,
                fcf=fcf,
                fcf_margin_pct=_pct(fcf, rev),
                sbc=sbc,
                owner_earnings_fcf=oe_fcf,
                sbc_pct_of_rev=_pct(abs(sbc) if sbc is not None else None, rev),
                cash_total=cash_total,
                total_debt=total_debt,
                stockholders_equity=_f(rec.get("stockholders_equity")),
                shares_diluted=shares,
            )
        )

    rows.reverse()  # latest period first
    return rows


def build_financials_series(
    valuation_report: dict[str, Any] | None,
    forensic_report: dict[str, Any] | None,
) -> FinancialsSeriesPayload:
    """Merge quarterly and annual financial statements from both Apify actors without currency mixing."""
    val_q = (valuation_report or {}).get("quarterly_series") or []
    for_q = (forensic_report or {}).get("quarterly_series") or []
    val_a = (valuation_report or {}).get("annual_series") or []
    for_a = (forensic_report or {}).get("annual_series") or []

    val_cur = str((valuation_report or {}).get("currency") or "").upper() or None
    for_cur = str((forensic_report or {}).get("currency") or "").upper() or None
    native_currency = (valuation_report or {}).get("native_currency") or for_cur
    fx_rate_used = _f((valuation_report or {}).get("fx_rate_used"))

    same_currency = (not val_cur) or (not for_cur) or (val_cur == for_cur)
    if same_currency:
        merged_q = _merge_period_lists(val_q, for_q)
        merged_a = _merge_period_lists(val_a, for_a)
        currency = val_cur or for_cur or "USD"
    else:
        # Valuation report is FX-converted (e.g. USD) while forensic report is in native currency (e.g. TWD/EUR).
        # Prefer valuation_report consistently when it has periods; only fall back to forensic_report with its TRUE currency!
        if val_q or val_a:
            merged_q = val_q
            merged_a = val_a
            currency = val_cur or "USD"
        else:
            merged_q = for_q
            merged_a = for_a
            currency = for_cur or "USD"

    lineage: dict[str, list[str]] = {}
    for src in (forensic_report, valuation_report):
        tl = (src or {}).get("tag_lineage")
        if isinstance(tl, dict):
            for k, v in tl.items():
                if isinstance(v, list):
                    existing = lineage.setdefault(k, [])
                    for tag in v:
                        if tag not in existing:
                            existing.append(tag)

    return FinancialsSeriesPayload(
        currency=currency,
        native_currency=str(native_currency) if native_currency else None,
        fx_rate_used=fx_rate_used,
        quarterly=_build_rows(merged_q, "Q"),
        annual=_build_rows(merged_a, "FY"),
        source="SEC EDGAR XBRL (Apify Forensic + Valuation)",
        tag_lineage=lineage,
    )
