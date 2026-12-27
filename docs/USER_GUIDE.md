# Equity Anchor Workbench — User & Interpretation Guide

> **Note:** Looking for the interactive Chinese HTML manual with built-in SVG walkthroughs and a 6-question self-test? Start the local server and visit `http://127.0.0.1:8765/guide` (or open [docs/user_guide.html](user_guide.html) locally in a browser).

This guide explains **how to read each module** of Equity Anchor Workbench in a disciplined buy-side workflow: **Quality First → Valuation Context → Financial Verification → Post-Earnings Delta → Ecosystem Signals → Anti-Hallucination AI Synthesis**.

---

## 1. Quick Start: Offline Demo vs. Live Mode

- **Offline Demo Mode (zero API keys):** Launch the server (`uvicorn backend.main:app --port 8765`) and open `http://127.0.0.1:8765/`. Without Apify credentials, click **AAPL**, **NVDA**, or **TSM** right from the landing view to explore full sanitized snapshots (`is_demo: true`, zero external requests).
- **Language & Theme:**
  - The top bar auto-detects your browser language (`EN` / `中文`) and lets you switch at any time.
  - Theme defaults to time-based Auto (`07:00–19:00` Light / Night Dark) with manual Light/Dark override.
- **Cost-Control Refresh Buttons:**
  - **⚡ Spot Only (`refresh_mode=spot`)**: Refreshes current price only and re-anchors all spreads, yields, and upside/downside locally with **0 Apify calls**.
  - **📊 Market/Peers (`refresh_mode=market`)**: Refreshes peer multiples and Wall Street forward consensus with **0 Apify calls**.
  - **🔄 Re-run Apify (`refresh_mode=all`)**: Forces a fresh L1 SEC forensic & valuation run (normally unnecessary thanks to 7-day L1 caching + free SEC `submissions` filing-date auto-renewal).

---

## 2. Tab 1 — White-Box Quality & Forensic Accounting (Read This First)

Never jump straight to valuation on a company with broken earnings quality.

- **Transparent Score Bridge:** `5-Dimension Weighted Base → Forensic Deductions / Caps → Final Quality Score (0–100, Grade A–F)`.
  - Five dimensions: *Profitability & Moat*, *Cash Generation*, *Financial Safety*, *Shareholder Friendliness*, and *Growth Quality*.
- **Forensic Signals:**
  - **Piotroski F-Score (0–9):** 9 binary accounting strength checks (profitability, leverage/liquidity, operating efficiency). `7–9` is strong; `0–3` warrants caution.
  - **Beneish M-Score:** Earnings manipulation screen (`> -1.78` triggers a warning; always cross-check high-growth firms against FCF conversion).
  - **Altman Z''-Score:** Book-equity distress indicator (`< 1.23` distress zone; automatically marked N/A for banks/insurers).
  - **3-Tier Restatement Classification:** Distinguishes routine comparative reclassifications (*Little r*), amended filings (`10-K/A`, `10-Q/A`), and severe non-reliance filings (*Big R*, Form 8-K Item 4.02, which triggers a hard quality cap).
- **Red Flags & Cross-Sectional Percentiles:** Every triggered red flag explains the exact ratio breach, and SEC `xbrl/frames` benchmarks show where ROIC, margins, and FCF margin sit across the market.

---

## 3. Tab 2 — 7-Anchor Football Field & Applicability Advisor

A single valuation method always has blind spots. The Football Field plots up to **7 valuation anchors** (plus optional **SOTP**) on a single per-share price axis alongside the vertical **Spot Price** line:

| Anchor | What It Measures | Best Used For | Key Blind Spot |
| :--- | :--- | :--- | :--- |
| **1. Market-Implied Expectations** | Reverse DCF / Implied ROE / Implied FFO CAGR priced in today | Checking whether market optimism is realistic vs. history | Sensitive to starting base FCF in cyclical peaks/troughs |
| **2. Intrinsic Model** | SBC-deducted True Owner Earnings DCF (or RI for banks, FFO DCF for REITs) | Mature compounders with steady cash conversion | Sensitive to WACC & terminal assumptions (always inspect the dual 5×5 heatmaps) |
| **3. Zero-Growth & Asset Floor** | Greenwald EPV / BVPS / TBVPS / NCAV | Downside protection & value floor | Ignores high-ROIC reinvestment runway |
| **4. 5Y Historical Range** | Zero-lookahead P25 / Median / P75 multiples aligned to filing dates | Mean-reverting businesses | Misleading after structural regime shifts |
| **5. Peer Comps** | Sector-routed multiples (`Forward P/E`, `EV/EBITDA`, `EV/Sales`, `P/B`) | Relative valuation sanity check (editable peer list) | Blind to sector-wide bubbles (when every peer is expensive) |
| **6. Forward Consensus** | Analyst target range & forward multiples | Gauging near-term sell-side expectations | Consensus tends to lag inflection points |
| **7. Capital Efficiency & Yield** | `ROIC − WACC` spread & net shareholder yield (`Div + Buyback − SBC`) | Checking true cash return to owners | Understates early-stage reinvestors |
| **SOTP (Optional)** | User-built sum-of-the-parts minus net debt | Multi-segment conglomerates (`AMZN`, `GOOGL`, `META`, `TSLA`, etc.) | Requires manual segment assumptions |

### Reading the Right-Hand Applicability Matrix
The **Applicability Advisor** grades each anchor as **Primary**, **Secondary**, **Caution**, or **N/A** and raises explicit alerts for:
- **Multi-segment giants** (prompts you to add an SOTP breakdown),
- **Cyclical / CapEx-wave peaks** (warns that trailing FCF may overstate mid-cycle value),
- **Sector-wide bubble risk** (when Peer Comps look "cheap" even though Intrinsic DCF & Historical anchors are far below spot),
- **Structural valuation gaps** (e.g., clinical biotech needing rNPV or miners needing reserve NAV).

### Tuning Valuation Controls
- **SBC Treatment:** Defaults to *Deduct SBC (True Owner Earnings)*—treating stock-based compensation as a real economic expense. Switch to *Ignore SBC* to compare against Wall Street standard FCF.
- **CapEx Basis:** Switch between *Total CapEx (conservative)* and *Maintenance CapEx `min(CapEx, D&A)`* for heavy-CapEx AI/cloud builders.
- **Global WACC / Terminal Method / Anchor 7 Target Yield:** Override defaults at any time; L1 cache isolates custom parameter combinations by `params_hash` so default cache stays clean.

---

## 4. Tab 3 — Multi-Year Quarterly & Annual Financials

- Toggle between **Quarterly (12–24Q)** and **Annual (7Y)** views (20-F foreign issuers automatically default to Annual when quarterly XBRL is unavailable).
- Highlights **derived Q4** figures (`[Derived Q4]`) and exact SEC `filed` dates.
- Plots dual ECharts charts: Revenue & YoY Growth alongside Gross / Operating / FCF Margins.

---

## 5. Tab 4 — Post-Earnings Comparison Cards

1. Click **Fetch Latest 8-K / 6-K** to pull the official SEC earnings press release (`Ex.99.1` / `6-K`) plus 4 quarters of EPS & revenue surprises (`FMP → Finnhub → yfinance`). Results persist in SQLite and auto-load on revisit.
2. Optionally paste the earnings call transcript.
3. Choose either workflow:
   - **Zero-cost manual workflow:** Copy the anti-hallucination prompt → paste into any external AI → paste the JSON response back and save.
   - **Optional one-click local LLM:** Configure `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` in `.env` and click **Generate via Local LLM**.
4. Toggle **Cross-Quarter Compare** to inspect KPI beats/misses, guidance deltas, management quotes, and incremental improvements/regressions side by side across two quarters.

---

## 6. Tab 5 — Ecosystem Radar (Self, Suppliers, Customers, Competitors)

- Tracks the company itself plus editable upstream suppliers, downstream customers, and competitors (`default_ecosystem.json` pre-seeds major names).
- Aggregates Seeking Alpha RSS, Finnhub Company News, recent 45-day SEC earnings summaries, and FinMind Taiwan monthly revenue for semiconductor/AI chains.
- **Curation tools:**
  - **⭐ Star** important items to pin them permanently and prioritize them inside research prompts.
  - **🗑 Soft-Delete** noisy items so future syncs never resurrect them.
  - Unstarred items prune adaptively (**15 days** when count ≤ 40; **7 days** when count > 40).

---

## 7. Tab 6 — Anti-Hallucination Prompt Workshop & Audit Drawer

- Pick from 3 templates: **Deep Investment Decision**, **Short / Bear Red-Team**, and **Multi-Quarter Review**.
- Select which verified deterministic sections to bundle (quality, 7 anchors, applicability warnings, quarterly table, latest earnings card, starred ecosystem items), then copy or download `.md`.
- Paste your external AI's analysis back into the **AI Notes Archive** to build a permanent per-ticker research log.
- Click any anchor row or **🔍 Audit Trail** in the top bar to inspect exact provenance: data source, filing/as-of date, cache hit, formula, fallback chain, XBRL `tag_lineage`, and `qa_flags`.
