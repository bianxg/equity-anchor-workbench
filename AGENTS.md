# AGENTS.md — Equity Anchor Workbench (AI 投研副驾驶)

Personal fundamental equity research workbench built on **Python 3.12+ + FastAPI + SQLite (WAL) + Vanilla HTML/JS + local ECharts**. Designed for deterministic, zero-black-box quality screening, 7-anchor valuation (Football Field chart), post-earnings comparison cards, and supply-chain/competitor ecosystem tracking.

## Environment & Commands

- **Python Environment**: Python `3.12+` (managed via `uv`). **Always** use `.venv/bin/python` (or the equivalent virtual environment interpreter on your OS) rather than the system `python3`.
- **Proxy**: Inherited automatically from `HTTP_PROXY` / `HTTPS_PROXY` via `backend/proxy_env.py`. Never hardcode proxy addresses.
- **Apify Auth**: Calls cloud Actors (`galore_star~sec-forensic-screener`, `galore_star~sec-reverse-dcf-valuation`, `galore_star~sec-earnings-call-transcripts`) decoupled from local Actor source. Reads `APIFY_TOKEN` if set, otherwise auto-discovers `~/.apify/auth.json` (Apify CLI v2 multi-profile format from `apify login`, with automatic 401 OAuth refresh via `apify info`). Never print or commit tokens.

```bash
# Run full automated test suite (mocked, zero external cost)
.venv/bin/pytest -v tests/

# Validate frontend JS syntax after editing frontend/i18n.js or frontend/app.js
node --check frontend/i18n.js && node --check frontend/app.js

# Start local web server (accessible over LAN)
.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8765

# Manual / crontab periodic ecosystem sync (suppliers/customers/competitors)
.venv/bin/python scripts/sync_ecosystem.py --all-watchlist
.venv/bin/python scripts/sync_ecosystem.py --tickers NVDA,AAPL --force
```

## Architecture & Directory Map

```text
equity-anchor-workbench/
├── backend/
│   ├── main.py                         # FastAPI app factory & static file mount
│   ├── config.py                       # Pydantic Settings (env + .env)
│   ├── proxy_env.py                    # HTTP(S)_PROXY normalization
│   ├── models.py                       # All Pydantic request/response & provenance schemas
│   ├── storage/db.py                   # SQLite WAL persistence & L1/L2/L3 cache manager
│   ├── clients/
│   │   ├── apify_client.py             # Apify REST v2 async client + free SEC filing-date check
│   │   ├── market_client.py            # yfinance -> Finnhub -> FMP fallback waterfall
│   │   ├── edgar_press_client.py       # Generic SEC 8-K (Item 2.02 Ex.99.1) & 6-K press fetcher
│   │   └── ecosystem_client.py         # Finnhub News + SA RSS + zh title translate + FinMind TW
│   ├── services/
│   │   ├── workbench_service.py        # L1/L2 tiered cache orchestration
│   │   ├── demo_fixtures.py            # Offline sanitized demo snapshot loader (AAPL/NVDA/TSM)
│   │   ├── valuation_synthesizer.py    # 7-Anchor unification, zero-Apify spot re-anchoring, SOTP
│   │   ├── applicability_advisor.py    # Valuation anchor applicability & blind-spot diagnostics
│   │   ├── financials_service.py       # Multi-quarter / annual XBRL series & YoY/margin calc
│   │   ├── earnings_card_service.py    # 8-K draft, anti-hallucination prompt, optional local LLM
│   │   ├── ecosystem_service.py        # Ecosystem sync, dedup, adaptive 7d/15d pruning
│   │   └── prompt_builder.py           # Anti-hallucination Markdown prompt workshop
│   ├── routers/
│   │   ├── research.py                 # Phase 1 routes (/health, /watchlist, /stock, /prompt, /audit)
│   │   └── phase2.py                   # Phase 2 routes (/earnings/*, /ecosystem/*)
│   └── data/
│       ├── default_peers.json          # Preset peers & valuation archetype tags
│       ├── default_ecosystem.json      # Preset suppliers/customers/competitors & TW supply codes
│       └── demo_fixtures/              # Bundled sanitized offline demo JSONs (zero API keys)
├── frontend/
│   ├── index.html                      # Single-page UI (Full-width Football Field + Tab order: Valuation -> Quality -> Financials -> Earnings -> Ecosystem -> Prompt)
│   ├── i18n.js                         # Zero-dependency EN/ZH auto-detect & toggle layer
│   ├── app.js                          # Vanilla JS + ECharts + theme manager + Chinese forensic localization
│   ├── styles.css                      # Dark & Light CSS themes (auto 07:00-19:00 light / night dark + manual toggle)
│   └── vendor/echarts.min.js           # Local ECharts bundle (zero CDN dependency)
├── docs/                               # USER_GUIDE.md, user_guide.html (/guide), COMPARISON*.md, screenshots/
├── scripts/sync_ecosystem.py           # Cron-ready CLI sync script
├── data/workbench.db                   # Runtime SQLite DB (git-ignored)
└── tests/                              # pytest suite (cache, synthesizer, advisor, API, earnings, ecosystem, demo/i18n)
```

## Key Invariants & Engineering Rules

1. **Zero Black-Box Auditability**:
   - Every valuation anchor and supplemental metric must attach `Provenance` (`source`, `as_of`, `fetched_at`, `cache_layer`, `cache_hit`, `formula`, `fallback_chain`, `raw_inputs`).
   - Never fabricate or silently guess missing financial numbers in prompts or services; surface explicit `N/A` and warnings.
2. **Tiered Cache Cost Control**:
   - **L1 (`actor_cache`)**: Default 7-day TTL isolated by `params_hash` (so changing `sbc_treatment` or `global_wacc` never pollutes the default cache). On expiry, run free SEC `submissions` filing-date check before re-invoking Apify.
   - **L2 (`market_cache`)**: Daily (24h) for consensus & peer snapshots; 60m for spot quotes. Refreshing spot (`refresh_mode=spot`) MUST re-anchor all price spreads and yields locally with **zero Apify calls**.
   - **L3 (`ecosystem_items`)**: Deduplicated by `(root_ticker, dedup_key)`. Starred (`is_starred=1`) items are **never** auto-pruned and are prioritized in prompts. Deleted items use **soft-delete (`is_deleted=1`)** so future syncs never resurrect manually deleted articles. Unstarred items adaptively prune at **15 days** when count ≤ 40 and **7 days** when count > 40.
3. **Backward Compatibility with Apify Actor Outputs**:
   - `valuation_synthesizer.py` must gracefully handle both v1.1 and v1.2 `sec-reverse-dcf-valuation` schemas (deriving `capital_allocation` and composite P25/P75 when absent).
   - Forensic quality dimensions use `raw_score_pct` (fallback `score`); Piotroski `signals` may be a list of objects or a dict.
4. **Frontend Conventions**:
   - Keep **zero CDN dependencies** (use `/static/vendor/echarts.min.js`).
   - Support both dark and light themes (`:root[data-theme="light"]` / `dark`), re-rendering ECharts on theme change.
   - Keep ECharts Football Field full-width with Anchors 1–7 unified inside the chart, full applicability badges + per-anchor notes underneath each Y-axis label, click-to-audit directly on Y-axis labels and bars, and `grid.containLabel: true` so Chinese Y-axis labels are never clipped.
   - Keep Tab 1 as **七锚拆解、敏感性与 SOTP** (matching the hero Football Field chart) and Tab 2 as **质地评估与财务排雷** (with Quality score/flags always visible in the top KPI strip, and all forensic red flags localized into Chinese while retaining original English in hover tooltips / audit drawer).
   - Escape all untrusted external text (`esc(...)`) before inserting into `innerHTML`.
5. **Full-Stack Bilingual (`EN / 中文`) i18n**:
   - Frontend defaults by browser language (`navigator.language`, persisted in `localStorage("eaw_lang")`) with a topbar toggle.
   - New static UI elements in `frontend/index.html` must include `data-en` / `data-en-ph` / `data-en-title`; dynamic JS in `frontend/app.js` uses `L(zh, en)` and `mapLbl(...)`.
   - Backend user-facing strings (`valuation_synthesizer.py`, `applicability_advisor.py`, `prompt_builder.py`, `earnings_card_service.py`, `workbench_service.py`) must accept `lang: str = "zh"` (default `"zh"` for backward compatibility) and return idiomatic English when `lang == "en"`.
6. **Offline Demo Mode**:
   - Bundled snapshots in `backend/data/demo_fixtures/` must be sanitized (strip `apify_run_id`, `dataset_id`, `run_id`, `username`, `auth_source`, `user_agent`).
   - Serving a demo ticker must make **zero external network calls**, explicitly mark `is_demo=True` and `DEMO_SNAPSHOT`, and never insert into `watchlist`.
7. **Security, Secrets & Public Open-Source Hygiene**:
   - Never log, echo, or commit `.env`, `APIFY_TOKEN`, `OPENAI_API_KEY`, `FINNHUB_API_KEY`, `FMP_API_KEY`, `~/.apify/auth.json`, or `data/*.db*`.
   - This repository is a **single public MIT GitHub repo** alongside local `.env` and `data/workbench.db`: never introduce OS-specific distro references, local user home paths, LAN IPs, private API relays, or non-standard model names into tracked files or `.env.example`.
   - Keep bilingual documentation synchronized (`README.md` English default, `README_ZH.md` Chinese; `docs/COMPARISON.md` / `docs/COMPARISON_ZH.md`).
   - Local LLM generation (`/api/stock/{ticker}/earnings/generate-llm` and `/api/stock/{ticker}/prompt/generate-llm`) is strictly opt-in via explicit button click; manual Prompt copy + paste-back must always remain fully functional without an LLM key.

## Verification Checklist Before Completing Changes

1. Run `.venv/bin/pytest -v tests/` — all tests must pass with zero network calls required.
2. If any frontend JS was modified, run `node --check frontend/i18n.js && node --check frontend/app.js`.
3. Add or update unit tests in `tests/` whenever changing cache rules, valuation math, applicability logic, parsers, or API routes.
4. Before staging/committing to this public repo, verify no secrets, personal paths, LAN IPs, or OS-specific environment assumptions were introduced into tracked files.

## Ask First Before

- Running `git commit` or `git push`.
- Installing new Python or Node packages into `.venv`.
- Modifying or deleting user data in `data/workbench.db` outside automated tests (tests must always use `tmp_path`).
- Changing Apify Actor IDs or calling Apify paid third-party Actors.
