"""Multi-source supplemental market data client with fallback chain: yfinance -> Finnhub -> FMP.

Every fetched record tracks `source`, `as_of`, `fetched_at`, and `fallback_chain`
for zero-black-box auditability.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from backend.config import Settings
from backend.models import (
    EarningsSurpriseItem,
    ForwardConsensusData,
    PeerSnapshot,
    SpotQuote,
    utc_now_iso,
)
from backend.proxy_env import apply_proxy_env, httpx_proxy_url

logger = logging.getLogger(__name__)

DEFAULT_PEERS_PATH = Path(__file__).resolve().parent.parent / "data" / "default_peers.json"
DEFAULT_RISK_FREE_RATE = 0.0425


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any) -> int | None:
    f = _safe_float(val)
    if f is None:
        return None
    return int(round(f))


def _first_not_none(*vals: Any) -> Any:
    for v in vals:
        if v is not None:
            return v
    return None


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _load_default_peers_catalog() -> dict[str, Any]:
    if not DEFAULT_PEERS_PATH.exists():
        return {"tickers": {}, "archetype_tags": {}}
    try:
        return json.loads(DEFAULT_PEERS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to load default_peers.json: %s", exc)
        return {"tickers": {}, "archetype_tags": {}}


class MarketDataClient:
    """Complementary waterfall market client: yfinance -> Finnhub -> FMP."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        apply_proxy_env()
        self._peers_catalog = _load_default_peers_catalog()
        self._peer_sem = asyncio.Semaphore(4)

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

    # ------------------------------------------------------------------
    # Synchronous yfinance helpers (invoked via asyncio.to_thread)
    # ------------------------------------------------------------------

    @staticmethod
    def _yf_fetch_info(ticker: str) -> dict[str, Any]:
        import yfinance as yf

        tk = yf.Ticker(ticker)
        info: dict[str, Any] = {}
        try:
            raw = tk.info
            if isinstance(raw, dict):
                info.update(raw)
        except Exception as exc:
            logger.debug("yfinance info failed for %s: %s", ticker, exc)

        if not info.get("currentPrice") and not info.get("regularMarketPrice"):
            try:
                hist = tk.history(period="5d")
                if hist is not None and not hist.empty:
                    lp = _safe_float(hist["Close"].iloc[-1])
                    if lp and lp > 0:
                        info["regularMarketPrice"] = lp
            except Exception:
                pass
        return info

    @staticmethod
    def _yf_fetch_10y_yield() -> float | None:
        import yfinance as yf

        try:
            tk = yf.Ticker("^TNX")
            hist = tk.history(period="5d")
            if hist is not None and not hist.empty:
                val = _safe_float(hist["Close"].iloc[-1])
                if val and 0.1 < val < 20.0:
                    return round(val / 100.0, 5)
        except Exception as exc:
            logger.debug("yfinance ^TNX fetch failed: %s", exc)
        return None

    # ------------------------------------------------------------------
    # Async Finnhub & FMP helpers
    # ------------------------------------------------------------------

    async def _finnhub_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        key = self.settings.finnhub_api_key
        if not key:
            return None
        query = dict(params or {})
        query["token"] = key
        try:
            client = self._get_client()
            r = await client.get(f"https://finnhub.io/api/v1{path}", params=query, timeout=12.0)
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            logger.debug("Finnhub %s failed: %s", path, exc)
        return None

    async def _fmp_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        key = self.settings.fmp_api_key
        if not key:
            return None
        query = dict(params or {})
        query["apikey"] = key
        base = "https://financialmodelingprep.com"
        try:
            client = self._get_client()
            r = await client.get(f"{base}{path}", params=query, timeout=12.0)
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            logger.debug("FMP %s failed: %s", path, exc)
        return None

    # ------------------------------------------------------------------
    # Public Waterfall Methods
    # ------------------------------------------------------------------

    async def fetch_spot_quote(self, ticker: str) -> SpotQuote:
        sym = ticker.strip().upper()
        chain: list[str] = []
        price: float | None = None
        prev_close: float | None = None
        change_pct: float | None = None
        market_cap: float | None = None
        currency = "USD"
        source = "missing"
        as_of = _today_utc()

        # 1. yfinance
        try:
            info = await asyncio.to_thread(self._yf_fetch_info, sym)
            p = _safe_float(info.get("currentPrice") or info.get("regularMarketPrice"))
            if p and p > 0:
                price = round(p, 4)
                prev_close = _safe_float(info.get("previousClose") or info.get("regularMarketPreviousClose"))
                if prev_close and prev_close > 0:
                    change_pct = round((price - prev_close) / prev_close * 100.0, 2)
                market_cap = _safe_float(info.get("marketCap"))
                currency = str(info.get("currency") or "USD").upper()
                source = "yfinance"
                chain.append("yfinance:ok")
            else:
                chain.append("yfinance:empty")
        except Exception as exc:
            chain.append(f"yfinance:err({type(exc).__name__})")

        # 2. Finnhub quote fallback
        if price is None and self.settings.finnhub_api_key:
            q = await self._finnhub_get("/quote", {"symbol": sym})
            if isinstance(q, dict) and _safe_float(q.get("c")) and float(q["c"]) > 0:
                price = round(float(q["c"]), 4)
                prev_close = _safe_float(q.get("pc"))
                change_pct = _safe_float(q.get("dp"))
                source = "Finnhub"
                chain.append("finnhub:ok")
            else:
                chain.append("finnhub:empty")

        # 3. FMP quote fallback
        if price is None and self.settings.fmp_api_key:
            q = await self._fmp_get("/stable/quote", {"symbol": sym})
            item = q[0] if isinstance(q, list) and q and isinstance(q[0], dict) else None
            if item and _safe_float(item.get("price")) and float(item["price"]) > 0:
                price = round(float(item["price"]), 4)
                prev_close = _safe_float(item.get("previousClose"))
                change_pct = _first_not_none(
                    _safe_float(item.get("changePercentage")),
                    _safe_float(item.get("changesPercentage")),
                )
                market_cap = _first_not_none(market_cap, _safe_float(item.get("marketCap")))
                source = "FMP"
                chain.append("fmp:ok")
            else:
                chain.append("fmp:empty")

        # 10Y Treasury yield (lightweight)
        rf = await asyncio.to_thread(self._yf_fetch_10y_yield)
        rf_source = "yfinance:^TNX" if rf is not None else "default_fallback"
        if rf is None:
            rf = DEFAULT_RISK_FREE_RATE

        return SpotQuote(
            ticker=sym,
            price=price,
            previous_close=prev_close,
            change_pct=change_pct,
            market_cap=market_cap,
            currency=currency,
            as_of=as_of,
            source=source,
            fallback_chain=chain,
            risk_free_rate_10y=rf,
            risk_free_source=rf_source,
            fetched_at=utc_now_iso(),
        )

    async def fetch_forward_consensus(self, ticker: str) -> ForwardConsensusData:
        sym = ticker.strip().upper()
        chain: list[str] = []
        sources_used: list[str] = []

        data: dict[str, Any] = {
            "ticker": sym,
            "as_of": _today_utc(),
            "fetched_at": utc_now_iso(),
        }

        # 1. yfinance primary
        try:
            info = await asyncio.to_thread(self._yf_fetch_info, sym)
            if info:
                data["forward_eps"] = _safe_float(info.get("forwardEps"))
                data["trailing_eps"] = _safe_float(info.get("trailingEps"))
                data["forward_pe"] = _safe_float(info.get("forwardPE"))
                data["trailing_pe"] = _safe_float(info.get("trailingPE"))
                data["peg_ratio"] = _safe_float(info.get("trailingPegRatio") or info.get("pegRatio"))
                data["ev_to_ebitda"] = _safe_float(info.get("enterpriseToEbitda"))
                data["ev_to_sales"] = _safe_float(info.get("enterpriseToRevenue"))
                data["price_to_book"] = _safe_float(info.get("priceToBook"))
                data["ebitda_ttm"] = _safe_float(info.get("ebitda"))
                fin_cur = info.get("financialCurrency") or info.get("currency")
                data["financial_currency"] = str(fin_cur).upper() if fin_cur else None
                rev_g = _safe_float(info.get("revenueGrowth"))
                earn_g = _safe_float(info.get("earningsGrowth"))
                data["revenue_growth_est_pct"] = round(rev_g * 100.0, 2) if rev_g is not None else None
                data["earnings_growth_est_pct"] = round(earn_g * 100.0, 2) if earn_g is not None else None
                data["target_low"] = _safe_float(info.get("targetLowPrice"))
                data["target_mean"] = _safe_float(info.get("targetMeanPrice"))
                data["target_median"] = _safe_float(info.get("targetMedianPrice"))
                data["target_high"] = _safe_float(info.get("targetHighPrice"))
                data["analyst_count"] = _safe_int(info.get("numberOfAnalystOpinions"))
                data["recommendation_key"] = info.get("recommendationKey")
                data["recommendation_mean"] = _safe_float(info.get("recommendationMean"))

                has_core = any(
                    data.get(k) is not None
                    for k in ("forward_pe", "forward_eps", "target_mean", "ev_to_ebitda")
                )
                if has_core:
                    sources_used.append("yfinance")
                    chain.append("yfinance:ok")
                else:
                    chain.append("yfinance:partial")
            else:
                chain.append("yfinance:empty")
        except Exception as exc:
            chain.append(f"yfinance:err({type(exc).__name__})")

        # 2. Finnhub complementary fill (price target / basic financials / recommendation)
        need_target = data.get("target_mean") is None or data.get("target_low") is None
        need_mult = data.get("forward_pe") is None or data.get("price_to_book") is None
        if self.settings.finnhub_api_key and (need_target or need_mult):
            fh_used = False
            if need_target:
                pt = await self._finnhub_get("/stock/price-target", {"symbol": sym})
                if isinstance(pt, dict) and _safe_float(pt.get("targetMean")) is not None:
                    data["target_low"] = _first_not_none(data.get("target_low"), _safe_float(pt.get("targetLow")))
                    data["target_mean"] = _first_not_none(data.get("target_mean"), _safe_float(pt.get("targetMean")))
                    data["target_median"] = _first_not_none(data.get("target_median"), _safe_float(pt.get("targetMedian")))
                    data["target_high"] = _first_not_none(data.get("target_high"), _safe_float(pt.get("targetHigh")))
                    if pt.get("lastUpdated"):
                        data["as_of"] = str(pt["lastUpdated"])[:10]
                    fh_used = True
            if need_mult:
                met = await self._finnhub_get("/stock/metric", {"symbol": sym, "metric": "all"})
                m = (met.get("metric") if isinstance(met, dict) else None) or {}
                if m:
                    data["trailing_pe"] = _first_not_none(data.get("trailing_pe"), _safe_float(m.get("peTTM")))
                    data["forward_pe"] = _first_not_none(data.get("forward_pe"), _safe_float(m.get("forwardPE")))
                    data["price_to_book"] = _first_not_none(
                        data.get("price_to_book"),
                        _safe_float(m.get("pbQuarterly")),
                        _safe_float(m.get("pbAnnual")),
                    )
                    data["ev_to_ebitda"] = _first_not_none(data.get("ev_to_ebitda"), _safe_float(m.get("evEbitdaTTM")))
                    data["ev_to_sales"] = _first_not_none(data.get("ev_to_sales"), _safe_float(m.get("evRevenueTTM")))
                    fh_used = True
            if fh_used:
                sources_used.append("Finnhub")
                chain.append("finnhub:ok")
            else:
                chain.append("finnhub:empty")

        # 3. FMP complementary fill (analyst estimates & price target consensus)
        still_missing = (
            data.get("target_mean") is None
            or data.get("forward_eps") is None
            or data.get("ev_to_ebitda") is None
        )
        if self.settings.fmp_api_key and still_missing:
            fmp_used = False
            if data.get("target_mean") is None:
                pt = await self._fmp_get("/stable/price-target-consensus", {"symbol": sym})
                item = pt[0] if isinstance(pt, list) and pt and isinstance(pt[0], dict) else (pt if isinstance(pt, dict) else None)
                if item and _first_not_none(_safe_float(item.get("targetConsensus")), _safe_float(item.get("targetMedian"))) is not None:
                    data["target_low"] = _first_not_none(data.get("target_low"), _safe_float(item.get("targetLow")))
                    data["target_mean"] = _first_not_none(data.get("target_mean"), _safe_float(item.get("targetConsensus")))
                    data["target_median"] = _first_not_none(data.get("target_median"), _safe_float(item.get("targetMedian")))
                    data["target_high"] = _first_not_none(data.get("target_high"), _safe_float(item.get("targetHigh")))
                    fmp_used = True
            if data.get("forward_eps") is None:
                est = await self._fmp_get("/stable/analyst-estimates", {"symbol": sym, "period": "annual", "limit": 2})
                if isinstance(est, list) and est and isinstance(est[0], dict):
                    eps_avg = _first_not_none(_safe_float(est[0].get("epsAvg")), _safe_float(est[0].get("estimatedEpsAvg")))
                    if eps_avg is not None:
                        data["forward_eps"] = eps_avg
                        data["eps_next_y"] = eps_avg
                        fmp_used = True
                    rev_avg = _first_not_none(_safe_float(est[0].get("revenueAvg")), _safe_float(est[0].get("estimatedRevenueAvg")))
                    if rev_avg is not None:
                        data["revenue_next_y"] = rev_avg
            if data.get("ev_to_ebitda") is None or data.get("price_to_book") is None:
                ratios = await self._fmp_get("/stable/ratios-ttm", {"symbol": sym})
                item = ratios[0] if isinstance(ratios, list) and ratios and isinstance(ratios[0], dict) else None
                if item:
                    data["trailing_pe"] = _first_not_none(data.get("trailing_pe"), _safe_float(item.get("priceToEarningsRatioTTM")))
                    data["price_to_book"] = _first_not_none(data.get("price_to_book"), _safe_float(item.get("priceToBookRatioTTM")))
                    data["ev_to_sales"] = _first_not_none(data.get("ev_to_sales"), _safe_float(item.get("enterpriseValueMultipleTTM")))
                    fmp_used = True
            if fmp_used:
                sources_used.append("FMP")
                chain.append("fmp:ok")
            else:
                chain.append("fmp:empty")

        data["source"] = " + ".join(sources_used) if sources_used else "missing"
        data["fallback_chain"] = chain
        return ForwardConsensusData(**data)

    async def fetch_peer_snapshot(self, peer_ticker: str) -> PeerSnapshot:
        """Fetch key valuation multiples for a single peer via yfinance -> Finnhub -> FMP."""
        sym = peer_ticker.strip().upper()
        async with self._peer_sem:
            chain: list[str] = []
            sources: list[str] = []
            snap: dict[str, Any] = {"ticker": sym, "as_of": _today_utc()}

            try:
                info = await asyncio.to_thread(self._yf_fetch_info, sym)
                if info:
                    snap["company_name"] = info.get("shortName") or info.get("longName")
                    snap["price"] = _safe_float(info.get("currentPrice") or info.get("regularMarketPrice"))
                    snap["market_cap"] = _safe_float(info.get("marketCap"))
                    snap["forward_pe"] = _safe_float(info.get("forwardPE"))
                    snap["trailing_pe"] = _safe_float(info.get("trailingPE"))
                    snap["ev_to_ebitda"] = _safe_float(info.get("enterpriseToEbitda"))
                    snap["ev_to_sales"] = _safe_float(info.get("enterpriseToRevenue"))
                    snap["price_to_book"] = _safe_float(info.get("priceToBook"))
                    om = _safe_float(info.get("operatingMargins"))
                    rg = _safe_float(info.get("revenueGrowth"))
                    roe = _safe_float(info.get("returnOnEquity"))
                    snap["operating_margin_pct"] = round(om * 100.0, 2) if om is not None else None
                    snap["revenue_growth_pct"] = round(rg * 100.0, 2) if rg is not None else None
                    snap["roic_or_roe_pct"] = round(roe * 100.0, 2) if roe is not None else None
                    if snap.get("price") or snap.get("forward_pe") or snap.get("ev_to_ebitda"):
                        sources.append("yfinance")
                        chain.append("yfinance:ok")
                    else:
                        chain.append("yfinance:partial")
                else:
                    chain.append("yfinance:empty")
            except Exception as exc:
                chain.append(f"yfinance:err({type(exc).__name__})")

            if self.settings.finnhub_api_key and (snap.get("forward_pe") is None and snap.get("ev_to_ebitda") is None):
                met = await self._finnhub_get("/stock/metric", {"symbol": sym, "metric": "all"})
                m = (met.get("metric") if isinstance(met, dict) else None) or {}
                if m:
                    snap["forward_pe"] = _first_not_none(snap.get("forward_pe"), _safe_float(m.get("forwardPE")))
                    snap["trailing_pe"] = _first_not_none(snap.get("trailing_pe"), _safe_float(m.get("peTTM")))
                    snap["ev_to_ebitda"] = _first_not_none(snap.get("ev_to_ebitda"), _safe_float(m.get("evEbitdaTTM")))
                    snap["ev_to_sales"] = _first_not_none(snap.get("ev_to_sales"), _safe_float(m.get("evRevenueTTM")))
                    snap["price_to_book"] = _first_not_none(
                        snap.get("price_to_book"),
                        _safe_float(m.get("pbQuarterly")),
                        _safe_float(m.get("pbAnnual")),
                    )
                    sources.append("Finnhub")
                    chain.append("finnhub:ok")
                else:
                    chain.append("finnhub:empty")

            snap["source"] = " + ".join(sources) if sources else "missing"
            snap["fallback_chain"] = chain
            return PeerSnapshot(**snap)

    async def discover_peers(self, ticker: str) -> tuple[list[str], str]:
        """Resolve 3-5 peers: preset catalog -> Finnhub peers -> FMP peers."""
        sym = ticker.strip().upper()
        presets = self._peers_catalog.get("tickers") or {}
        if sym in presets and isinstance(presets[sym], list) and presets[sym]:
            return [str(p).upper() for p in presets[sym] if str(p).upper() != sym][:6], "preset_catalog"

        # Finnhub dynamic peer discovery
        if self.settings.finnhub_api_key:
            raw = await self._finnhub_get("/stock/peers", {"symbol": sym})
            if isinstance(raw, list):
                cleaned = [
                    str(p).strip().upper()
                    for p in raw
                    if isinstance(p, str)
                    and p.strip().upper() != sym
                    and "." not in p
                    and len(p.strip()) <= 5
                ]
                if cleaned:
                    return cleaned[:5], "Finnhub:/stock/peers"

        # FMP dynamic peer discovery
        if self.settings.fmp_api_key:
            raw = await self._fmp_get("/stable/stock-peers", {"symbol": sym})
            if isinstance(raw, list) and raw:
                cleaned = [
                    str(item.get("symbol") or "").strip().upper()
                    for item in raw
                    if isinstance(item, dict) and item.get("symbol")
                ]
                cleaned = [p for p in cleaned if p != sym and "." not in p]
                if cleaned:
                    return cleaned[:5], "FMP:/stable/stock-peers"

        return [], "none_found"

    def get_archetype_tags(self, ticker: str) -> list[str]:
        sym = ticker.strip().upper()
        tags_map = self._peers_catalog.get("archetype_tags") or {}
        raw = tags_map.get(sym)
        return [str(t) for t in raw] if isinstance(raw, list) else []

    @staticmethod
    def _yf_fetch_earnings_dates(ticker: str) -> list[dict[str, Any]]:
        import yfinance as yf

        rows: list[dict[str, Any]] = []
        try:
            ed = yf.Ticker(ticker).earnings_dates
            if ed is None or len(ed) == 0:
                return rows
            done = ed[ed["Reported EPS"].notna()]
            for dt_idx, rec in done.head(6).iterrows():
                rep = _safe_float(rec.get("Reported EPS"))
                est = _safe_float(rec.get("EPS Estimate"))
                surp = _safe_float(rec.get("Surprise(%)"))
                rows.append(
                    {
                        "report_date": str(dt_idx.date()) if hasattr(dt_idx, "date") else str(dt_idx)[:10],
                        "eps_actual": rep,
                        "eps_estimate": est,
                        "eps_surprise_pct": round(surp, 2) if surp is not None else None,
                    }
                )
        except Exception as exc:
            logger.debug("yfinance earnings_dates failed for %s: %s", ticker, exc)
        return rows

    async def fetch_earnings_surprises(self, ticker: str, limit: int = 6) -> list[EarningsSurpriseItem]:
        """Fetch recent reported quarterly EPS + Revenue actual vs consensus: FMP -> Finnhub -> yfinance.

        FMP `/stable/earnings` is preferred when configured because it provides BOTH EPS and
        Revenue actual/estimate in one call (Finnhub `/stock/earnings` only provides EPS).
        """
        sym = ticker.strip().upper()

        # 1. FMP /stable/earnings (both EPS & Revenue actual/estimate; FMP free tier caps limit <= 5)
        if self.settings.fmp_api_key:
            fmp_limit = min(max(limit, 1), 5)
            raw = await self._fmp_get("/stable/earnings", {"symbol": sym, "limit": fmp_limit})
            if isinstance(raw, list) and raw:
                out: list[EarningsSurpriseItem] = []
                for it in raw:
                    if not isinstance(it, dict):
                        continue
                    act = _safe_float(it.get("epsActual"))
                    est = _safe_float(it.get("epsEstimated"))
                    r_act = _safe_float(it.get("revenueActual"))
                    r_est = _safe_float(it.get("revenueEstimated"))
                    # Only include already-reported quarters in Beat/Miss scorecard
                    if act is None and r_act is None:
                        continue
                    surp = (
                        round((act - est) / abs(est) * 100.0, 2)
                        if (act is not None and est is not None and abs(est) > 1e-6)
                        else None
                    )
                    r_surp = (
                        round((r_act - r_est) / abs(r_est) * 100.0, 2)
                        if (r_act is not None and r_est is not None and abs(r_est) > 1e-6)
                        else None
                    )
                    out.append(
                        EarningsSurpriseItem(
                            report_date=str(it.get("date") or "")[:10] or None,
                            eps_actual=act,
                            eps_estimate=est,
                            eps_surprise_pct=surp,
                            revenue_actual=r_act,
                            revenue_estimate=r_est,
                            revenue_surprise_pct=r_surp,
                            source="FMP:/stable/earnings",
                        )
                    )
                    if len(out) >= limit:
                        break
                if out:
                    return out

        # 2. Finnhub /stock/earnings fallback (EPS only)
        if self.settings.finnhub_api_key:
            raw = await self._finnhub_get("/stock/earnings", {"symbol": sym, "limit": limit})
            if isinstance(raw, list) and raw:
                out = []
                for it in raw[:limit]:
                    if not isinstance(it, dict):
                        continue
                    out.append(
                        EarningsSurpriseItem(
                            period=str(it.get("period") or "")[:10] or None,
                            report_date=str(it.get("period") or "")[:10] or None,
                            eps_actual=_safe_float(it.get("actual")),
                            eps_estimate=_safe_float(it.get("estimate")),
                            eps_surprise_pct=_safe_float(it.get("surprisePercent")),
                            source="Finnhub:/stock/earnings",
                        )
                    )
                if out:
                    return out

        # 3. yfinance earnings_dates fallback (EPS only)
        yf_rows = await asyncio.to_thread(self._yf_fetch_earnings_dates, sym)
        if yf_rows:
            return [
                EarningsSurpriseItem(
                    report_date=r.get("report_date"),
                    eps_actual=r.get("eps_actual"),
                    eps_estimate=r.get("eps_estimate"),
                    eps_surprise_pct=r.get("eps_surprise_pct"),
                    source="yfinance:earnings_dates",
                )
                for r in yf_rows[:limit]
            ]

        return []
