"""FastAPI application factory & entrypoint for Equity Anchor Workbench."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend.clients.apify_client import ApifyActorClient
from backend.clients.ecosystem_client import EcosystemClient
from backend.clients.edgar_press_client import EdgarPressClient
from backend.clients.market_client import MarketDataClient
from backend.config import FRONTEND_DIR, PROJECT_ROOT, Settings, get_settings
from backend.proxy_env import apply_proxy_env
from backend.routers.phase2 import router as phase2_router
from backend.routers.research import router as research_router
from backend.services.earnings_card_service import EarningsCardService
from backend.services.ecosystem_service import EcosystemService
from backend.services.workbench_service import WorkbenchService
from backend.storage.db import WorkbenchDB

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def create_app(
    *,
    settings: Settings | None = None,
    db: WorkbenchDB | None = None,
    apify_client: ApifyActorClient | None = None,
    market_client: MarketDataClient | None = None,
    edgar_press: EdgarPressClient | None = None,
    ecosystem_client: EcosystemClient | None = None,
) -> FastAPI:
    apply_proxy_env()
    cfg = settings or get_settings()
    database = db or WorkbenchDB(cfg.db_path)
    apify = apify_client or ApifyActorClient(cfg)
    market = market_client or MarketDataClient(cfg)
    press = edgar_press or EdgarPressClient(cfg)
    eco_cli = ecosystem_client or EcosystemClient(cfg)

    service = WorkbenchService(cfg, database, apify, market)
    earnings_service = EarningsCardService(cfg, database, press, market, apify_client=apify)
    ecosystem_service = EcosystemService(cfg, database, eco_cli, press, market)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            for cli in (apify, market, press, eco_cli):
                aclose = getattr(cli, "aclose", None)
                if callable(aclose):
                    await aclose()

    app = FastAPI(
        title="Equity Anchor Workbench",
        version="0.2.0",
        description="Deterministic SEC Forensic Quality, 7-Anchor Valuation, Earnings Cards & Ecosystem Radar",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.db = database
    app.state.service = service
    app.state.earnings_service = earnings_service
    app.state.ecosystem_service = ecosystem_service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(research_router)
    app.include_router(phase2_router)

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def serve_index() -> HTMLResponse:
        index_path = Path(FRONTEND_DIR) / "index.html"
        html = index_path.read_text(encoding="utf-8")
        # Append file mtime query params so normal browser reload never mixes new HTML with cached JS/CSS
        for asset in ("styles.css", "i18n.js", "app.js"):
            asset_path = Path(FRONTEND_DIR) / asset
            if asset_path.exists():
                ver = int(asset_path.stat().st_mtime)
                html = html.replace(f"/static/{asset}", f"/static/{asset}?v={ver}")
        return HTMLResponse(content=html, headers={"Cache-Control": "no-cache"})

    @app.get("/guide", include_in_schema=False)
    async def serve_guide() -> FileResponse:
        guide_path = Path(PROJECT_ROOT) / "docs" / "user_guide.html"
        return FileResponse(str(guide_path))

    return app


app = create_app()
