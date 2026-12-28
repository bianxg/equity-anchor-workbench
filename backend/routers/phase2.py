"""Phase 2 FastAPI Router: Earnings Comparison Cards & Ecosystem Radar."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from backend.clients.apify_client import ApifyClientError
from backend.models import (
    EarningsCardRecord,
    EarningsCardSaveRequest,
    EarningsDraftRecord,
    EarningsPromptRequest,
    EarningsTranscriptFetchRequest,
    EarningsTranscriptResponse,
    EcosystemMapPayload,
    EcosystemOverviewResponse,
)
from backend.services.earnings_card_service import EarningsCardService
from backend.services.ecosystem_service import EcosystemService

router = APIRouter(prefix="/api", tags=["phase2"])


class StarToggleRequest(BaseModel):
    starred: bool


def get_earnings_service(request: Request) -> EarningsCardService:
    return request.app.state.earnings_service


def get_ecosystem_service(request: Request) -> EcosystemService:
    return request.app.state.ecosystem_service


# ---------------------------------------------------------------------------
# Earnings Post-Release Comparison Cards
# ---------------------------------------------------------------------------


@router.get("/stock/{ticker}/earnings/draft", response_model=EarningsDraftRecord)
async def get_earnings_draft(
    ticker: str,
    force: bool = Query(default=False),
    cached_only: bool = Query(default=False),
    svc: EarningsCardService = Depends(get_earnings_service),
) -> EarningsDraftRecord:
    return await svc.get_or_fetch_draft(ticker.strip().upper(), force=force, cached_only=cached_only)


@router.get("/stock/{ticker}/earnings/transcript", response_model=EarningsTranscriptResponse)
async def get_earnings_transcript(
    ticker: str,
    mode: Literal["slices", "full"] = Query(default="slices"),
    cached_only: bool = Query(default=True),
    force: bool = Query(default=False),
    quarters: int = Query(default=2, ge=1, le=4),
    max_tokens: int = Query(default=5000, ge=1000, le=24000),
    quarter_key: str | None = Query(default=None),
    lang: Literal["zh", "en"] = Query(default="zh"),
    svc: EarningsCardService = Depends(get_earnings_service),
) -> EarningsTranscriptResponse:
    try:
        return await svc.get_or_fetch_transcript(
            ticker.strip().upper(),
            mode=mode,
            force=force,
            cached_only=cached_only,
            quarters=quarters,
            max_tokens=max_tokens,
            quarter_key=quarter_key,
            lang=lang,
        )
    except ApifyClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"电话会 Actor 调用异常：{exc}") from exc


@router.post("/stock/{ticker}/earnings/transcript/fetch", response_model=EarningsTranscriptResponse)
async def fetch_earnings_transcript(
    ticker: str,
    req: EarningsTranscriptFetchRequest,
    lang: Literal["zh", "en"] = Query(default="zh"),
    svc: EarningsCardService = Depends(get_earnings_service),
) -> EarningsTranscriptResponse:
    try:
        return await svc.get_or_fetch_transcript(
            ticker.strip().upper(),
            mode=req.mode,
            force=req.force,
            cached_only=False,
            quarters=req.quarters,
            max_tokens=req.max_tokens,
            quarter_key=req.quarter_key,
            lang=lang,
        )
    except ApifyClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"电话会 Actor 调用异常：{exc}") from exc


@router.post("/stock/{ticker}/earnings/prompt")
async def build_earnings_prompt(
    ticker: str,
    req: EarningsPromptRequest,
    lang: Literal["zh", "en"] = Query(default="zh"),
    svc: EarningsCardService = Depends(get_earnings_service),
) -> dict[str, Any]:
    return await svc.build_earnings_prompt(ticker.strip().upper(), req, lang=lang)


@router.post("/stock/{ticker}/earnings/generate-llm")
async def generate_earnings_card_llm(
    ticker: str,
    req: EarningsPromptRequest,
    lang: Literal["zh", "en"] = Query(default="zh"),
    svc: EarningsCardService = Depends(get_earnings_service),
) -> dict[str, Any]:
    try:
        return await svc.generate_card_via_local_llm(ticker.strip().upper(), req, lang=lang)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM 调用异常：{exc}") from exc


@router.get("/stock/{ticker}/earnings/cards", response_model=list[EarningsCardRecord])
async def list_earnings_cards(
    ticker: str,
    svc: EarningsCardService = Depends(get_earnings_service),
) -> list[EarningsCardRecord]:
    return svc.db.list_earnings_cards(ticker.strip().upper())


@router.post("/stock/{ticker}/earnings/cards")
async def save_earnings_card(
    ticker: str,
    req: EarningsCardSaveRequest,
    svc: EarningsCardService = Depends(get_earnings_service),
) -> dict[str, Any]:
    rec, parsed_ok, parse_err, dup_warn = svc.save_card_from_response(ticker.strip().upper(), req)
    return {
        "card": rec.model_dump(),
        "structured_parsed": parsed_ok,
        "parse_warning": parse_err if not parsed_ok else None,
        "duplicate_warning": dup_warn,
    }


@router.delete("/earnings/cards/{card_id}")
async def delete_earnings_card(
    card_id: int,
    svc: EarningsCardService = Depends(get_earnings_service),
) -> dict[str, Any]:
    ok = svc.db.delete_earnings_card(card_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Earnings card not found")
    return {"ok": True, "id": card_id}


# ---------------------------------------------------------------------------
# Ecosystem Radar (Suppliers / Customers / Competitors News & Earnings)
# ---------------------------------------------------------------------------


@router.get("/stock/{ticker}/ecosystem", response_model=EcosystemOverviewResponse)
async def get_ecosystem(
    ticker: str,
    relation: str = Query(default="all"),
    item_type: str = Query(default="all"),
    source_filter: str = Query(default="all"),
    starred_only: bool = Query(default=False),
    limit: int = Query(default=25, ge=5, le=150),
    svc: EcosystemService = Depends(get_ecosystem_service),
) -> EcosystemOverviewResponse:
    return await svc.get_ecosystem_overview(
        ticker.strip().upper(),
        relation=relation,
        item_type=item_type,
        source_filter=source_filter,
        starred_only=starred_only,
        limit=limit,
    )


@router.put("/stock/{ticker}/ecosystem/map")
async def update_ecosystem_map(
    ticker: str,
    payload: EcosystemMapPayload,
    svc: EcosystemService = Depends(get_ecosystem_service),
) -> dict[str, Any]:
    sym = ticker.strip().upper()
    svc.db.set_custom_ecosystem_map(sym, payload)
    return {"ok": True, "ticker": sym, "ecosystem_map": payload.model_dump()}


@router.post("/stock/{ticker}/ecosystem/sync")
async def sync_ticker_ecosystem(
    ticker: str,
    force: bool = Query(default=False),
    translate_titles: bool = Query(default=True),
    svc: EcosystemService = Depends(get_ecosystem_service),
) -> dict[str, Any]:
    return await svc.sync_ticker_ecosystem(
        ticker.strip().upper(),
        force=force,
        translate_titles=translate_titles,
    )


@router.post("/ecosystem/sync-watchlist")
async def sync_all_watchlist_ecosystem(
    force: bool = Query(default=False),
    translate_titles: bool = Query(default=True),
    svc: EcosystemService = Depends(get_ecosystem_service),
) -> dict[str, Any]:
    wl = svc.db.list_watchlist()
    results = []
    for item in wl:
        tk = item["ticker"]
        try:
            r = await svc.sync_ticker_ecosystem(tk, force=force, translate_titles=translate_titles)
            results.append(r)
        except Exception as exc:
            results.append({"ticker": tk, "error": str(exc)})
    return {"synced_count": len(results), "results": results}


@router.patch("/ecosystem/items/{item_id}/star")
async def star_ecosystem_item(
    item_id: int,
    req: StarToggleRequest,
    svc: EcosystemService = Depends(get_ecosystem_service),
) -> dict[str, Any]:
    ok = svc.db.set_ecosystem_item_starred(item_id, req.starred)
    if not ok:
        raise HTTPException(status_code=404, detail="Ecosystem item not found")
    return {"ok": True, "id": item_id, "is_starred": req.starred}


@router.delete("/ecosystem/items/{item_id}")
async def delete_ecosystem_item(
    item_id: int,
    svc: EcosystemService = Depends(get_ecosystem_service),
) -> dict[str, Any]:
    ok = svc.db.soft_delete_ecosystem_item(item_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Ecosystem item not found")
    return {"ok": True, "id": item_id}
