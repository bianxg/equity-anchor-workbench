"""Ecosystem News & Industry Supply-Chain Client (Finnhub News + SA RSS + yfinance + FinMind/TWSE).

Includes lightweight incremental Chinese title translation (free Google Translate endpoint,
graceful fallback to original English, never blocks syncing).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import email.utils
import json
import logging
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx

from backend.config import Settings
from backend.models import EcosystemMapPayload, TaiwanMonthlyRow
from backend.proxy_env import httpx_proxy_url

logger = logging.getLogger(__name__)

DEFAULT_ECOSYSTEM_PATH = Path(__file__).resolve().parent.parent / "data" / "default_ecosystem.json"
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"

_SA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
    "Accept": "application/xml,application/rss+xml,text/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def _load_default_ecosystem() -> dict[str, Any]:
    if not DEFAULT_ECOSYSTEM_PATH.exists():
        return {"tickers": {}, "taiwan_names": {}}
    try:
        return json.loads(DEFAULT_ECOSYSTEM_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"tickers": {}, "taiwan_names": {}}


def _has_zh(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _normalize_iso_utc(raw: str | None) -> str:
    """Normalize ISO-8601 or RFC-2822 timestamps into UTC `YYYY-MM-DDTHH:MM:SSZ`."""
    fallback = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    if not raw or not str(raw).strip():
        return fallback
    s = str(raw).strip()
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except ValueError:
        pass
    try:
        parsed = email.utils.parsedate_to_datetime(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except Exception:
        return fallback


def _parse_rss_date(raw: str | None) -> str:
    return _normalize_iso_utc(raw)


class EcosystemClient:
    """Async multi-source news, SA RSS, translation, and Taiwan monthly supply-chain client."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._catalog = _load_default_ecosystem()

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            kwargs: dict[str, Any] = {"timeout": 15.0, "follow_redirects": True}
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

    def get_default_ecosystem_map(self, ticker: str, fallback_peers: list[str] | None = None) -> EcosystemMapPayload:
        sym = ticker.strip().upper()
        entry = (self._catalog.get("tickers") or {}).get(sym)
        if isinstance(entry, dict):
            return EcosystemMapPayload(
                suppliers=entry.get("suppliers") or [],
                customers=entry.get("customers") or [],
                competitors=entry.get("competitors") or [],
                taiwan_supply_codes=entry.get("taiwan_supply_codes") or [],
                source="preset_ecosystem",
            )
        return EcosystemMapPayload(
            competitors=[p for p in (fallback_peers or []) if p != sym][:6],
            source="derived_from_peers",
        )

    async def translate_title_zh(self, title: str) -> str:
        """Free incremental English -> Chinese title translation with graceful fallback."""
        clean = (title or "").strip()
        if not clean:
            return ""
        if _has_zh(clean):
            return clean
        try:
            q = urllib.parse.quote(clean[:450])
            url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t&q={q}"
            client = self._get_client()
            r = await client.get(url, timeout=10.0)
            if r.status_code == 200:
                data = r.json()
                txt = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])
                if txt and _has_zh(txt):
                    return txt.strip()
        except Exception as exc:
            logger.debug("Title translation skipped: %s", exc)
        return ""

    async def fetch_finnhub_company_news(
        self,
        ticker: str,
        *,
        days_back: int = 14,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        key = self.settings.finnhub_api_key
        if not key:
            return []
        today = dt.date.today()
        frm = (today - dt.timedelta(days=days_back)).isoformat()
        to = today.isoformat()
        try:
            client = self._get_client()
            r = await client.get(
                "https://finnhub.io/api/v1/company-news",
                params={"symbol": ticker.strip().upper(), "from": frm, "to": to, "token": key},
                timeout=12.0,
            )
            if r.status_code != 200:
                return []
            raw = r.json()
        except Exception as exc:
            logger.debug("Finnhub news failed for %s: %s", ticker, exc)
            return []

        if not isinstance(raw, list):
            return []
        out: list[dict[str, Any]] = []
        for it in raw[:limit]:
            if not isinstance(it, dict) or not it.get("headline"):
                continue
            ts = it.get("datetime")
            pub = (
                dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
                if isinstance(ts, (int, float)) and ts > 0
                else dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
            )
            url = str(it.get("url") or "").strip()
            out.append(
                {
                    "dedup_key": url or f"fh:{ticker}:{it.get('id')}",
                    "title": str(it.get("headline") or "").strip(),
                    "summary": str(it.get("summary") or "").strip()[:500],
                    "url": url,
                    "source": f"Finnhub ({it.get('source') or 'News'})",
                    "published_at": pub,
                }
            )
        return out

    async def fetch_seekingalpha_rss(self, ticker: str, *, limit: int = 5) -> list[dict[str, Any]]:
        """Fetch Seeking Alpha Combined RSS feed (titles + links + pubDate, no cookie required)."""
        sym = ticker.strip().upper()
        url = f"https://seekingalpha.com/api/sa/combined/{sym}.xml"
        headers = dict(_SA_HEADERS)
        headers["Referer"] = f"https://seekingalpha.com/symbol/{sym}"
        try:
            client = self._get_client()
            r = await client.get(url, headers=headers, timeout=14.0)
            if r.status_code != 200 or not r.text.strip().startswith("<"):
                return []
            xml_text = r.text
        except Exception as exc:
            logger.debug("SA RSS failed for %s: %s", sym, exc)
            return []

        out: list[dict[str, Any]] = []
        try:
            root = ET.fromstring(xml_text)
            for item in root.findall(".//item")[:limit]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub_raw = item.findtext("pubDate")
                guid = (item.findtext("guid") or link).strip()
                if not title or not link:
                    continue
                out.append(
                    {
                        "dedup_key": link.split("?")[0] or guid,
                        "title": title,
                        "summary": "",
                        "url": link,
                        "source": "Seeking Alpha RSS",
                        "published_at": _parse_rss_date(pub_raw),
                    }
                )
        except ET.ParseError as exc:
            logger.debug("SA RSS XML parse error for %s: %s", sym, exc)
        return out

    @staticmethod
    def _yf_fetch_news(ticker: str, limit: int = 5) -> list[dict[str, Any]]:
        import yfinance as yf

        out: list[dict[str, Any]] = []
        try:
            raw = yf.Ticker(ticker).news or []
            for it in raw[:limit]:
                if not isinstance(it, dict):
                    continue
                content = it.get("content") if isinstance(it.get("content"), dict) else it
                title = str(content.get("title") or "").strip()
                canon = content.get("canonicalUrl") if isinstance(content.get("canonicalUrl"), dict) else {}
                link = str(canon.get("url") or content.get("link") or "").strip()
                pub = str(content.get("pubDate") or "")
                if not title or not link:
                    continue
                out.append(
                    {
                        "dedup_key": link.split("?")[0],
                        "title": title,
                        "summary": str(content.get("summary") or "")[:400],
                        "url": link,
                        "source": "Yahoo Finance",
                        "published_at": _normalize_iso_utc(pub),
                    }
                )
        except Exception as exc:
            logger.debug("yfinance news failed for %s: %s", ticker, exc)
        return out

    async def fetch_yfinance_news(self, ticker: str, *, limit: int = 5) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._yf_fetch_news, ticker, limit)

    async def fetch_taiwan_monthly_supply(self, codes: list[str]) -> list[TaiwanMonthlyRow]:
        """Fetch latest monthly revenue YoY/MoM from FinMind for Taiwan semiconductor/AI chain."""
        if not codes:
            return []
        names_map = self._catalog.get("taiwan_names") or {}
        start_date = f"{dt.date.today().year - 2}-01-01"
        rows: list[TaiwanMonthlyRow] = []

        client = self._get_client()
        for code in codes[:8]:
            meta = names_map.get(code) or {"name": code, "role": "台链"}
            try:
                r = await client.get(
                    FINMIND_URL,
                    params={
                        "dataset": "TaiwanStockMonthRevenue",
                        "data_id": code,
                        "start_date": start_date,
                    },
                    timeout=18.0,
                )
                if r.status_code != 200:
                    continue
                obj = r.json()
                data = obj.get("data") if isinstance(obj, dict) else None
                if not isinstance(data, list) or not data:
                    continue
                by_m: dict[str, float] = {}
                for rec in data:
                    try:
                        ym = f"{int(rec['revenue_year']):04d}-{int(rec['revenue_month']):02d}"
                        rev = float(rec["revenue"])
                        if rev > 0:
                            by_m[ym] = rev
                    except Exception:
                        continue
                months = sorted(by_m.keys())
                if not months:
                    continue
                latest_m = months[-1]
                rev_cur = by_m[latest_m]
                y, m = map(int, latest_m.split("-"))
                prev_m = f"{(y * 12 + m - 2) // 12:04d}-{(y * 12 + m - 2) % 12 + 1:02d}"
                yoy_m = f"{y - 1:04d}-{m:02d}"
                mom = round((rev_cur - by_m[prev_m]) / by_m[prev_m] * 100.0, 1) if prev_m in by_m else None
                yoy = round((rev_cur - by_m[yoy_m]) / by_m[yoy_m] * 100.0, 1) if yoy_m in by_m else None

                # 3-month average YoY
                yoys_3m: list[float] = []
                for mm in months[-3:]:
                    yy, mo = map(int, mm.split("-"))
                    ym_prev = f"{yy - 1:04d}-{mo:02d}"
                    if ym_prev in by_m:
                        yoys_3m.append((by_m[mm] - by_m[ym_prev]) / by_m[ym_prev] * 100.0)
                yoy_3m = round(sum(yoys_3m) / len(yoys_3m), 1) if yoys_3m else None

                rows.append(
                    TaiwanMonthlyRow(
                        code=code,
                        name=meta["name"],
                        role=meta.get("role", ""),
                        month=latest_m,
                        revenue_ntd_b=round(rev_cur / 1e9, 2),
                        mom_pct=mom,
                        yoy_pct=yoy,
                        yoy_3m_avg=yoy_3m,
                        source="FinMind",
                    )
                )
            except Exception as exc:
                logger.debug("FinMind fetch failed for %s: %s", code, exc)
        return rows
