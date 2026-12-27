# GitHub 同类开源投研项目全景对比

[English](COMPARISON.md) | **简体中文**

开源金融投研与 AI 选股生态发展非常迅速，不同项目面向的决策场景差异很大。本文客观梳理 **Equity Anchor Workbench 与主流开源同类项目的定位差异，以及不同需求下该如何选择**。

---

## 按产品阵营横向对比

| 阵营 | 代表项目 | 核心聚焦 | 什么时候更适合选它们 | 什么时候更适合选本项目 |
| :--- | :--- | :--- | :--- | :--- |
| **金融数据底座与解析库** | `OpenBB-finance/OpenBB`、`dgunning/edgartools` | 全球多资产数据聚合、SEC 财报解析 SDK、MCP/Copilot 连接层 | 你想把它们当“底座/零件库”，自己写 Notebook、量化脚本或搭建全球多资产管线 | 你想要一个**开箱即用的单页工作台**，直接内建白盒排雷、七锚足球场图与完整买方跟踪闭环 |
| **多 Agent AI 交易 / 投研框架** | `TauricResearch/TradingAgents`、`virattt/ai-hedge-fund`、`virattt/dexter`、`ValueCell-ai/valuecell` | 多角色 LLM 协作（多空辩论、大师人设模拟、自主研究报告、模拟交易） | 你想探索自主多 Agent 推演、多空辩论流程或全自动 LLM 研报生成 | 你坚持**确定性底座先算准**（杜绝 AI 算错数与编数字）、逐项公式可溯源，且希望**不花一分钱 LLM 费用**也能完整使用 |
| **多市场 AI 决策仪表盘** | `ZhuLinsen/daily_stock_analysis`、`simonlin1212/Vibe-Research` | 覆盖 A 股/港股/美股的每日复盘、消息面聚合、决策仪表盘与 AI 编程助手集成 | 你同时跟踪 A 股、港股与美股，需要每日自动推送复盘摘要或技术/消息面信号 | 你深度聚焦**美股基本面研究（10-K/10-Q/20-F）**，需要财务排雷、扣 SBC 的真实 DCF、历史零前视分位与财报预期差复盘 |
| **买方研究 Skill 与垂直 SEC 估值脚本** | `rollingSirius/equity-research-skill`、`zoharbabin/edgar_analytics`、`DogInfantry/sellside-research-engine`、`malavism/equity_valuation_ai` | 面向 Claude/GPT 的买方研究 Skill、Python 排雷打分库（F/M/Z）或独立 DCF / Reverse DCF 管线 | 你偏好命令行/Notebook 调用，或只需轻量 Prompt Skill 配合对话工具 | 你希望把**质地排雷 → 七锚估值 → 适用诊断 → 8-K/6-K 财报对比卡 → 上下游雷达 → Prompt 归档**整合在同一套低成本本地 SQLite 缓存工作台里 |

---

## 核心能力矩阵

| 能力维度 | Equity Anchor Workbench | OpenBB | TradingAgents / ai-hedge-fund | daily_stock_analysis | Vibe-Research | equity-research-skill | edgar_analytics / sellside-research-engine |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **设计哲学** | 确定性算准 → AI 综合 → 人决策 | 通用金融数据底座 | 多 Agent 辩论 / 人设模拟 | 每日 AI 决策仪表盘 | 多市场数据 + AI 工作台 | 机构买方研究 Skill | Python SEC 排雷 / 估值脚本 |
| **市场覆盖** | 美股（含 20-F/ADR）+ 台链月营 | 全球多资产 | 美股为主 | A / 港 / 美多市场 | A / 港 / 美多市场 | 美股 / 通用 | 美股（SEC EDGAR） |
| **白盒财务排雷（F/M/Z + 三层重述）** | 完整得分拆解 + 审计抽屉 | 需自建 | — | 较弱 | 基础检查 | Skill 规则清单 | F/M/Z 库或基础风控 |
| **七锚足球场估值 + Reverse DCF** | 交互式 ECharts + SBC 折价 + 双热力图 + SOTP | 需自建 | — | — | 常规估值 | Python DCF/EPV 脚本 | DCF / Reverse DCF（sellside 含足球场图） |
| **估值锚适用性与盲区诊断** | 自动诊断矩阵（周期/巨头/医药/行业泡沫） | — | — | — | — | 文档规则 | 按 SIC 抑制不适用模型（`edgar_analytics`） |
| **财报后 8-K/6-K 对比卡片** | 自动抓 Ex.99.1/6-K + 预期差降级链 + 跨季对照 | 需自建 | — | 新闻摘要 | 财报汇总 | 需人工喂材料 | — |
| **上下游 / 竞品生态雷达** | SA RSS + Finnhub + SEC + FinMind 台链 + 标星/软删/裁剪 | — | 情绪面 | 个股新闻 | 产业资讯 | — | — |
| **零 LLM Key 可完整使用** | 支持（手工防幻觉 Prompt 复制 + 存档） | 支持 | 不支持（强依赖 LLM） | 不支持（强依赖 LLM） | 部分支持 | 需宿主 AI | 支持 |
| **零黑盒公式溯源（Provenance）** | 逐锚数据源、截止日、公式、降级链、缓存命中 | 数据源级 | 黑盒推理 | — | — | 引用口径 | 部分支持 |
| **零 Key 离线 Demo 体验** | 内置 `AAPL` / `NVDA` / `TSM` 脱敏快照 | 示例数据 | — | — | — | 示范研报 | — |
| **底层数据依赖模型** | Open-Core：内置离线 Demo；实时查任意美股走 Apify Actor（`.env` 可替换） | 模块化数据插件 | LLM + 行情 Key | LLM + 行情 Key | 数据端点 + LLM | 宿主 Agent | 直连 SEC EDGAR + yfinance/FRED |

---

## 什么情况下**不建议**选本项目？

我们刻意保持聚焦，如果你符合以下场景，其他开源项目会更合适：

- **主要研究 A 股或港股基本面**：建议优先看 `ZhuLinsen/daily_stock_analysis` 或 `simonlin1212/Vibe-Research`。
- **想要多 Agent 自动生成买卖信号或策略回测**：建议看 `TauricResearch/TradingAgents` 或 `virattt/ai-hedge-fund`。
- **需要可编程的 Python 金融数据底座/解析库**：建议看 `OpenBB`、`dgunning/edgartools` 或 `zoharbabin/edgar_analytics`。
- **要求实时查任意美股时 100% 本地自解析 XBRL、零云端 Actor 依赖**：建议参考 `dgunning/edgartools` 或 `zoharbabin/edgar_analytics`（本项目走 Open-Core 架构：开箱提供离线 Demo，实时任意标的通过可配置的云端 Apify Actor 处理复杂的 XBRL / 20-F / ADR 边缘案例）。
