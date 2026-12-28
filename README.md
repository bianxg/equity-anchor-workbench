# Equity Anchor Workbench

**English** | [简体中文](README_ZH.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](pyproject.toml)

A local-first US fundamental equity research workbench built on **Python 3.12 + FastAPI + SQLite (WAL) + Vanilla JS + local ECharts**. It brings **forensic quality screening**, a **7-anchor Football Field valuation chart**, **multi-year SEC XBRL financials**, **post-earnings 8-K/6-K comparison cards**, a **supply-chain / competitor ecosystem radar**, and an **anti-hallucination AI Prompt workshop** into one auditable single-page app.

> **Core philosophy — Deterministic math first, AI reasoning second, human decision last.**
>
> LLMs excel at synthesizing filings, spotting expectation gaps, and red-teaming a thesis, but they hallucinate numbers and slip on multi-step financial formulas. This workbench calculates every quality score, red flag, valuation anchor, and surprise metric **deterministically from official SEC filings and multi-source market data with full provenance**, then lets you feed those exact numbers to any AI with zero guesswork.

---

## Screenshots

### 7-Anchor Valuation Football Field & Applicability Advisor (Dark Theme · English)
![7-Anchor Valuation Football Field Chart and Applicability Advisor](docs/screenshots/hero-en-dark.jpg)

### White-Box 5-Dimension Quality Score & Forensic Screening
![White-Box 5-Dimension Quality Score and Forensic Accounting Panel](docs/screenshots/quality-en-dark.jpg)

<details>
<summary>Preview Light Theme &amp; Chinese UI (Auto Day/Night Theme + One-Click EN / 中文 Toggle)</summary>

![Chinese Light Theme Overview](docs/screenshots/hero-zh-light.jpg)

</details>

---

## Try It Immediately (Zero API Keys Required)

This repository follows a transparent **Open-Core** setup:

- **Offline Demo Mode (included, zero keys, zero network):** Bundled sanitized snapshots for **`AAPL`** (mature compounder), **`NVDA`** (high-growth expectations gap), and **`TSM`** (Form 20-F foreign issuer with ADR & FX handling) let you explore the entire workbench locally in seconds.
- **Live Arbitrary US Tickers (via Apify Cloud Actors):** Live forensic scoring and Reverse DCF runs call two published Apify Store Actors:
  - `galore_star~sec-forensic-screener`
  - `galore_star~sec-reverse-dcf-valuation`
  - Both Actor IDs are configurable via `APIFY_FORENSIC_ACTOR_ID` and `APIFY_VALUATION_ACTOR_ID` in `.env`.
  - L1 SQLite caching (7-day TTL) plus a **free SEC EDGAR `submissions` filing-date check** keeps repeat queries near zero cost. Spot price refreshes (`refresh_mode=spot`) re-anchor spreads and yields locally with **zero Apify calls**.

> No Apify credentials are required to run the test suite or explore `AAPL`, `NVDA`, and `TSM` offline.

---

## Key Features

1. **Full-Width 7-Anchor Football Field & Breakdown (Hero + Tab 1)**
   - Full-width hero chart unifies **all Anchors 1–7** (plus optional SOTP and 52-Week reference) in one ECharts Football Field with integrated **Applicability & Blind-Spot Advisor** diagnostics, full per-anchor applicability badges & explanations right under each Y-axis label, inline `Low – Mid – High (±vs Spot)` labels, and direct click-to-audit on left-side anchor labels or bars (opening the zero-black-box provenance drawer with formula, raw inputs, and applicability rationale).
   - Unifies 4 SEC-filing anchors and 3 market/forward anchors onto one per-share price axis (plus a **52-Week Trading Range** dashed reference bar, strictly excluded from the anchor median):
     1. **Market-Implied Expectations** (Reverse DCF / Implied ROE / Implied FFO CAGR)
     2. **Intrinsic Model** (SBC-adjusted True Owner Earnings DCF / Residual Income with **Justified P/B vs. Actual P/B** for financials / FFO DCF) with dual 5×5 sensitivity heatmaps (`WACC × Terminal g` and `WACC × Exit EV/FCF`)
     3. **Zero-Growth & Asset Floor** (Greenwald EPV / BVPS / TBVPS / NCAV)
     4. **5Y Zero-Lookahead Historical Range** (P25 / Median / P75 aligned to filing dates)
     5. **Peer Comps Anchor** (editable peer set; sector-routed multiples + **Forward P/E vs. Revenue Growth OLS scatter**)
     6. **Forward Consensus Anchor** (analyst targets, true `+1Y` consensus growth, & **Revisions / Positioning** card: 30D/90D EPS revisions, 4-month rating trend, short interest, 6M insider net)
     7. **Capital Efficiency & Net Shareholder Yield** (`ROIC − WACC`, dividends + buybacks − SBC dilution; top KPI `FCF Yield` subtitle dynamically follows `CapEx Basis` & `SBC Treatment`)
     - Optional **SOTP (Sum-of-the-Parts)** editor overlaid directly onto the Football Field.
   - Automatic **Applicability & Blind-Spot Advisor** flags mature compounders, cyclical peaks, multi-segment giants (suggesting SOTP with one-click jump), pre-revenue biotech/resource names, sector-wide valuation bubbles, and `impliedSharesOutstanding` > 5% share-count mismatches.
2. **White-Box Quality & Forensic Accounting (Top KPI + Tab 2)**
   - Top KPI strip surfaces quality score, grade, Piotroski F-Score, Beneish M-Score, and red-flag count above the fold; Tab 2 expands the full score bridge (`5-dimension weighted base → forensic penalties/caps → final quality score`), Piotroski F-Score (9 signals), Beneish M-Score, Altman Z''-Score, 3-tier restatement classification (`Little r`, amended filings, `Big R` 8-K 4.02), red-flag localization, and SEC `xbrl/frames` peer percentiles.
3. **Multi-Year Quarterly & Annual SEC XBRL Financials (Tab 3)**
   - 12–24 quarters and 7 annual periods with YoY growth, margins, derived Q4 flags, actual `filed` dates, SBC-adjusted FCF, and dual ECharts trend charts.
4. **Post-Earnings 8-K / 6-K Comparison Cards (Tab 4)**
   - Fetches official SEC `8-K Item 2.02 (Ex.99.1)` or `6-K` earnings releases plus a `FMP -> Finnhub -> yfinance` earnings surprise chain (EPS + revenue actual vs. estimate).
   - Works **100% manually** (copy anti-hallucination prompt → paste external AI output back) or optionally via one-click OpenAI-compatible LLM (`OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`). Supports side-by-side comparison across two quarters.
5. **Supply-Chain & Competitor Ecosystem Radar (Tab 5)**
   - Tracks the target ticker alongside editable upstream suppliers, downstream customers, and competitors (Seeking Alpha RSS, Finnhub Company News, recent SEC earnings summaries, and FinMind Taiwan supply-chain monthly revenue).
   - Priority sorting (starred → self → earnings/SA → other news), **permanent starring**, **soft-delete** (never resurrects deleted items), and **adaptive 15d/7d pruning**. Includes a cron-ready sync script (`scripts/sync_ecosystem.py`).
6. **Anti-Hallucination Prompt Workshop & Provenance Audit Drawer (Tab 6)**
   - 3 built-in templates (Deep Decision, Short/Bear Red-Team, Multi-Quarter Review) with selectable context modules, Markdown export, and archived AI response notes.
   - Zero-CDN local ECharts with auto (07:00–19:00 light / night dark) and manual theme switching.

---

## Quick Start

```bash
# 1. Create a Python 3.12+ virtual environment and install dependencies (using uv)
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"

# 2. (Optional) Copy environment config
cp .env.example .env

# 3. Run the automated test suite (mocked, zero network calls)
.venv/bin/pytest -v tests/

# 4. Launch the local web server
.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8765 --reload
```

Open `http://127.0.0.1:8765/` in your browser. Without Apify credentials, click **AAPL**, **NVDA**, or **TSM** right from the landing screen to explore the bundled offline demo snapshots.

### Enabling Live Queries for Any US Ticker

```bash
# Option 1: Authenticate via Apify CLI (auto-discovered from ~/.apify/auth.json)
apify login

# Option 2: Or set APIFY_TOKEN in .env
# Optional supplemental APIs: FMP_API_KEY, FINNHUB_API_KEY
# Optional one-click earnings LLM: OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
```

### Optional Cron Sync for Ecosystem Radar

```bash
# Manual test
.venv/bin/python scripts/sync_ecosystem.py --tickers NVDA,AAPL
.venv/bin/python scripts/sync_ecosystem.py --all-watchlist

# Crontab example (daily at 08:00 and 22:00)
0 8,22 * * * cd /path/to/equity-anchor-workbench && .venv/bin/python scripts/sync_ecosystem.py --all-watchlist >> data/sync_ecosystem.log 2>&1
```

---

## How It Compares

| Category | Representative Projects | Best For |
| :--- | :--- | :--- |
| **Financial Data Platforms & Parsers** | `OpenBB`, `edgartools` | Programmatic multi-asset pipelines, notebooks, and custom SDK workflows |
| **Multi-Agent AI Frameworks** | `TradingAgents`, `ai-hedge-fund`, `dexter`, `ValueCell` | Autonomous multi-agent debates, persona simulations, and LLM trading experiments |
| **Multi-Market AI Dashboards** | `daily_stock_analysis`, `Vibe-Research` | Broad US/CN/HK coverage and daily automated market digests |
| **Buy-Side Skills & SEC Scripts** | `equity-research-skill`, `edgar_analytics`, `sellside-research-engine` | CLI/library forensic scoring or lightweight agent prompt skills |
| **Equity Anchor Workbench** | *This project* | **All-in-one local US fundamental workbench**: deterministic SEC forensic screening, 7-anchor Football Field + applicability warnings, 8-K/6-K earnings cards, supply-chain radar, and zero-LLM-key anti-hallucination prompts |

See the full capability matrix and "when not to use this tool" guide in [docs/COMPARISON.md](docs/COMPARISON.md).

---

## Documentation

- **User & Interpretation Guide (English):** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Interactive Chinese Guide:** Start the server and visit `http://127.0.0.1:8765/guide` (source: [docs/user_guide.html](docs/user_guide.html))
- **Open-Source Ecosystem Comparison:** [docs/COMPARISON.md](docs/COMPARISON.md)

---

## Non-Goals & Scope

- Not an automated trading bot or portfolio execution engine.
- Currently focused on **US-listed equities (incl. Form 20-F / ADRs)**; A-share / HK fundamentals are out of scope for now.
- Web UI supports **automatic browser-language detection and one-click `EN / 中文` switching**.

## Disclaimer

This software is provided for **educational and personal research purposes only**. Nothing produced by this tool, its bundled demo snapshots, or any connected AI model constitutes investment, financial, legal, or tax advice. Verify all figures against official SEC filings before making any financial decision.

## License

Licensed under the [MIT License](LICENSE).
