"""REST API endpoints for the Equity Anchor Workbench."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from backend.models import (
    AINoteCreateRequest,
    AINoteRecord,
    PeersUpdateRequest,
    PromptBuildRequest,
    PromptLLMGenerateRequest,
    SOTPModelPayload,
    StockWorkbenchResponse,
    ValuationRequestOptions,
    WatchlistAddRequest,
    utc_now_iso,
)
from backend.proxy_env import proxy_in_use
from backend.services.demo_fixtures import list_demo_tickers, load_demo_fixture
from backend.services.prompt_builder import build_research_prompt, generate_research_note_via_local_llm
from backend.services.workbench_service import RefreshMode, WorkbenchService
from backend.storage.db import make_params_hash

router = APIRouter(prefix="/api", tags=["workbench"])


def get_service(request: Request) -> WorkbenchService:
    return request.app.state.service


@router.get("/health")
async def health(service: WorkbenchService = Depends(get_service)) -> dict[str, Any]:
    auth = service.apify.auth_info()
    return {
        "status": "ok",
        "apify": {
            "configured": auth.configured,
            "source": auth.source,
            "username": auth.username,
            "auth_method": auth.auth_method,
            "forensic_actor_id": service.settings.apify_forensic_actor_id,
            "valuation_actor_id": service.settings.apify_valuation_actor_id,
            "transcript_actor_id": service.settings.apify_transcript_actor_id,
        },
        "demo": {
            "enabled": service.settings.demo_mode,
            "available_tickers": list_demo_tickers(),
        },
        "market_apis": {
            "yfinance": True,
            "finnhub_configured": bool(service.settings.finnhub_api_key),
            "fmp_configured": bool(service.settings.fmp_api_key),
            "proxy_in_use": proxy_in_use(),
        },
        "llm": {
            "configured": bool(service.settings.openai_api_key and service.settings.openai_api_key.strip()),
            "model": service.settings.openai_model,
            "base_url": service.settings.openai_base_url,
        },
        "cache_policy": {
            "l1_ttl_days": service.settings.l1_cache_ttl_days,
            "l2_daily_ttl_hours": service.settings.l2_daily_ttl_hours,
            "l2_spot_ttl_minutes": service.settings.l2_spot_ttl_minutes,
            "l3_unstarred_keep_days_normal": service.settings.l3_unstarred_keep_days_normal,
            "l3_unstarred_keep_days_dense": service.settings.l3_unstarred_keep_days_dense,
            "l3_dense_threshold": service.settings.l3_dense_threshold,
            "sec_revalidation": service.settings.enable_sec_filing_revalidation,
        },
        "cache_stats": service.db.cache_stats(),
    }


@router.get("/watchlist")
async def list_watchlist(service: WorkbenchService = Depends(get_service)) -> dict[str, Any]:
    return {"items": service.db.list_watchlist()}


@router.post("/watchlist")
async def add_watchlist(
    req: WatchlistAddRequest,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    sym = req.ticker.strip().upper()
    service.db.upsert_watchlist(sym, name=req.name.strip(), tags=req.tags)
    return {"ok": True, "ticker": sym, "items": service.db.list_watchlist()}


@router.delete("/watchlist/{ticker}")
async def delete_watchlist(
    ticker: str,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    removed = service.db.remove_watchlist(ticker)
    return {"ok": removed, "items": service.db.list_watchlist()}


@router.get("/stock/{ticker}", response_model=StockWorkbenchResponse)
async def get_stock(
    ticker: str,
    refresh_mode: RefreshMode = Query(default="auto"),
    sbc_treatment: Literal["deduct_from_fcf", "ignore"] = Query(default="deduct_from_fcf"),
    capex_basis: Literal["total_capex", "maintenance_proxy"] = Query(default="total_capex"),
    terminal_method: Literal["gordon_growth", "exit_multiple"] = Query(default="gordon_growth"),
    global_wacc: float | None = Query(default=None, ge=0.04, le=0.25),
    exit_multiple_override: float | None = Query(default=None, ge=3.0, le=60.0),
    target_fcf_yield_mid: float | None = Query(default=None, ge=0.015, le=0.20),
    demo: bool = Query(default=False),
    lang: Literal["zh", "en"] = Query(default="zh"),
    service: WorkbenchService = Depends(get_service),
) -> StockWorkbenchResponse:
    sym = ticker.strip().upper()
    if not sym or len(sym) > 16:
        raise HTTPException(status_code=400, detail="Invalid ticker symbol.")
    opts = ValuationRequestOptions(
        sbc_treatment=sbc_treatment,
        capex_basis=capex_basis,
        terminal_method=terminal_method,
        global_wacc=global_wacc,
        exit_multiple_override=exit_multiple_override,
        target_fcf_yield_mid=target_fcf_yield_mid,
    )
    return await service.get_stock_workbench(
        sym,
        refresh_mode=refresh_mode,
        options=opts,
        use_demo=True if demo else None,
        lang=lang,
    )


@router.put("/stock/{ticker}/peers")
async def update_peers(
    ticker: str,
    req: PeersUpdateRequest,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    sym = ticker.strip().upper()
    cleaned = [p for p in req.peers if p != sym]
    service.db.set_custom_peers(sym, cleaned)
    return {"ok": True, "ticker": sym, "peers": cleaned}


@router.put("/stock/{ticker}/sotp")
async def update_sotp(
    ticker: str,
    payload: SOTPModelPayload,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    sym = ticker.strip().upper()
    service.db.set_sotp_model(sym, payload)
    return {"ok": True, "ticker": sym, "sotp": payload.model_dump()}


@router.post("/stock/{ticker}/prompt")
async def generate_prompt(
    ticker: str,
    req: PromptBuildRequest,
    sbc_treatment: Literal["deduct_from_fcf", "ignore"] = Query(default="deduct_from_fcf"),
    capex_basis: Literal["total_capex", "maintenance_proxy"] = Query(default="total_capex"),
    terminal_method: Literal["gordon_growth", "exit_multiple"] = Query(default="gordon_growth"),
    global_wacc: float | None = Query(default=None, ge=0.04, le=0.25),
    target_fcf_yield_mid: float | None = Query(default=None, ge=0.015, le=0.20),
    demo: bool = Query(default=False),
    lang: Literal["zh", "en"] = Query(default="zh"),
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    opts = ValuationRequestOptions(
        sbc_treatment=sbc_treatment,
        capex_basis=capex_basis,
        terminal_method=terminal_method,
        global_wacc=global_wacc,
        target_fcf_yield_mid=target_fcf_yield_mid,
    )
    sym = ticker.strip().upper()
    data = await service.get_stock_workbench(
        sym,
        refresh_mode="auto",
        options=opts,
        use_demo=True if demo else None,
        lang=lang,
    )
    cards = service.db.list_earnings_cards(sym, limit=1)
    latest_card = cards[0] if cards else None
    eco_items = service.db.list_ecosystem_items(sym, limit=15)
    return build_research_prompt(
        data,
        req,
        latest_earnings_card=latest_card,
        ecosystem_items=eco_items,
        lang=lang,
    )


@router.post("/stock/{ticker}/prompt/generate-llm")
async def generate_prompt_via_llm(
    ticker: str,
    req: PromptLLMGenerateRequest,
    request: Request,
    sbc_treatment: Literal["deduct_from_fcf", "ignore"] = Query(default="deduct_from_fcf"),
    capex_basis: Literal["total_capex", "maintenance_proxy"] = Query(default="total_capex"),
    terminal_method: Literal["gordon_growth", "exit_multiple"] = Query(default="gordon_growth"),
    global_wacc: float | None = Query(default=None, ge=0.04, le=0.25),
    target_fcf_yield_mid: float | None = Query(default=None, ge=0.015, le=0.20),
    demo: bool = Query(default=False),
    lang: Literal["zh", "en"] = Query(default="zh"),
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    if not (service.settings.openai_api_key and service.settings.openai_api_key.strip()):
        raise HTTPException(
            status_code=400,
            detail=(
                "OPENAI_API_KEY is not configured. Set it in .env or copy the prompt manually."
                if lang == "en"
                else "未检测到 OPENAI_API_KEY，请配置环境变量或使用手工复制 Prompt 模式。"
            ),
        )
    opts = ValuationRequestOptions(
        sbc_treatment=sbc_treatment,
        capex_basis=capex_basis,
        terminal_method=terminal_method,
        global_wacc=global_wacc,
        target_fcf_yield_mid=target_fcf_yield_mid,
    )
    sym = ticker.strip().upper()
    data = await service.get_stock_workbench(
        sym,
        refresh_mode="auto",
        options=opts,
        use_demo=True if demo else None,
        lang=lang,
    )
    cards = service.db.list_earnings_cards(sym, limit=1)
    latest_card = cards[0] if cards else None
    eco_items = service.db.list_ecosystem_items(sym, limit=15)
    prompt_bundle = build_research_prompt(
        data,
        req,
        latest_earnings_card=latest_card,
        ecosystem_items=eco_items,
        lang=lang,
    )
    prompt_md = prompt_bundle["prompt_markdown"]
    earnings_svc = getattr(request.app.state, "earnings_service", None)
    transport = getattr(earnings_svc, "_llm_transport", None) if earnings_svc is not None else None
    try:
        content, model_used = await generate_research_note_via_local_llm(
            service.settings,
            prompt_md,
            lang=lang,
            transport=transport,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM 调用异常：{exc}") from exc

    auto_title = f"{sym} · {prompt_bundle['title']} ({utc_now_iso()[:10]} · {model_used})"
    note_title = req.title.strip() or auto_title
    note = service.db.add_ai_note(
        sym,
        template_type=req.template,
        title=note_title,
        prompt_snapshot=prompt_md,
        ai_response_md=content,
    )
    return {
        "note": note.model_dump(),
        "prompt_markdown": prompt_md,
        "char_count": prompt_bundle["char_count"],
        "approx_tokens": prompt_bundle["approx_tokens"],
        "model_used": model_used,
    }


@router.get("/stock/{ticker}/notes", response_model=list[AINoteRecord])
async def get_notes(
    ticker: str,
    service: WorkbenchService = Depends(get_service),
) -> list[AINoteRecord]:
    return service.db.list_ai_notes(ticker.strip().upper())


@router.post("/stock/{ticker}/notes", response_model=AINoteRecord)
async def create_note(
    ticker: str,
    req: AINoteCreateRequest,
    service: WorkbenchService = Depends(get_service),
) -> AINoteRecord:
    sym = ticker.strip().upper()
    title = req.title.strip() or f"{sym} · {req.template_type}"
    return service.db.add_ai_note(
        sym,
        template_type=req.template_type,
        title=title,
        prompt_snapshot=req.prompt_snapshot,
        ai_response_md=req.ai_response_md,
        structured_json=req.structured_json,
    )


@router.delete("/notes/{note_id}")
async def delete_note(
    note_id: int,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    deleted = service.db.delete_ai_note(note_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Note not found")
    return {"ok": True, "id": note_id}


@router.get("/stock/{ticker}/audit")
async def get_audit(
    ticker: str,
    sbc_treatment: Literal["deduct_from_fcf", "ignore"] = Query(default="deduct_from_fcf"),
    capex_basis: Literal["total_capex", "maintenance_proxy"] = Query(default="total_capex"),
    terminal_method: Literal["gordon_growth", "exit_multiple"] = Query(default="gordon_growth"),
    global_wacc: float | None = Query(default=None, ge=0.04, le=0.25),
    exit_multiple_override: float | None = Query(default=None, ge=3.0, le=60.0),
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    sym = ticker.strip().upper()
    opts = ValuationRequestOptions(
        sbc_treatment=sbc_treatment,
        capex_basis=capex_basis,
        terminal_method=terminal_method,
        global_wacc=global_wacc,
        exit_multiple_override=exit_multiple_override,
    )
    active_hash = make_params_hash(opts.l1_params_dict())
    forensic_cache = service.db.get_latest_actor_cache(sym, "forensic")
    val_cache = service.db.get_actor_cache(sym, "valuation", active_hash) or service.db.get_latest_actor_cache(
        sym, "valuation"
    )
    all_l1_variants = service.db.list_actor_caches(sym)
    spot_cache = service.db.get_market_cache(sym, "spot")
    cons_cache = service.db.get_market_cache(sym, "consensus")
    demo_fixture = (
        load_demo_fixture(sym)
        if forensic_cache is None and val_cache is None
        and (service.settings.demo_mode or not service.apify.auth_info().configured)
        else None
    )
    if demo_fixture is not None:
        fr_demo = demo_fixture.get("forensic_report") or {}
        val_demo = demo_fixture.get("valuation_report") or {}
        snap_date = demo_fixture.get("snapshot_date")
        return {
            "ticker": sym,
            "is_demo": True,
            "active_params_hash": active_hash,
            "audit_runs": service.db.list_audit_runs(sym, limit=40),
            "cache_entries": {
                "forensic": {
                    "present": True,
                    "is_fresh": True,
                    "fetched_at": snap_date,
                    "expires_at": None,
                    "latest_filing_date": demo_fixture.get("forensic_as_of_filing_date"),
                    "apify_run_id": "offline-demo",
                },
                "valuation_active": {
                    "present": True,
                    "params_hash": "offline-demo",
                    "is_fresh": True,
                    "fetched_at": snap_date,
                    "expires_at": None,
                    "latest_filing_date": demo_fixture.get("valuation_as_of_filing_date"),
                    "apify_run_id": "offline-demo",
                },
                "all_l1_variants": [],
                "spot": {
                    "present": bool(demo_fixture.get("spot")),
                    "is_fresh": True,
                    "fetched_at": snap_date,
                    "expires_at": None,
                    "source": "offline_demo_snapshot",
                },
                "consensus": {
                    "present": bool(demo_fixture.get("consensus")),
                    "is_fresh": True,
                    "fetched_at": snap_date,
                    "expires_at": None,
                    "source": "offline_demo_snapshot",
                },
            },
            "tag_lineage": {
                "forensic": fr_demo.get("tag_lineage") or {},
                "valuation": val_demo.get("tag_lineage") or {},
            },
            "qa_flags": {
                "forensic": fr_demo.get("qa_flags") or [],
                "valuation": val_demo.get("qa_flags") or [],
            },
        }
    return {
        "ticker": sym,
        "active_params_hash": active_hash,
        "audit_runs": service.db.list_audit_runs(sym, limit=40),
        "cache_entries": {
            "forensic": {
                "present": forensic_cache is not None,
                "is_fresh": forensic_cache["is_fresh"] if forensic_cache else False,
                "fetched_at": forensic_cache["fetched_at"] if forensic_cache else None,
                "expires_at": forensic_cache["expires_at"] if forensic_cache else None,
                "latest_filing_date": forensic_cache["latest_filing_date"] if forensic_cache else None,
                "apify_run_id": forensic_cache["apify_run_id"] if forensic_cache else None,
            },
            "valuation_active": {
                "present": val_cache is not None,
                "params_hash": val_cache["params_hash"] if val_cache else active_hash,
                "is_fresh": val_cache["is_fresh"] if val_cache else False,
                "fetched_at": val_cache["fetched_at"] if val_cache else None,
                "expires_at": val_cache["expires_at"] if val_cache else None,
                "latest_filing_date": val_cache["latest_filing_date"] if val_cache else None,
                "apify_run_id": val_cache["apify_run_id"] if val_cache else None,
            },
            "all_l1_variants": all_l1_variants,
            "spot": {
                "present": spot_cache is not None,
                "is_fresh": spot_cache["is_fresh"] if spot_cache else False,
                "fetched_at": spot_cache["fetched_at"] if spot_cache else None,
                "expires_at": spot_cache["expires_at"] if spot_cache else None,
                "source": spot_cache["source"] if spot_cache else None,
            },
            "consensus": {
                "present": cons_cache is not None,
                "is_fresh": cons_cache["is_fresh"] if cons_cache else False,
                "fetched_at": cons_cache["fetched_at"] if cons_cache else None,
                "expires_at": cons_cache["expires_at"] if cons_cache else None,
                "source": cons_cache["source"] if cons_cache else None,
            },
        },
        "tag_lineage": {
            "forensic": (forensic_cache["payload"].get("tag_lineage") if forensic_cache else {}),
            "valuation": (val_cache["payload"].get("tag_lineage") if val_cache else {}),
        },
        "qa_flags": {
            "forensic": (forensic_cache["payload"].get("qa_flags") if forensic_cache else []),
            "valuation": (val_cache["payload"].get("qa_flags") if val_cache else []),
        },
    }
