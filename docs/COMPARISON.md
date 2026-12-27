# Comparison with Open-Source Equity Research Projects

**English** | [简体中文](COMPARISON_ZH.md)

The open-source equity research and financial AI ecosystem has grown rapidly. Rather than claiming one tool fits every workflow, this page maps out **how Equity Anchor Workbench differs from major open-source alternatives—and when you should choose another tool instead**.

---

## High-Level Positioning by Archetype

| Category | Representative Projects | Primary Focus | When to Choose Them | When to Choose Equity Anchor Workbench |
| :--- | :--- | :--- | :--- | :--- |
| **Financial Data Platforms & Parsers** | `OpenBB-finance/OpenBB`, `dgunning/edgartools` | Programmatic multi-asset data aggregation, SEC filing parsing SDKs, MCP/Copilot connectors | You want a broad Python/API infrastructure layer to build custom notebooks, dashboards, or global multi-asset pipelines | You want a ready-to-use, opinionated single-page workbench with pre-built forensic scores, 7-anchor Football Field charts, and workflows out of the box |
| **Multi-Agent AI Trading & Research Frameworks** | `TauricResearch/TradingAgents`, `virattt/ai-hedge-fund`, `virattt/dexter`, `ValueCell-ai/valuecell` | Autonomous LLM agent teams (bull/bear debate, persona simulation, automated research reports, simulated trading) | You want to experiment with autonomous multi-agent reasoning, debate pipelines, or end-to-end LLM research automation | You want **deterministic math first** (zero LLM hallucination on financials/multiples), full formula provenance, and zero required LLM API spend |
| **Multi-Market AI Stock Dashboards** | `ZhuLinsen/daily_stock_analysis`, `simonlin1212/Vibe-Research` | Broad US/CN/HK market coverage, daily decision dashboards, market recaps, and AI assistant integration | You trade across A-shares, Hong Kong, and US stocks and want daily automated digests or technical/news signals | You focus deeply on **US fundamental investing (10-K/10-Q/20-F)** with forensic accounting checks, SBC-adjusted DCF, and earnings-vs-consensus tracking |
| **Buy-Side Research Skills & Niche SEC Valuation Tools** | `rollingSirius/equity-research-skill`, `zoharbabin/edgar_analytics`, `DogInfantry/sellside-research-engine`, `malavism/equity_valuation_ai` | Prompt-based research skills, Python forensic scoring libraries (F/M/Z scores), or standalone DCF/Reverse-DCF scripts | You prefer CLI/Jupyter libraries or lightweight agent skill packs without running a persistent web workbench | You want an integrated **closed-loop web UI** combining forensic screening, 7-anchor Football Field, applicability warnings, 8-K/6-K earnings cards, and supply-chain radar with SQLite caching |

---

## Feature-by-Feature Capability Matrix

| Capability | Equity Anchor Workbench | OpenBB | TradingAgents / ai-hedge-fund | daily_stock_analysis | Vibe-Research | equity-research-skill | edgar_analytics / sellside-research-engine |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Design Philosophy** | Deterministic core → AI synthesis → Human decision | Data infrastructure ("Connect once") | Multi-agent debate / persona simulation | Daily AI decision dashboard | Multi-market data + AI workbench | Institutional buy-side agent skill | Python SEC forensic / valuation pipeline |
| **Market Coverage** | US equities (incl. 20-F / ADR) + TW supply-chain monthly rev | Global multi-asset | US equities (primary) | US / CN (A-share) / HK | US / CN (A-share) / HK | US / general | US equities (SEC EDGAR) |
| **Forensic Quality & Red Flags (F/M/Z + Restatement Tiers)** | Full white-box score bridge + audit drawer | Build-your-own | — | Limited | Basic checks | Rule-based skill checklist | F/M/Z libraries or basic screening |
| **7-Anchor Football Field & Reverse DCF** | Interactive ECharts + SBC haircut + dual heatmaps + SOTP | Build-your-own | — | — | Standard multiples | Python DCF/EPV scripts | DCF / Reverse DCF (+ Football Field in sellside) |
| **Anchor Applicability & Blind-Spot Advisor** | Automatic matrix (cyclicals, multi-segment, biotech, sector bubbles) | — | — | — | — | Markdown guidelines | SIC-based suppression (`edgar_analytics`) |
| **Post-Earnings 8-K/6-K Comparison Cards** | Auto Ex.99.1/6-K fetch + surprise chain + cross-quarter diff | Build-your-own | — | News summaries | Earnings summaries | Manual input | — |
| **Supply-Chain & Competitor Ecosystem Radar** | SA RSS + Finnhub + SEC + FinMind TW + star/soft-delete/pruning | — | Sentiment feeds | Stock news | Industry feeds | — | — |
| **Works Without Any LLM API Key** | Yes (manual anti-hallucination prompt copy + archive) | Yes | No (LLM-driven) | No (LLM-driven) | Partial | Needs host LLM | Yes |
| **Zero-Black-Box Formula Provenance** | Per-anchor source, as-of date, formula, fallback chain, cache hit | Source-level | Black-box LLM reasoning | — | — | Citation rules | Partial |
| **Offline Demo Mode (Zero Keys)** | Bundled `AAPL`, `NVDA`, `TSM` snapshots | Sample datasets | — | — | — | Example reports | — |
| **Backend Dependency Model** | Open-Core: offline demos built-in; live US tickers use Apify Actors (swappable via `.env`) | Modular data providers | LLM + market API keys | LLM + market API keys | Data endpoints + LLM | Host AI agent | Direct SEC EDGAR + yfinance/FRED |

---

## When NOT to Use Equity Anchor Workbench

We intentionally keep the scope focused. Consider another project if:

- **You need A-share or Hong Kong fundamental modeling**: `ZhuLinsen/daily_stock_analysis` or `simonlin1212/Vibe-Research` cover CN/HK markets natively.
- **You want fully autonomous multi-agent trading signals or backtesting**: `TauricResearch/TradingAgents` or `virattt/ai-hedge-fund` are built specifically for multi-agent trading workflows.
- **You want a headless Python library for institutional data engineering**: `OpenBB` or `dgunning/edgartools` / `zoharbabin/edgar_analytics` are better fits as composable libraries.
- **You require 100% self-hosted SEC XBRL extraction with zero cloud Actor dependency for arbitrary live tickers**: `dgunning/edgartools` or `zoharbabin/edgar_analytics` parse EDGAR locally in Python (whereas Equity Anchor Workbench uses an Open-Core model with bundled offline demos plus configurable cloud Apify Actors for live SEC normalization).
