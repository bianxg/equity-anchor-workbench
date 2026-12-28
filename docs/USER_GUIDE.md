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

## 2. Tab 1 — 7-Anchor Football Field, Breakdown & SOTP (Default)

A single valuation method always has blind spots. The full-width Football Field plots **all 7 valuation anchors** (plus optional **SOTP**) on a single per-share price axis alongside the vertical **Spot Price** line, with applicability badges and core metrics directly beneath each Y-axis label. Click any bar or Y-axis label to open the audit drawer.

> **Live KPI `P/E` Re-Anchoring:** The top **Spot Price** KPI card displays `TTM P/E · Fwd P/E` (re-anchored locally at zero cost on **⚡ Spot Only**), and **Anchor 6** shows both `TTM EPS / TTM P/E` and `Forward EPS / Forward P/E`.

| Anchor | What It Measures | Best Used For | Key Blind Spot |
| :--- | :--- | :--- | :--- |
| **1. Market-Implied Expectations** | Reverse DCF / Implied ROE / Implied FFO CAGR priced in today (compared against **historical 3Y FCF CAGR**) | Checking whether market optimism is realistic vs. history | Sensitive to starting base FCF in cyclical peaks/troughs (always check 5Y CAGR too) |
| **2. Intrinsic Model** | SBC-deducted True Owner Earnings DCF (or RI for banks, FFO DCF for REITs; financials show `Justified P/B vs Actual P/B`) | Mature compounders with steady cash conversion | Sensitive to WACC & terminal assumptions (always inspect the dual 5×5 heatmaps) |
| **3. Zero-Growth & Asset Floor** | Greenwald EPV (`NOPAT ÷ WACC − Net Debt`) / BVPS / TBVPS / NCAV | Downside protection & strict 0%-growth floor | Ignores high-ROIC reinvestment runway |
| **4. 5Y Historical Range** | Zero-lookahead P25 / Median / P75 multiples aligned to filing dates | Mean-reverting businesses | Misleading after structural regime shifts |
| **5. Peer Comps** | Sector-routed multiples (`Forward P/E`, `EV/EBITDA`, `EV/Sales`, `P/B`) + **Forward P/E vs. Revenue Growth OLS scatter** | Relative valuation sanity check (editable peer list; points below the fit line are cheaper relative to growth) | Blind to sector-wide bubbles (when every peer is expensive) |
| **6. Forward Consensus** | Analyst target range (`≈ Fwd EPS × implied target P/E`), true `+1Y` consensus growth, & **Revisions / Positioning** card (30D/90D EPS revisions, 4-month rating trend, short interest, 6M insider net; zero new API keys via `yfinance`) | Gauging near-term sell-side expectations & momentum | Consensus tends to lag inflection points |
| **7. Capital Efficiency & Yield** | `ROIC − WACC` spread, net shareholder yield (`Div + Buyback − SBC`), & cash-yield band (`ex-SBC FCF ÷ (Rf+2%)`, implicitly allowing modest mature growth vs. Anchor 3's strict 0%) | Checking true cash return to owners | Shows **N/A** when ex-SBC FCF ≤ 0 (e.g., heavy AI CapEx cycles — check *Maint-CapEx FCF Yield* instead) |
| **SOTP (Optional)** | User-built sum-of-the-parts minus net debt | Multi-segment conglomerates (`AMZN`, `GOOGL`, `META`, `TSLA`, etc.) | Requires manual segment assumptions |
| **52-Week Range (Ref Bar)** | Dashed gray reference bar at the bottom of the Football Field | Checking where spot sits in its trailing 1Y trading range | **Market price reference only**—strictly excluded from anchor median calculations |

> **Data Integrity Guard (`impliedSharesOutstanding`):** When fetching live consensus data, the workbench cross-checks Yahoo's multi-class share count (`impliedSharesOutstanding`) against SEC diluted shares. If they diverge by more than **5%** (common on dual-class names like `GOOGL`/`META` or ADR conversions), a warning banner prompts you to verify the share count.

### Reading the Right-Hand Applicability Matrix
The **Applicability Advisor** grades each anchor as **Primary**, **Secondary**, **Caution**, or **N/A** and raises explicit alerts for:
- **Multi-segment giants** (prompts you to add an SOTP breakdown),
- **Cyclical / CapEx-wave peaks** (warns that trailing FCF may overstate mid-cycle value — when it says *"give higher weight to Anchor 6 Forward"*, that refers to your judgment weight, not a UI slider: check **Tab 1 Anchor 6** 30D/90D EPS revisions, **Tab 5 Ecosystem** customer CapEx / supply-chain monthly revenue, and **Tab 4** next-quarter guidance),
- **Sector-wide bubble risk** (when Peer Comps look "cheap" even though Intrinsic DCF & Historical anchors are far below spot),
- **Structural valuation gaps** (e.g., clinical biotech needing rNPV or miners needing reserve NAV).

### Tuning Valuation Controls
- **SBC Treatment:** Defaults to *Deduct SBC (True Owner Earnings)*—treating stock-based compensation as a real economic expense. Switch to *Ignore SBC* to compare against Wall Street standard FCF.
- **CapEx Basis:** Switch between *Total CapEx (conservative)* and *Maintenance CapEx `min(CapEx, D&A)`* for heavy-CapEx AI/cloud builders. The top **Net Shareholder Yield** KPI subtitle automatically switches to match the selected basis (`True FCF Yield`, `Std FCF Yield`, or `Maint FCF Yield (ex-SBC)`), while Tab 1 continues to show all bases side by side.
- **Global WACC / Terminal Method / Anchor 7 Target Yield:** Override defaults at any time; L1 cache isolates custom parameter combinations by `params_hash` so default cache stays clean.

### Interpreting the `EXTREME_EXPECTATIONS_DIVERGENCE` Badge (5-Year Empirical Reference)
Do **not** treat the red `EXTREME_EXPECTATIONS_DIVERGENCE` badge as an automatic sell/underperform signal. Hover the badge to inspect its **`regime_reason` attribution** — the badge can be triggered by **three very different conditions** (evaluated after `PRICED_BELOW_FLOOR` takes precedence):
1. **Expectations Gap ≥ 12.0 pp** (market-implied 5Y FCF CAGR exceeds historical 3Y CAGR by ≥ 12 percentage points);
2. **High Anchor Dispersion (`CV ≥ 0.65`)** (the three core anchors disagree sharply);
3. **Solver Censored (`−30%` / `+60%`)** (reverse DCF hits its search bound, often due to temporarily depressed FCF).

A zero-lookahead 5-year point-in-time backtest (2020-12 to 2025-12, 28 valid S&P 500 / Nasdaq-100 non-financial constituents, 490 quarterly 10-K/10-Q observations, 252-trading-day forward total return vs. `SPY` and `QQQ`) shows how differently these triggers behave:

| Trigger Bucket | `n` | vs. `SPY` Win Rate | vs. `SPY` Avg / Median Excess | vs. `QQQ` Win Rate | vs. `QQQ` Avg / Median Excess |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **All `EXTREME_EXPECTATIONS_DIVERGENCE`** | 252 | `52.4%` | `+15.34% / +2.75%` | `50.8%` | `+12.28% / +0.16%` |
| Non-`EXTREME` regimes | 238 | `47.9%` | `+2.35% / −2.08%` | `45.4%` | `−0.02% / −1.96%` |
| **Gap ≥ 12 pp only** (`CV < 0.65`, uncensored) | 109 | **`46.8%`** | `+11.51% / −1.79%` | **`44.0%`** | `+7.32% / −5.09%` |
| **`CV ≥ 0.65` only** (`gap < 12 pp`, uncensored) | 91 | `57.1%` | `+10.52% / +5.07%` | `58.2%` | `+9.25% / +6.84%` |
| **Solver censored (`+60%` bound)** | 13 | `69.2%` | `+69.05% / +15.85%` | `69.2%` | `+64.45% / +17.19%` |

- **Practical takeaway:** Always inspect *which* condition triggered the badge. On mature software/cloud (`33.3%` win rate vs. `SPY`, median `−11.69%`), transports (`UNP`), or pre-tightening/peak-multiple markets (2021: `13.3%` win rate for Gap ≥ 12 pp; 2024: `40.4%`), **Gap ≥ 12 pp** is a meaningful caution flag. On cyclical/semiconductor leaders (`70.5%` win rate, e.g., `MU`, `NVDA`, `AMD`), **high `CV` or `+60%` solver censoring** often reflects a depressed FCF base before a rebound rather than overpricing.
- **Caveats:** Reference only (not investment advice). The sample carries survivorship bias (current large-cap constituents), omits banks/insurers/REITs, excludes tickers missing standard XBRL operating-income/CapEx tags (`LLY`, `NKE`), and reflects a macro regime spanning zero-rate peaks, rate hikes, and the AI boom.

---

## 3. Tab 2 — White-Box Quality & Forensic Accounting

Never jump straight to a buy decision on a company with broken earnings quality.

- **Transparent Score Bridge:** `5-Dimension Weighted Base → Forensic Deductions / Caps → Final Quality Score (0–100, Grade A–F)`.
  - Five dimensions: *Profitability & Moat*, *Cash Generation*, *Financial Safety*, *Shareholder Friendliness*, and *Growth Quality*.
- **Forensic Signals:**
  - **Piotroski F-Score (0–9):** 9 binary accounting strength checks (profitability, leverage/liquidity, operating efficiency). `7–9` is strong; `0–3` warrants caution.
  - **Beneish M-Score:** Earnings manipulation screen (`> -1.78` triggers a warning; always cross-check high-growth firms against FCF conversion).
  - **Accrual Ratio (`(NI − CFO) / Avg Assets = ROA − Cash ROA`):** Asset-light high-ROA firms can amplify this ratio above `10%` — always pair it with FCF conversion, and watch for correlated penalties (e.g., receivables divergence + accrual ratio + M-Score firing on the same hypergrowth cash lag).
  - **Altman Z''-Score:** Book-equity distress indicator (`< 1.23` distress zone; automatically marked N/A for banks/insurers).
  - **3-Tier Restatement Classification:** Distinguishes routine comparative reclassifications (*Little r*), amended filings (`10-K/A`, `10-Q/A`), and severe non-reliance filings (*Big R*, Form 8-K Item 4.02, which triggers a hard quality cap).
- **Red Flags & Cross-Sectional Percentiles:** Every triggered red flag explains the exact ratio breach, and SEC `xbrl/frames` benchmarks show where ROIC, margins, and FCF margin sit across the market.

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
- Select which verified deterministic sections to bundle (quality, 7 anchors, applicability warnings, quarterly table, latest earnings card, starred ecosystem items), then copy, download `.md`, or click **Generate via Local LLM** (optional, when configured).
- Paste your external AI's analysis back into the **AI Notes Archive** to build a permanent per-ticker research log.
- Click any anchor row or **🔍 Audit Trail** in the top bar to inspect exact provenance: data source, filing/as-of date, cache hit, formula, fallback chain, XBRL `tag_lineage`, and `qa_flags`.
