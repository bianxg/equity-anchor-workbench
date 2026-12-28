"""Earnings Post-Release Comparison Card Service.

Combines:
1. Official SEC 8-K (Item 2.02 Ex.99.1) / 6-K press release text & heuristic highlights
2. Multi-source EPS/Revenue Actual vs Consensus Beat/Miss
3. Cached SEC XBRL historical quarters + Previous Earnings Card baseline
4. Anti-hallucination Prompt builder (manual copy-paste mode)
5. Optional one-click local OpenAI-compatible LLM generation (`OPENAI_API_KEY`)
6. Tolerant JSON/Markdown parser & SQLite persistence
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from typing import Any

import httpx

from backend.clients.apify_client import ApifyActorClient, ApifyClientError
from backend.clients.edgar_press_client import EdgarPressClient
from backend.clients.market_client import MarketDataClient
from backend.config import Settings
from backend.models import (
    EarningsCardPayload,
    EarningsCardRecord,
    EarningsCardSaveRequest,
    EarningsDraftRecord,
    EarningsPromptRequest,
    EarningsSurpriseItem,
    EarningsTranscriptQuarterSummary,
    EarningsTranscriptResponse,
    utc_now_iso,
)
from backend.proxy_env import httpx_proxy_url
from backend.services.financials_service import build_financials_series
from backend.storage.db import WorkbenchDB

logger = logging.getLogger(__name__)

JSON_SCHEMA_TEMPLATE = """```json
{
  "fiscal_quarter": "如 Q4 FY2026",
  "period_end": "YYYY-MM-DD",
  "report_date": "YYYY-MM-DD",
  "overall_verdict": "beat_and_raise | beat_and_maintain | mixed | miss_or_cut",
  "one_line_takeaway": "一句话核心结论（不超过60字）",
  "kpi_scorecard": [
    {
      "metric": "总营收 / Non-GAAP EPS / 毛利率 / 核心分部",
      "actual": "精确实际值",
      "consensus": "一致预期值（无则写 N/A）",
      "yoy": "同比增速（如 +18.2%）",
      "beat_miss": "beat | meet | miss | na",
      "note": "简短说明口径"
    }
  ],
  "guidance_delta": {
    "next_quarter_rev": "下季营收指引及与预期/上季对比",
    "next_quarter_margin": "下季毛利率/利润率指引变化",
    "full_year_change": "raised | maintained | lowered | none",
    "summary": "指引变化核心解读"
  },
  "management_quotes": [
    {
      "topic": "利润率 | 资本开支 | 需求 | 竞争",
      "speaker": "CEO / CFO 姓名或职务",
      "quote_en": "必须摘自下方提供的新闻稿或逐字稿原话，未出现禁止编造",
      "summary_zh": "中文要点提炼"
    }
  ],
  "vs_prev_quarter": {
    "incremental_improvements": ["相较上一季度的增量改善点1", "增量改善点2"],
    "regressions_or_risks": ["相较上一季度的退步或新风险1", "退步或新风险2"],
    "tone_shift": "更乐观 | 中性 | 转谨慎"
  }
}
```"""

JSON_SCHEMA_TEMPLATE_EN = """```json
{
  "fiscal_quarter": "e.g. Q4 FY2026",
  "period_end": "YYYY-MM-DD",
  "report_date": "YYYY-MM-DD",
  "overall_verdict": "beat_and_raise | beat_and_maintain | mixed | miss_or_cut",
  "one_line_takeaway": "Concise one-sentence verdict (<= 25 words)",
  "kpi_scorecard": [
    {
      "metric": "Total Revenue / Non-GAAP EPS / Gross Margin / Core Segment",
      "actual": "Exact reported figure",
      "consensus": "Consensus estimate (or N/A if missing)",
      "yoy": "YoY growth (e.g. +18.2%)",
      "beat_miss": "beat | meet | miss | na",
      "note": "Brief basis note"
    }
  ],
  "guidance_delta": {
    "next_quarter_rev": "Next-quarter revenue guide vs consensus/prior",
    "next_quarter_margin": "Next-quarter gross/operating margin guide delta",
    "full_year_change": "raised | maintained | lowered | none",
    "summary": "Core guidance delta takeaway"
  },
  "management_quotes": [
    {
      "topic": "Margins | CapEx | Demand | Competition",
      "speaker": "CEO / CFO name or title",
      "quote_en": "Verbatim quote from the press release or transcript below; never fabricate",
      "summary_zh": "Concise key takeaway"
    }
  ],
  "vs_prev_quarter": {
    "incremental_improvements": ["Incremental improvement vs prior quarter 1", "Improvement 2"],
    "regressions_or_risks": ["Regression or new risk vs prior quarter 1", "Risk 2"],
    "tone_shift": "More optimistic | Neutral | More cautious"
  }
}
```"""


def extract_json_payload(raw_text: str) -> tuple[EarningsCardPayload | None, str | None]:
    """Extract and validate EarningsCardPayload from fenced JSON or raw JSON text."""
    text = (raw_text or "").strip()
    if not text:
        return None, "empty"

    candidates: list[str] = []
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S | re.I):
        candidates.append(m.group(1))
    # Also try outermost {...} block if no fenced JSON matched
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(text[first_brace : last_brace + 1])

    last_err: str | None = None
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return EarningsCardPayload(**obj), None
        except Exception as exc:
            last_err = str(exc)
            continue
    return None, last_err or "no_json_found"


class EarningsCardService:
    """Service managing official earnings drafts, anti-hallucination prompts, LLM generation, and cards."""

    def __init__(
        self,
        settings: Settings,
        db: WorkbenchDB,
        edgar_press: EdgarPressClient,
        market_client: MarketDataClient,
        *,
        apify_client: ApifyActorClient | None = None,
        llm_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.edgar_press = edgar_press
        self.market = market_client
        self.apify = apify_client
        self._llm_transport = llm_transport

    def llm_configured(self) -> bool:
        return bool(self.settings.openai_api_key and self.settings.openai_api_key.strip())

    def _known_cik(self, ticker: str) -> str | None:
        for kind in ("valuation", "forensic"):
            c = self.db.get_latest_actor_cache(ticker, kind)
            if c and c.get("cik"):
                return str(c["cik"])
        return None

    async def get_or_fetch_draft(
        self,
        ticker: str,
        *,
        force: bool = False,
        cached_only: bool = False,
    ) -> EarningsDraftRecord:
        sym = ticker.strip().upper()
        cached = self.db.get_latest_earnings_draft(sym)
        if cached and not force:
            surprises = [EarningsSurpriseItem(**s) for s in (cached.get("surprises") or []) if isinstance(s, dict)]
            return EarningsDraftRecord(
                ticker=sym,
                accession=cached["accession"],
                filing_date=cached["filing_date"],
                form=cached["form"],
                period_end=cached.get("period_end"),
                fiscal_label=cached.get("fiscal_label"),
                release_url=cached.get("release_url"),
                press_text=cached["press_text"],
                press_char_count=len(cached["press_text"] or ""),
                extracted=cached.get("extracted") or {},
                surprises=surprises,
                fetched_at=cached["fetched_at"],
                source="SEC EDGAR 8-K/6-K (cached)",
            )
        if cached_only:
            return EarningsDraftRecord(
                ticker=sym,
                source="not_cached",
            )

        warnings: list[str] = []
        known_cik = self._known_cik(sym)
        press = await self.edgar_press.fetch_latest_earnings_release(sym, known_cik=known_cik)
        surprises = await self.market.fetch_earnings_surprises(sym, limit=6)

        if press:
            fetched_at = self.db.upsert_earnings_draft(
                sym,
                accession=press["accession"],
                filing_date=press["filing_date"],
                form=press["form"],
                period_end=press.get("period_end"),
                fiscal_label=None,
                release_url=press.get("release_url"),
                press_text=press["press_text"],
                extracted=press.get("extracted") or {},
                surprises=[s.model_dump() for s in surprises],
            )
            return EarningsDraftRecord(
                ticker=sym,
                accession=press["accession"],
                filing_date=press["filing_date"],
                form=press["form"],
                period_end=press.get("period_end"),
                release_url=press.get("release_url"),
                press_text=press["press_text"],
                press_char_count=len(press["press_text"]),
                extracted=press.get("extracted") or {},
                surprises=surprises,
                fetched_at=fetched_at,
                source=f"SEC EDGAR {press['form']} (live)",
                warnings=warnings,
            )

        warnings.append(
            "未自动找到近期 SEC 8-K (Item 2.02) 或 6-K 财报新闻稿附件（可能是非美股或仅发布纯 PDF/外链），可直接将新闻稿或电话会文本粘贴至下方输入框。"
        )
        fetched_at = utc_now_iso()
        if surprises:
            # Cache surprises so repeated draft views don't re-burn FMP/Finnhub quota
            fetched_at = self.db.upsert_earnings_draft(
                sym,
                accession="surprises_only",
                filing_date=surprises[0].report_date or fetched_at[:10],
                form="SURPRISE",
                period_end=surprises[0].period or surprises[0].report_date,
                fiscal_label=None,
                release_url=None,
                press_text="",
                extracted={},
                surprises=[s.model_dump() for s in surprises],
            )
        return EarningsDraftRecord(
            ticker=sym,
            accession="surprises_only" if surprises else "",
            form="SURPRISE" if surprises else "",
            surprises=surprises,
            fetched_at=fetched_at,
            source="Surprises only (no 8-K HTML)",
            warnings=warnings,
        )

    @staticmethod
    def _parse_iso_date(val: str | None) -> dt.date | None:
        if not val or len(val) < 10:
            return None
        try:
            return dt.date.fromisoformat(val[:10])
        except ValueError:
            return None

    @staticmethod
    def _quarter_key_for_item(item: dict[str, Any], idx: int = 0) -> str:
        fq = str(item.get("fiscal_quarter") or "").strip()
        if fq:
            return fq
        pe = str(item.get("period_end") or "").strip()
        if pe:
            return pe
        cd = str(item.get("call_date") or "").strip()
        if cd:
            return cd
        return f"Q-{idx + 1}"

    @staticmethod
    def _extract_cached_items(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, dict):
            if isinstance(payload.get("items"), list):
                return [it for it in payload["items"] if isinstance(it, dict)]
            return [payload]
        if isinstance(payload, list):
            return [it for it in payload if isinstance(it, dict)]
        return []

    def _find_cached_transcript_item(self, ticker: str, target_quarter: str | None) -> dict[str, Any] | None:
        if not target_quarter:
            return None
        cached = self.db.get_latest_actor_cache(ticker, "transcript")
        if not cached:
            return None
        tq = target_quarter.strip().lower()
        for idx, it in enumerate(self._extract_cached_items(cached.get("payload"))):
            key = self._quarter_key_for_item(it, idx).strip().lower()
            fq = str(it.get("fiscal_quarter") or "").strip().lower()
            if tq in (key, fq):
                return it
        return None

    def _build_transcript_response(
        self,
        ticker: str,
        items: list[dict[str, Any]],
        *,
        quarter_key: str | None,
        mode: str,
        output_mode: str,
        cache_hit: bool,
        fetched_at: str,
        actor_run_id: str | None,
        lang: str = "zh",
    ) -> EarningsTranscriptResponse:
        en = lang == "en"
        sym = ticker.strip().upper()
        if not items:
            return EarningsTranscriptResponse(
                ticker=sym,
                status="not_found",
                coverage_level="not_found",
                mode="full" if mode == "full" else "slices",
                output_mode=output_mode,
                cache_hit=cache_hit,
                fetched_at=fetched_at,
                actor_run_id=actor_run_id,
            )

        selected_idx = 0
        if quarter_key:
            qk_norm = quarter_key.strip().lower()
            for idx, cand in enumerate(items):
                if self._quarter_key_for_item(cand, idx).strip().lower() == qk_norm:
                    selected_idx = idx
                    break

        item = items[selected_idx]
        selected_key = self._quarter_key_for_item(item, selected_idx)
        is_latest = selected_idx == 0

        quarters_available = [
            EarningsTranscriptQuarterSummary(
                quarter_key=self._quarter_key_for_item(it, idx),
                fiscal_quarter=str(it.get("fiscal_quarter") or self._quarter_key_for_item(it, idx)),
                period_end=it.get("period_end"),
                call_date=it.get("call_date"),
                filing_date=it.get("filing_date"),
                coverage_level=str(it.get("coverage_level") or "not_found"),
                primary_source=it.get("primary_source"),
                word_count=int(it.get("word_count") or 0),
                qa_exchange_count=int(it.get("qa_exchange_count") or 0),
                llm_pack_tokens=int(it.get("llm_pack_tokens") or 0),
                is_latest=(idx == 0),
            )
            for idx, it in enumerate(items)
        ]

        llm_pack = str(item.get("llm_context_pack") or "").strip()
        full_text_raw = item.get("full_text")
        full_text = str(full_text_raw).strip() if isinstance(full_text_raw, str) and full_text_raw.strip() else None

        if mode == "full":
            paste_text = full_text or llm_pack
        else:
            paste_text = llm_pack or full_text or ""

        coverage = str(item.get("coverage_level") or "not_found")
        status = str(item.get("status") or "ok")
        warnings: list[str] = []

        if coverage == "press_release_only":
            warnings.append(
                "No public earnings call transcript was found; fell back to official SEC 8-K/6-K press release slices."
                if en
                else "未检索到公开电话会逐字稿，已自动回退为官方 SEC 8-K/6-K 新闻稿切片；如需完整管理层问答仍可手工粘贴。"
            )
        elif coverage in ("not_found", "error") or not paste_text:
            reason = str(item.get("status_reason") or "").strip()
            warnings.append(
                f"Actor returned no usable transcript text ({coverage}{': ' + reason if reason else ''}); please paste transcript manually."
                if en
                else f"Actor 未提取到可用电话会文本（{coverage}{('：' + reason) if reason else ''}），请直接手工粘贴电话会原文。"
            )

        # Only run stale-quarter date mismatch check when viewing the latest quarter
        call_date = str(item.get("call_date") or "") or None
        if is_latest:
            cached_draft = self.db.get_latest_earnings_draft(sym)
            draft_date = str((cached_draft or {}).get("filing_date") or "") or None
            if call_date and draft_date:
                c_dt = self._parse_iso_date(call_date)
                d_dt = self._parse_iso_date(draft_date)
                if c_dt and d_dt and abs((d_dt - c_dt).days) > 35:
                    warnings.append(
                        f"Date mismatch warning: transcript call date ({call_date}) differs from cached SEC {cached_draft.get('form', '8-K')} filing date ({draft_date}) by {abs((d_dt - c_dt).days)} days—verify whether the latest quarter's call has been published yet."
                        if en
                        else f"季度日期偏差提醒：电话会日期（{call_date}）与已缓存的 SEC {cached_draft.get('form', '8-K')} 披露日（{draft_date}）相差 {abs((d_dt - c_dt).days)} 天，请确认本季最新电话会是否已上线，避免混用上季纪要。"
                    )

        if mode == "full" and not full_text and llm_pack:
            warnings.append(
                "Full transcript text was empty for this record; filled with the structured AI research slices instead."
                if en
                else "该记录未包含完整逐字稿，已自动填入结构化 AI 精选切片。"
            )

        return EarningsTranscriptResponse(
            ticker=sym,
            selected_quarter_key=selected_key,
            is_latest_quarter=is_latest,
            quarters_available=quarters_available,
            fiscal_quarter=item.get("fiscal_quarter"),
            period_end=item.get("period_end"),
            call_date=call_date,
            filing_date=item.get("filing_date"),
            status=status,
            coverage_level=coverage,
            primary_source=item.get("primary_source"),
            sources_tried=[str(s) for s in (item.get("sources_tried") or [])],
            transcript_url=item.get("transcript_url") or item.get("sec_filing_url"),
            word_count=int(item.get("word_count") or 0),
            qa_exchange_count=int(item.get("qa_exchange_count") or 0),
            topic_slice_count=int(item.get("topic_slice_count") or 0),
            llm_pack_tokens=int(item.get("llm_pack_tokens") or 0),
            sec_aligned=bool(item.get("sec_aligned")),
            qoq_tone_verdict=item.get("qoq_tone_verdict"),
            mode="full" if mode == "full" else "slices",
            output_mode=output_mode,
            paste_text=paste_text,
            llm_context_pack=llm_pack,
            full_text=full_text,
            cache_hit=cache_hit,
            fetched_at=fetched_at,
            actor_run_id=actor_run_id,
            warnings=warnings,
        )

    async def get_or_fetch_transcript(
        self,
        ticker: str,
        *,
        mode: str = "slices",
        force: bool = False,
        cached_only: bool = False,
        quarters: int = 2,
        max_tokens: int = 5000,
        quarter_key: str | None = None,
        lang: str = "zh",
    ) -> EarningsTranscriptResponse:
        """Fetch or load cached earnings call transcript slices/full text via Apify Actor."""
        en = lang == "en"
        sym = ticker.strip().upper()
        norm_mode = "full" if mode == "full" else "slices"
        output_mode = "full_and_slices" if norm_mode == "full" else "slices_only"
        params_hash = f"{norm_mode}_q{quarters}_t{max_tokens}"

        cached = self.db.get_actor_cache(sym, "transcript", params_hash)
        if cached_only and not cached:
            # Fallback to any most-recent cached transcript mode for seamless UI auto-fill on ticker switch
            cached = self.db.get_latest_actor_cache(sym, "transcript")
            if cached:
                ph = str(cached.get("params_hash") or "")
                norm_mode = "full" if ph.startswith("full_") else "slices"
                output_mode = "full_and_slices" if norm_mode == "full" else "slices_only"

        if cached and (cached_only or (not force and cached.get("is_fresh"))):
            items = self._extract_cached_items(cached["payload"])
            return self._build_transcript_response(
                sym,
                items,
                quarter_key=quarter_key,
                mode=norm_mode,
                output_mode=output_mode,
                cache_hit=True,
                fetched_at=cached["fetched_at"],
                actor_run_id=cached.get("apify_run_id"),
                lang=lang,
            )

        if cached_only:
            return EarningsTranscriptResponse(
                ticker=sym,
                status="not_cached",
                coverage_level="not_found",
                mode=norm_mode,
                output_mode=output_mode,
            )

        if self.apify is None:
            raise ApifyClientError(
                "Apify client is not initialized for transcript extraction."
                if en
                else "未初始化 Apify 客户端，无法调用电话会原文 Actor。"
            )

        items, run_meta = await self.apify.run_earnings_transcripts(
            sym,
            quarters=quarters,
            output_mode=output_mode,
            max_tokens=max_tokens,
        )
        primary = items[0] if items else {}
        coverage = str(primary.get("coverage_level") or "not_found")
        ttl_days = (
            self.settings.l1_cache_ttl_days
            if coverage in ("full_transcript", "prepared_remarks_only")
            else 1
        )
        fetched_at, _ = self.db.set_actor_cache(
            sym,
            "transcript",
            {"items": items},
            params_hash=params_hash,
            ttl_days=ttl_days,
            latest_filing_date=primary.get("call_date") or primary.get("filing_date"),
            cik=primary.get("cik"),
            apify_run_id=run_meta.get("run_id"),
        )
        self.db.record_audit_run(
            sym,
            "fetch_earnings_transcript",
            cache_layer="L1_TRANSCRIPT",
            cache_hit=False,
            duration_ms=int(run_meta.get("duration_ms") or 0),
            status="ok" if coverage != "error" else "error",
            detail={
                "actor_id": run_meta.get("actor_id"),
                "run_id": run_meta.get("run_id"),
                "mode": norm_mode,
                "output_mode": output_mode,
                "quarters_returned": len(items),
                "fiscal_quarter": primary.get("fiscal_quarter"),
                "coverage_level": coverage,
                "primary_source": primary.get("primary_source"),
                "word_count": primary.get("word_count"),
                "llm_pack_tokens": primary.get("llm_pack_tokens"),
            },
        )
        return self._build_transcript_response(
            sym,
            items,
            quarter_key=quarter_key,
            mode=norm_mode,
            output_mode=output_mode,
            cache_hit=False,
            fetched_at=fetched_at,
            actor_run_id=run_meta.get("run_id"),
            lang=lang,
        )

    async def build_earnings_prompt(
        self,
        ticker: str,
        req: EarningsPromptRequest,
        *,
        lang: str = "zh",
    ) -> dict[str, Any]:
        en = lang == "en"
        sym = ticker.strip().upper()
        draft = await self.get_or_fetch_draft(sym, force=req.force_refresh_draft)

        # Pull latest cached XBRL financials from Phase 1 regardless of valuation params_hash
        val_c = self.db.get_latest_actor_cache(sym, "valuation")
        for_c = self.db.get_latest_actor_cache(sym, "forensic")
        fin = build_financials_series(
            val_c["payload"] if val_c else None,
            for_c["payload"] if for_c else None,
        )

        # Pull previous saved earnings card as baseline for incremental comparison.
        # In historical backfill mode, only pick a card strictly older than the target quarter.
        all_cards = self.db.list_earnings_cards(sym, limit=12)
        prev_card = None
        if req.is_historical_quarter:
            target_dt = self._parse_iso_date(req.target_period_end or req.target_call_date)
            target_fq_norm = (req.target_quarter or "").strip().lower()
            for cand in all_cards:
                if target_fq_norm and cand.fiscal_quarter.strip().lower() == target_fq_norm:
                    continue
                cand_dt = self._parse_iso_date(cand.period_end or cand.report_date)
                if target_dt and cand_dt and cand_dt < target_dt:
                    prev_card = cand
                    break
        elif all_cards:
            prev_card = all_cards[0]

        target_banner_en = (
            f"\n> **TARGET QUARTER (Historical Backfill Mode):** Generate the card strictly for **{req.target_quarter}** "
            f"(period end: {req.target_period_end or 'see below'}, call date: {req.target_call_date or 'see below'}). "
            f"Do NOT mix in figures or guidance from newer quarters.\n"
            if req.is_historical_quarter and req.target_quarter
            else ""
        )
        target_banner_zh = (
            f"\n> **本次目标季度（历史季度补录模式）：**请严格围绕 **{req.target_quarter}**"
            f"（期末：{req.target_period_end or '见下文'}，电话会：{req.target_call_date or '见下文'}）生成对比卡片，"
            f"**禁止混入更新季度的业绩或指引数字**。\n"
            if req.is_historical_quarter and req.target_quarter
            else ""
        )

        if en:
            sections: list[str] = [
                f"# {sym} — Post-Earnings Comparison Card Generation (Strict Anti-Hallucination)",
                target_banner_en,
                "You are a buy-side fundamental equity analyst. Using strictly the **verified official filings and texts below**, generate one structured post-earnings comparison card.",
                "",
                "**Strict Anti-Hallucination Rules:**",
                "1. Every number must come directly from the SEC 8-K/6-K press release, SEC XBRL quarterly table, actual-vs-consensus table, or user-pasted transcript below. Never invent or modify figures.",
                "2. Every `quote_en` in `management_quotes` must be copied verbatim from the provided texts; if a topic is absent, state that it was not mentioned.",
                "3. Focus on: **core KPI beats/misses, guidance deltas, verbatim management commentary on margins/CapEx/demand, and incremental improvements or regressions vs. the prior quarter**.",
                "4. **Output a valid fenced ` ```json ... ``` ` block matching this schema** (optional brief note after the block):",
                "",
                JSON_SCHEMA_TEMPLATE_EN,
                "",
                "---",
            ]
        else:
            sections = [
                f"# {sym} — 财报后精确对比卡片生成任务（严格防幻觉）",
                target_banner_zh,
                "你是一位买方基本面研究分析师。请严格基于下方提供的**精确官方财报数据与原文**，输出一张标准化的财报后对比卡片。",
                "",
                "**严格防幻觉规则：**",
                "1. 所有数字必须直接来自下方的 SEC 8-K 新闻稿、SEC XBRL 历季明细、实际 vs 一致预期表或用户提供的电话会逐字稿；禁止凭记忆编造或自行篡改数字。",
                "2. `management_quotes` 中的 `quote_en` 必须是一字不差摘自下方提供的原文；若原文中未提及某主题，请注明缺失而不得杜撰原话。",
                "3. 请重点提炼：**核心 KPI 是否 Beat、指引变化、管理层对利润率/资本开支/需求的原话摘录、与上季度相比的增量变化与退步**。",
                "4. **必须按下方 JSON Schema 输出一个合法的 ` ```json ... ``` ` 代码块**（可在代码块后附简短补充说明）：",
                "",
                JSON_SCHEMA_TEMPLATE,
                "",
                "---",
            ]

        # 1. Surprises table
        if draft.surprises:
            if en:
                sections.extend(
                    [
                        "## 1. Actual vs Wall Street Consensus (Beat / Miss)",
                        "| Period / Date | EPS Actual | EPS Est | EPS Surprise | Rev Actual | Rev Est | Rev Surprise | Source |",
                        "|---|---:|---:|---:|---:|---:|---:|---|",
                    ]
                )
            else:
                sections.extend(
                    [
                        "## 一、实际 vs 华尔街一致预期（Beat / Miss）",
                        "| 报告期/日期 | EPS 实际 | EPS 预期 | EPS Surprise | 营收实际 | 营收预期 | 营收 Surprise | 来源 |",
                        "|---|---:|---:|---:|---:|---:|---:|---|",
                    ]
                )
            for s in draft.surprises[:4]:
                eps_a = f"${s.eps_actual:.2f}" if s.eps_actual is not None else "N/A"
                eps_e = f"${s.eps_estimate:.2f}" if s.eps_estimate is not None else "N/A"
                eps_sp = f"{s.eps_surprise_pct:+.1f}%" if s.eps_surprise_pct is not None else "N/A"
                rev_a = f"${s.revenue_actual / 1e6:,.1f}M" if s.revenue_actual is not None else "N/A"
                rev_e = f"${s.revenue_estimate / 1e6:,.1f}M" if s.revenue_estimate is not None else "N/A"
                rev_sp = f"{s.revenue_surprise_pct:+.1f}%" if s.revenue_surprise_pct is not None else "N/A"
                sections.append(
                    f"| {s.report_date or s.period or 'N/A'} | {eps_a} | {eps_e} | {eps_sp} | {rev_a} | {rev_e} | {rev_sp} | {s.source} |"
                )
            sections.append("")

        # 2. Recent SEC XBRL quarters
        if fin.quarterly:
            if en:
                sections.extend(
                    [
                        f"## 2. Last 4 Quarters SEC XBRL Baseline (Currency: {fin.currency})",
                        "| Quarter | Period End | Rev($M) | YoY | Gross Mgn | Op Mgn | Net Inc($M) | FCF($M) | CapEx($M) |",
                        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
                    ]
                )
            else:
                sections.extend(
                    [
                        f"## 二、近 4 季 SEC XBRL 精确财务基线（币种: {fin.currency}）",
                        "| 季度 | 期末日 | 营收($M) | YoY | 毛利率 | 营业利润率 | 净利润($M) | FCF($M) | CapEx($M) |",
                        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
                    ]
                )
            for r in fin.quarterly[:4]:
                rev = f"{r.revenue / 1e6:,.1f}" if r.revenue is not None else "N/A"
                yoy = f"{r.revenue_yoy_pct:+.1f}%" if r.revenue_yoy_pct is not None else "N/A"
                gm = f"{r.gross_margin_pct:.1f}%" if r.gross_margin_pct is not None else "N/A"
                om = f"{r.operating_margin_pct:.1f}%" if r.operating_margin_pct is not None else "N/A"
                ni = f"{r.net_income / 1e6:,.1f}" if r.net_income is not None else "N/A"
                fcf = f"{r.fcf / 1e6:,.1f}" if r.fcf is not None else "N/A"
                capex = f"{abs(r.capex) / 1e6:,.1f}" if r.capex is not None else "N/A"
                sections.append(f"| {r.fiscal_label} | {r.period_end} | {rev} | {yoy} | {gm} | {om} | {ni} | {fcf} | {capex} |")
            sections.append("")

        # 3. Previous quarter earnings card baseline
        if prev_card:
            sections.append(
                f"## 3. Prior Quarter Archived Card Baseline ({prev_card.fiscal_quarter} · {prev_card.report_date or prev_card.period_end or ''})"
                if en
                else f"## 三、上一季已存档财报对比基线（{prev_card.fiscal_quarter} · {prev_card.report_date or prev_card.period_end or ''}）"
            )
            if prev_card.card:
                sections.append(
                    f"- {'Prior verdict' if en else '上季定性'}: `{prev_card.card.overall_verdict}` — {prev_card.card.one_line_takeaway}"
                )
                sections.append(
                    f"- {'Prior guidance' if en else '上季指引'}: {prev_card.card.guidance_delta.summary} ({prev_card.card.guidance_delta.next_quarter_rev})"
                )
                if prev_card.card.vs_prev_quarter.regressions_or_risks:
                    sections.append(
                        f"- {'Prior open risks' if en else '上季遗留风险'}: {'; '.join(prev_card.card.vs_prev_quarter.regressions_or_risks)}"
                    )
            else:
                sections.append(prev_card.raw_markdown[:1500])
            sections.append("")

        # 4. Official SEC 8-K / 6-K Press Release Text
        # In historical backfill mode, do NOT inject the latest quarter's 8-K press release;
        # use the historical quarter's own `sec_press_summary` from the cached Actor payload if available.
        if req.is_historical_quarter:
            hist_item = self._find_cached_transcript_item(sym, req.target_quarter)
            sec_sum = (hist_item or {}).get("sec_press_summary") if isinstance(hist_item, dict) else None
            if isinstance(sec_sum, dict) and sec_sum:
                rev_txt = f"${sec_sum['revenue_m']:,.1f}M" if sec_sum.get("revenue_m") is not None else "N/A"
                eps_txt = f"${sec_sum['eps_diluted']:.2f}" if sec_sum.get("eps_diluted") is not None else "N/A"
                gm_txt = f"{sec_sum['gross_margin_pct']:.1f}%" if sec_sum.get("gross_margin_pct") is not None else "N/A"
                sections.extend(
                    [
                        (
                            f"## 4. Historical Quarter Official SEC Summary ({req.target_quarter} · SEC {sec_sum.get('form', '8-K')} · Filed {sec_sum.get('filing_date', 'N/A')} · {sec_sum.get('release_url', '')})"
                            if en
                            else f"## 四、该历史季度官方 SEC 新闻稿摘要（{req.target_quarter} · SEC {sec_sum.get('form', '8-K')} · 披露日 {sec_sum.get('filing_date', 'N/A')} · {sec_sum.get('release_url', '')}）"
                        ),
                        f"- {'Headline Revenue / Diluted EPS / Gross Margin' if en else '新闻稿核心数字（营收 / 稀释 EPS / 毛利率）'}: {rev_txt} / {eps_txt} / {gm_txt}",
                    ]
                )
                if sec_sum.get("guidance_snippet"):
                    sections.append(f"- {'Guidance Snippet' if en else '指引原话摘录'}: {sec_sum['guidance_snippet']}")
                if sec_sum.get("lead_summary"):
                    sections.append(f"- {'Lead Summary' if en else '新闻稿导语'}: {sec_sum['lead_summary']}")
                sections.append("")
            else:
                sections.extend(
                    [
                        (
                            f"## 4. Official SEC 8-K Press Release\n- Skipped latest quarter's 8-K press release to prevent cross-quarter contamination during **{req.target_quarter or 'historical'}** backfill. Rely on the XBRL row for that quarter and the transcript slices below."
                            if en
                            else f"## 四、官方 SEC 8-K 新闻稿\n- 当前为 **{req.target_quarter or '历史季度'}** 补录模式，已自动屏蔽最新季度的 8-K 新闻稿原文以防串季；请严格依据上方 XBRL 表对应季度与下方该季电话会切片生成。"
                        ),
                        "",
                    ]
                )
        elif draft.press_text:
            sections.extend(
                [
                    (
                        f"## 4. Official Earnings Press Release (SEC {draft.form} · Filed {draft.filing_date} · {draft.release_url or ''})"
                        if en
                        else f"## 四、官方一手财报新闻稿（SEC {draft.form} · 披露日 {draft.filing_date} · {draft.release_url or ''}）"
                    ),
                    draft.press_text[:12000],
                    "",
                ]
            )

        # 5. Optional User-Pasted or Actor-Extracted Transcript / AI Research Slices
        transcript_clean = req.transcript_text.strip()
        if transcript_clean:
            max_transcript_chars = 32000
            clipped = transcript_clean[:max_transcript_chars]
            if len(transcript_clean) > max_transcript_chars:
                clipped += (
                    f"\n\n[... truncated at {max_transcript_chars:,} chars of {len(transcript_clean):,} total ...]"
                    if en
                    else f"\n\n[... 原文共 {len(transcript_clean):,} 字符，已保留前 {max_transcript_chars:,} 字符 ...]"
                )
            sections.extend(
                [
                    "## 5. Earnings Call Transcript / AI Research Slices (Actor-Extracted or User Input)"
                    if en
                    else "## 五、业绩电话会逐字稿 / Actor 精选切片（含管理层陈述与 Q&A 原话）",
                    clipped,
                    "",
                ]
            )

        if req.custom_focus.strip():
            sections.extend(
                [
                    "## 6. Additional Focus Questions" if en else "## 六、本次特别关注问题",
                    req.custom_focus.strip(),
                    "",
                ]
            )

        prompt_md = "\n".join(sections).strip() + "\n"
        return {
            "ticker": sym,
            "draft": draft.model_dump(),
            "has_prev_baseline": prev_card is not None,
            "prev_quarter_label": prev_card.fiscal_quarter if prev_card else None,
            "char_count": len(prompt_md),
            "approx_tokens": max(1, len(prompt_md) // 3),
            "prompt_markdown": prompt_md,
        }

    def save_card_from_response(
        self,
        ticker: str,
        req: EarningsCardSaveRequest,
    ) -> tuple[EarningsCardRecord, bool, str | None, str | None]:
        """Parse pasted/generated AI output (JSON or Markdown fallback) and store in SQLite.

        Returns `(record, structured_ok, parse_err, duplicate_warning)`.
        """
        sym = ticker.strip().upper()
        parsed_card, parse_err = extract_json_payload(req.raw_content)

        if parsed_card is not None:
            fq = req.fiscal_quarter.strip() or parsed_card.fiscal_quarter or f"{sym} Latest Quarter"
            p_end = req.period_end or parsed_card.period_end
            r_date = req.report_date or parsed_card.report_date
            verdict = req.overall_verdict or parsed_card.overall_verdict
        else:
            fq = req.fiscal_quarter.strip() or f"{sym} 财报复盘 ({utc_now_iso()[:10]})"
            p_end = req.period_end
            r_date = req.report_date or utc_now_iso()[:10]
            verdict = req.overall_verdict or "mixed"

        existing_cards = self.db.list_earnings_cards(sym, limit=20)
        dup_warn: str | None = None
        for ex in existing_cards:
            if ex.fiscal_quarter.strip().lower() == fq.strip().lower() or (
                req.source_accession and req.source_accession != "surprises_only" and ex.source_accession == req.source_accession
            ):
                dup_warn = f"已存在同季度卡片（{ex.fiscal_quarter}），本次已作为新版本保留，可在下方按需删除旧版。"
                break

        rec = self.db.add_earnings_card(
            sym,
            fiscal_quarter=fq,
            period_end=p_end,
            report_date=r_date,
            overall_verdict=verdict,
            card=parsed_card,
            raw_markdown=req.raw_content,
            prompt_snapshot=req.prompt_snapshot,
            source_accession=req.source_accession,
        )
        return rec, parsed_card is not None, parse_err, dup_warn

    async def generate_card_via_local_llm(
        self,
        ticker: str,
        req: EarningsPromptRequest,
        *,
        lang: str = "zh",
    ) -> dict[str, Any]:
        """Optional one-click generation via local OPENAI_API_KEY / OPENAI_BASE_URL."""
        if not self.llm_configured():
            raise RuntimeError("未检测到 OPENAI_API_KEY，请配置环境变量或使用手工复制 Prompt 模式。")

        prompt_bundle = await self.build_earnings_prompt(ticker, req, lang=lang)
        prompt_md = prompt_bundle["prompt_markdown"]
        draft = prompt_bundle["draft"]

        base_url = self.settings.openai_base_url.rstrip("/")
        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.openai_model,
            "temperature": 0.15,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a disciplined buy-side equity research analyst. Never fabricate numbers or management quotes. Return a valid JSON block matching the requested schema.",
                },
                {"role": "user", "content": prompt_md},
            ],
        }

        client_kwargs: dict[str, Any] = {"timeout": 120.0, "follow_redirects": True}
        if self._llm_transport is not None:
            client_kwargs["transport"] = self._llm_transport
        else:
            proxy = httpx_proxy_url()
            if proxy:
                client_kwargs["proxy"] = proxy

        async with httpx.AsyncClient(**client_kwargs) as client:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                raise RuntimeError(f"LLM API 请求失败 ({resp.status_code}): {resp.text[:300]}")
            data = resp.json()

        choices = data.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            content = str((choices[0].get("message") or {}).get("content") or "").strip()
        if not content:
            raise RuntimeError("LLM API 返回空内容，请检查模型配置或改用手工复制 Prompt。")

        if req.is_historical_quarter:
            save_req = EarningsCardSaveRequest(
                raw_content=content,
                fiscal_quarter=(req.target_quarter or "").strip(),
                period_end=req.target_period_end,
                report_date=req.target_call_date,
                prompt_snapshot=prompt_md,
                source_accession=None,
            )
        else:
            save_req = EarningsCardSaveRequest(
                raw_content=content,
                period_end=draft.get("period_end"),
                report_date=draft.get("filing_date") or None,
                prompt_snapshot=prompt_md,
                source_accession=draft.get("accession") or None,
            )
        card_rec, structured_ok, parse_err, dup_warn = self.save_card_from_response(ticker, save_req)
        return {
            "card": card_rec.model_dump(),
            "structured_parsed": structured_ok,
            "parse_warning": parse_err if not structured_ok else None,
            "duplicate_warning": dup_warn,
            "model_used": self.settings.openai_model,
        }
