"""Generic async SEC EDGAR 8-K (Item 2.02 Ex.99.1) & 6-K earnings press release client.

Generalized from invest_cursor/scripts/fetch_official_earnings.py to work for any US
public ticker (automatic CIK resolution via SEC company_tickers.json + rate-limited access).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html as html_lib
import logging
import re
import time
from typing import Any

import httpx

from backend.config import Settings
from backend.proxy_env import httpx_proxy_url

logger = logging.getLogger(__name__)

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
SEC_ARCHIVE_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accn_nodash}/index.json"
SEC_ARCHIVE_DOC = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accn_nodash}/{name}"

_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}


def clean_html_to_text(raw_html: str, max_chars: int = 24000) -> str:
    """Strip HTML tags cleanly while preserving paragraph breaks for quote extraction."""
    txt = re.sub(r"<script\b[^>]*>.*?</script>", " ", raw_html, flags=re.I | re.S)
    txt = re.sub(r"<style\b[^>]*>.*?</style>", " ", txt, flags=re.I | re.S)
    txt = re.sub(r"</?(?:p|div|tr|li|h[1-6]|br)\b[^>]*>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html_lib.unescape(txt)
    lines = [re.sub(r"[ \t\r\xa0]+", " ", ln).strip() for ln in txt.splitlines()]
    lines = [ln for ln in lines if ln]
    joined = "\n".join(lines)
    return joined[:max_chars]


def _parse_readable_date(s: str | None) -> str | None:
    if not s:
        return None
    m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})", s)
    if not m:
        return None
    mon = _MONTHS.get(m.group(1)[:3].lower())
    if not mon:
        return None
    try:
        return dt.date(int(m.group(3)), mon, int(m.group(2))).isoformat()
    except ValueError:
        return None


def _to_million(val_str: str, unit: str) -> float | None:
    try:
        v = float(val_str.replace(",", ""))
    except ValueError:
        return None
    u = (unit or "").lower()
    if u.startswith("b"):
        return round(v * 1000.0, 2)
    return round(v, 2)


def extract_press_highlights(text: str) -> dict[str, Any]:
    """Heuristic extraction of key metrics & outlook snippet from earnings press release."""
    flat = re.sub(r"\s+", " ", text)

    qe_m = re.search(
        r"(?:quarter|three months|period)\s+ended\s+([A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4})",
        flat,
        re.I,
    )
    quarter_end = _parse_readable_date(qe_m.group(1)) if qe_m else None

    rev_m = re.search(
        r"(?:quarterly\s+|total\s+)?revenue[s]?\s+(?:was|were|of|is|totaled|reached)?\s*\$?([\d,]+(?:\.\d+)?)\s*(billion|million)\b",
        flat,
        re.I,
    )
    revenue_m = _to_million(rev_m.group(1), rev_m.group(2)) if rev_m else None

    eps_m = re.search(
        r"(?:diluted\s+earnings\s+per\s+share|earnings\s+per\s+diluted\s+share|diluted\s+EPS)\s+(?:was|were|of)?\s*\$?([\d,]+(?:\.\d+)?)",
        flat,
        re.I,
    )
    eps_diluted = None
    if eps_m:
        try:
            eps_diluted = float(eps_m.group(1).replace(",", ""))
        except ValueError:
            eps_diluted = None

    gm_m = re.search(r"gross\s+margin\s+(?:was|were|of|reached)?\s*([\d]+(?:\.\d+)?)\s*%", flat, re.I)
    gross_margin_pct = float(gm_m.group(1)) if gm_m else None

    # Extract concise outlook/guidance sentence if present (don't break on decimal points like $41.0)
    guide_m = re.search(
        r"((?:outlook|guidance|expects|for the (?:first|second|third|fourth|next) quarter)[^\n]{20,260}?(?:\.(?:\s|$)|$))",
        flat,
        re.I,
    )
    guidance_snippet = guide_m.group(1).strip() if guide_m else None

    # First 2 informative paragraphs as human-readable lead
    paras = [p for p in text.splitlines() if len(p) >= 55]
    lead_summary = " ".join(paras[:3])[:700]

    return {
        "quarter_end": quarter_end,
        "revenue_m": revenue_m,
        "eps_diluted": eps_diluted,
        "gross_margin_pct": gross_margin_pct,
        "guidance_snippet": guidance_snippet,
        "lead_summary": lead_summary,
    }


class EdgarPressClient:
    """Async SEC EDGAR press release & recent filing fetcher (rate-limited <= 6 req/s)."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._ticker_map: dict[str, str] | None = None
        self._rate_lock = asyncio.Lock()
        self._last_req = 0.0

    def _headers(self, accept: str = "application/json, text/html, */*") -> dict[str, str]:
        return {
            "User-Agent": self.settings.sec_user_agent,
            "Accept": accept,
            "Accept-Encoding": "gzip, deflate",
        }

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            kwargs: dict[str, Any] = {"timeout": 20.0, "follow_redirects": True}
            if self._transport is not None:
                kwargs["transport"] = self._transport
            else:
                proxy = httpx_proxy_url()
                if proxy:
                    kwargs["proxy"] = proxy
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def _sec_get(self, url: str) -> httpx.Response | None:
        async with self._rate_lock:
            now = time.monotonic()
            wait = 0.16 - (now - self._last_req)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_req = time.monotonic()
        try:
            client = self._get_client()
            r = await client.get(url, headers=self._headers())
            if r.status_code == 200:
                return r
        except Exception as exc:
            logger.debug("SEC GET %s failed: %s", url, exc)
        return None

    async def resolve_cik(self, ticker: str, known_cik: str | None = None) -> str | None:
        if known_cik:
            digits = "".join(ch for ch in str(known_cik) if ch.isdigit())
            if digits:
                return digits.zfill(10)
        sym = ticker.strip().upper()
        if self._ticker_map is None:
            r = await self._sec_get(SEC_TICKERS_URL)
            if r is not None:
                try:
                    raw = r.json()
                    mapping: dict[str, str] = {}
                    for entry in raw.values():
                        if isinstance(entry, dict) and entry.get("ticker") and entry.get("cik_str") is not None:
                            mapping[str(entry["ticker"]).upper()] = str(entry["cik_str"]).zfill(10)
                    self._ticker_map = mapping
                except Exception:
                    self._ticker_map = {}
            else:
                self._ticker_map = {}
        return self._ticker_map.get(sym)

    async def fetch_latest_earnings_release(
        self,
        ticker: str,
        *,
        known_cik: str | None = None,
        max_age_days: int | None = None,
    ) -> dict[str, Any] | None:
        """Fetch the latest 8-K (Item 2.02) or 6-K earnings press release text & metadata."""
        cik = await self.resolve_cik(ticker, known_cik=known_cik)
        if not cik:
            return None

        r = await self._sec_get(SEC_SUBMISSIONS_URL.format(cik=cik))
        if r is None:
            return None
        try:
            data = r.json()
        except ValueError:
            return None

        rec = (data.get("filings") or {}).get("recent") or {}
        forms = rec.get("form") or []
        accs = rec.get("accessionNumber") or []
        items_list = rec.get("items") or []
        dates = rec.get("filingDate") or []
        report_dates = rec.get("reportDate") or []

        cutoff_iso: str | None = None
        if max_age_days is not None:
            cutoff_iso = (dt.date.today() - dt.timedelta(days=max_age_days)).isoformat()

        # Candidate filings: 8-K with Item 2.02 first, then 6-K for foreign private issuers
        candidates_8k: list[tuple[str, str, str, str | None]] = []
        candidates_6k: list[tuple[str, str, str, str | None]] = []

        for idx, form in enumerate(forms):
            fdate = str(dates[idx] or "")[:10] if idx < len(dates) else ""
            if cutoff_iso and fdate and fdate < cutoff_iso:
                continue
            acc = str(accs[idx] or "") if idx < len(accs) else ""
            rdate = str(report_dates[idx] or "")[:10] if idx < len(report_dates) and report_dates[idx] else None
            if form == "8-K":
                raw_items = items_list[idx] if idx < len(items_list) else ""
                items_str = ",".join(raw_items) if isinstance(raw_items, list) else str(raw_items or "")
                if "2.02" in items_str:
                    candidates_8k.append((fdate, acc, "8-K", rdate))
            elif form == "6-K":
                candidates_6k.append((fdate, acc, "6-K", rdate))

        candidates = sorted(candidates_8k, key=lambda x: x[0], reverse=True)[:3]
        if not candidates:
            candidates = sorted(candidates_6k, key=lambda x: x[0], reverse=True)[:4]

        cik_int = str(int(cik))
        for fdate, acc, form, rdate in candidates:
            accn_nodash = acc.replace("-", "")
            idx_resp = await self._sec_get(SEC_ARCHIVE_INDEX.format(cik_int=cik_int, accn_nodash=accn_nodash))
            if idx_resp is None:
                continue
            try:
                dir_items = (idx_resp.json() or {}).get("directory", {}).get("item", [])
                names = [str(it.get("name") or "") for it in dir_items if isinstance(it, dict)]
            except ValueError:
                continue

            html_names = [
                n for n in names if n.lower().endswith((".htm", ".html")) and "index" not in n.lower()
            ]
            # Prioritize Exhibit 99.1 / press release HTML files
            preferred = [
                n for n in html_names if re.search(r"(ex.?99|99[-_.]?1|_pr|pr\.|press|earn|release)", n, re.I)
            ] or html_names

            for name in preferred[:4]:
                doc_url = SEC_ARCHIVE_DOC.format(cik_int=cik_int, accn_nodash=accn_nodash, name=name)
                doc_resp = await self._sec_get(doc_url)
                if doc_resp is None:
                    continue
                cleaned = clean_html_to_text(doc_resp.text, max_chars=24000)
                if re.search(r"revenue", cleaned, re.I) and re.search(
                    r"(?:earnings\s+per|diluted\s+share|net\s+income|operating\s+income|quarter)",
                    cleaned,
                    re.I,
                ):
                    extracted = extract_press_highlights(cleaned)
                    return {
                        "ticker": ticker.strip().upper(),
                        "cik": cik,
                        "accession": acc,
                        "filing_date": fdate,
                        "form": form,
                        "period_end": extracted.get("quarter_end") or rdate,
                        "release_url": doc_url,
                        "press_text": cleaned,
                        "extracted": extracted,
                    }
        return None
