# AI 投研副驾驶（Equity Anchor Workbench）

[English](README.md) | **简体中文**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](pyproject.toml)

> **一句话定位**：面向个人投资决策的本地化美股基本面投研工作台——把一只股票的质地排雷、七锚估值足球场图、历季财报明细、财报对比卡片与上下游生态动态浓缩到同一页面，让使用者一眼看清标的全景，告别拍脑袋决策。
>
> **最大优势（零黑盒确定性底座 + AI 零幻觉协同）**：所有质地得分、七锚价格区间与财报预期差均由官方 SEC XBRL / 8-K 与多源行情通过白盒公式确定性算出、逐项可溯源且本地分层缓存低成本运行；再将这些精确数据一键喂给 AI 做深度解读，既杜绝 AI 算错数与编造，又让“质地好不好、估值贵不贵、哪把尺子在打架”一图看穿。

基于 **Python 3.12 + FastAPI + SQLite (WAL) + 本地 ECharts** 构建，遵循「**先看质地排雷，再看七锚估值，持续跟踪财报与上下游生态**」的买方投研流程。

---

## 界面预览

### 七锚估值足球场图与适用性盲区诊断（浅色主题 · 简体中文）
![七锚估值足球场图与适用性盲区诊断](docs/screenshots/hero-zh-light.jpg)

### 五维白盒质地评分与财务排雷（F-Score / M-Score / Z''-Score）
![五维白盒质地评分与财务排雷](docs/screenshots/quality-zh-light.jpg)

<details>
<summary>查看深色主题与英文界面预览（支持按昼夜自动切换主题 + 顶栏一键 EN / 中文 切换）</summary>

![English Dark Theme Overview](docs/screenshots/hero-en-dark.jpg)

</details>

---

## 开源架构说明（Open-Core + 零 Key 离线 Demo）

本项目采用透明的 **Open-Core** 架构：

- **离线 Demo 模式（开箱即用，零 API Key、零联网）**：仓库内置 3 份脱敏离线快照——**`AAPL`**（成熟复利股）、**`NVDA`**（高成长高预期差）、**`TSM`**（外企 `20-F` / ADR / 汇率换算）——克隆启动后无需注册任何账号，点击即可完整体验质地排雷、七锚足球场图、敏感性热力图、历季财报与 Prompt 工坊（页面会显式标注 `离线演示快照` 及截止日期）。
- **实时查询任意美股（调用 Apify 云端双引擎）**：默认通过 Apify Cloud API 调用两个已公开上架的 Actor：
  - `galore_star~sec-forensic-screener`（确定性排雷与五维质量分）
  - `galore_star~sec-reverse-dcf-valuation`（Reverse DCF 与四锚估值引擎）
  - 两个 Actor ID 均可通过 `.env` 的 `APIFY_FORENSIC_ACTOR_ID` / `APIFY_VALUATION_ACTOR_ID` 自由替换。
  - 配合 L1 SQLite 7 天缓存 + **免费 SEC EDGAR `submissions` 披露日校验自动续期**，「⚡ 仅刷现价」本地重锚偏离度与收益率（**0 次 Apify 调用**），长期自用成本极低。

---

## 背景与底层逻辑：如何务实地把 AI 用在投资决策中

- **AI 的特长**：快速阅读与综合多份材料（财报新闻稿、电话会逐字稿、上下游与竞品动态）、做逻辑推演与反方挑刺、提炼预期差与边际变化、把零散事实整理成结构化投资备忘录。
- **AI 的短板**：凭记忆回答财务数字容易过期或编造（幻觉），多步财务公式与口径对齐容易出错，且目前不适合直接替代人承担真实资金盈亏与情绪风控责任。
- **本项目的分工方式**：
  1. **确定性底座负责算准**：所有质地得分、排雷红旗、七锚估值区间与季度预期差，都先由官方财报（SEC EDGAR）与多源行情通过白盒公式确定性算出、逐项可溯源。
  2. **AI 负责综合与思考**：把这些已经算准的精确数据喂给 AI，让它专心做解读、对比、证伪与红队质疑，避开“算错数、编数字”的弱点。
  3. **人负责核心决策**：当前阶段，最终的买卖判断、仓位管理、周期拐点权衡与止损纪律，依然牢牢交给人自己来决定和承担。

---

## 核心功能

### 1. 一站式全宽七锚估值足球场图与估值拆解（首屏主图 + 默认 Tab 1）
- **全锚合一 + 融合适用性诊断与点击溯源**：全宽足球场图顶部集成适用性综合评级、行业原型标签及行业同步高估/缺失专用锚预警（缺 SOTP 支持一键跳转）；图内统一呈现 **锚 1（现价锚定的市场隐含预期）至锚 7**，每个左侧锚点自带完整适用性徽章（主参考 / 辅助参考 / 谨慎/易失真）与下方适用性解释，条带右侧直接标注 `低位 – 中枢 – 高位 (±较现价)`，点击任意左侧锚点名称或图形即可打开零黑盒溯源抽屉核验公式、原始输入与适用性原因。
- **锚 1（市场隐含预期）**：Reverse DCF / Implied ROE / Implied FFO CAGR，揭示市场当前在赌什么增速。
- **锚 2（内在价值模型）**：扣减 SBC 的 True Owner Earnings DCF（金融股附 **Justified P/B vs 实际 P/B** / REIT FFO），附 SBC 估值折价对比与双 5×5 敏感性热力图（`WACC × 永续 g` 与 `WACC × Exit EV/FCF`）。
- **锚 3（零增长与资产底线）**：Greenwald EPV / BVPS / TBVPS / NCAV。
- **锚 4（自身 5Y 零前视历史分位）**：按财报披露日对齐复权股价的 5Y P25 / 中位 / P75 区间。
- **锚 5（横向同行可比锚）**：按行业路由选取 `Forward P/E`、`EV/EBITDA`、`EV/Sales` 或 `P/B`，支持页面在线编辑同行并即时重算，附 **Forward P/E vs 营收增速 OLS 回归散点图**。
- **锚 6（前瞻一致预期锚）**：华尔街分析师目标价区间、真正的前瞻 `+1Y` 一致预期增速，及 **预期修正与仓位情绪卡片**（近 30/90 天 EPS 修正、近 4 月评级趋势、空头占比与近 6 月内部人净变动）。
- **锚 7（资本效率与真实股东回报锚）**：`ROIC − WACC` 价差、`股息率 + 回购率 − SBC 稀释拖累 = 净股东回报率`（顶部 KPI 卡片 `FCF Yield` 随 `CapEx 口径` / `SBC 口径` 动态联动显示对应标签与数值）。
- **补充 SOTP（可选）与 52 周交易区间参考条**：内置多业务分部估值编辑器，扣减净债务后实时叠加至足球场图；图底部另附浅灰虚框 **52 周交易区间**（仅作股价位置参考，不计入锚点中枢），并自动校验全类别股本 `impliedSharesOutstanding` 与 SEC 稀释股数差异（超 **5%** 触发提示）。

### 2. 白盒质地评估与财务排雷（顶部 KPI 常驻 + Tab 2 深度拆解）
- 顶部核心 KPI 栏常驻展示白盒质地总分、评级、F-Score、M-Score 与红旗否决数；Tab 2 完整呈现 `原始五维加权总分 → 排雷扣减/封顶项 → 最终质量分`，每个维度同时显示百分制原始分、加权贡献分及底层财务指标（ROIC、营业利润率、FCF 转化率、净债/FCF、SBC 占比、3Y 增速等）。
- Piotroski F-Score 9 项信号灯、Beneish M-Score、Altman Z''-Score、三层财报重述分级、全部 10 类已触发红旗警示均已中文化展示（悬停与审计抽屉保留原始英文便于核验），并附 SEC `xbrl/frames` 全市场横向百分位。

### 3. 近几年季度 / 年度精确财报明细
- 整合近 12–24 个季度及 7 年的 SEC EDGAR XBRL 标准化报表，支持单季/年度切换，自动计算营收与营业利润 YoY、毛利率、营业利润率、FCF 利润率与扣 SBC 真实 FCF，清晰标注 `[推算Q4]` 与实际 `filed` 披露日。

### 4. 财报后防幻觉对比卡片
- 按 CIK 自动拉取任意美股 SEC `8-K Item 2.02 (Ex.99.1)` 或外企 `6-K` 财报新闻稿正文，并走 `FMP -> Finnhub -> yfinance` 降级链补齐近 4 季 **EPS + 营收实际/一致预期/Surprise %**。
- 支持「一键复制防幻觉 Prompt + 手工粘贴外部 AI 输出回填」，也支持可选「✨ 本机 LLM 一键生成」（`OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`），并支持**跨两季并排对比**。

### 5. 标的自身及上下游 / 竞品生态雷达
- 聚合 Seeking Alpha RSS（优先）+ Finnhub Company News + 关联公司近 45 天 SEC 财报摘要 + 半导体/AI 链 FinMind 台链月度营收；新增英文标题增量中文化。
- 支持 **⭐ 标记重点**（置顶、永久保留、Prompt 优先纳入）、**🗑 软删除防重抓复活** 与自适应清理（≤40 条保留 15 天，>40 条收紧至 7 天）。

### 6. 防幻觉 Prompt 拼装工坊 & 零黑盒审计抽屉
- 内置「深度投资决策」「做空/排雷质疑者」「多季度财报复盘」3 套模板，一键复制或下载 `.md` 粘贴给任意外部 AI，并支持回填归档。
- 本地打包 `echarts.min.js`（零 CDN 依赖），默认按时间自动切换浅色（07:00–19:00）/ 深色（夜间）并支持手动切换。

---

## 快速启动

```bash
# 1. 创建 Python 3.12+ 虚拟环境并安装依赖（推荐使用 uv）
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"

# 2. （可选）复制环境变量模板
cp .env.example .env

# 3. 运行全套自动化测试（Mock 零费用、零联网）
.venv/bin/pytest -v tests/

# 4. 启动本地 Web 服务
.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8765 --reload
```

浏览器打开 `http://127.0.0.1:8765/` 即可使用。未配置 Apify 凭证时，首屏可直接点击 **AAPL / NVDA / TSM** 体验离线演示快照。

### 启用任意美股实时查询

- **Apify 鉴权**：执行 `apify login`（自动读取 `~/.apify/auth.json`），或在 `.env` 中配置 `APIFY_TOKEN`。
- **补充行情源（可选）**：`FMP_API_KEY`（推荐）、`FINNHUB_API_KEY`；未配置时自动降级至 `yfinance`。
- **本机 LLM（可选）**：`OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL`；不配置完全不影响手工复制 Prompt 模式。

### 可选：定时同步观察池生态动态（`crontab`）

```bash
# 手动测试单标的或全部观察池同步
.venv/bin/python scripts/sync_ecosystem.py --tickers NVDA,AAPL
.venv/bin/python scripts/sync_ecosystem.py --all-watchlist

# 写入 crontab -e（每日 08:00 与 22:00 自动增量同步）
0 8,22 * * * cd /path/to/equity-anchor-workbench && .venv/bin/python scripts/sync_ecosystem.py --all-watchlist >> data/sync_ecosystem.log 2>&1
```

---

## 与其他开源投研项目的区别

| 阵营 | 代表项目 | 更适合的场景 |
| :--- | :--- | :--- |
| **金融数据底座与解析库** | `OpenBB`、`edgartools` | 自己搭全球多资产数据管线、写 Notebook 或做底层财报解析 SDK |
| **多 Agent AI 框架** | `TradingAgents`、`ai-hedge-fund`、`dexter`、`ValueCell` | 探索多角色 LLM 辩论、大师人设推演或模拟交易实验 |
| **多市场 AI 决策仪表盘** | `daily_stock_analysis`、`Vibe-Research` | 同时覆盖 A 股/港股/美股的每日复盘推送与综合消息面看板 |
| **买方 Skill 与 SEC 脚本** | `equity-research-skill`、`edgar_analytics`、`sellside-research-engine` | 命令行排雷库、轻量对话 Skill 或独立 DCF 脚本 |
| **Equity Anchor Workbench** | *本项目* | **一站式本地美股基本面工作台**：确定性排雷、七锚足球场图+适用诊断、8-K/6-K 财报对比卡、供应链雷达，以及零 LLM Key 可用的防幻觉 Prompt 工坊 |

完整能力矩阵与“什么场景不建议选本项目”见 [docs/COMPARISON_ZH.md](docs/COMPARISON_ZH.md)。

---

## 使用文档

- **交互式中文用户指南**：启动服务后浏览器访问 `http://127.0.0.1:8765/guide`（源文件：[docs/user_guide.html](docs/user_guide.html)）
- **English User Guide**：[docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **GitHub 同类项目全景对比**：[docs/COMPARISON_ZH.md](docs/COMPARISON_ZH.md)

---

## 边界说明（Non-Goals）与免责声明

- 本项目**不是**自动交易机器人，也不提供任何实盘下单功能。
- 当前专注于**美股上市公司（含 20-F / ADR）**，暂不覆盖 A 股/港股基本面引擎。
- Web 界面支持**按浏览器语言自动识别**与顶栏 **`EN / 中文` 一键切换**。
- **免责声明**：本工具及内置离线演示快照仅供学习研究与个人投研辅助，不构成任何投资、财务、法律或税务建议；请以 SEC 官方财报为准并自行承担决策风险。

## 许可证

基于 [MIT License](LICENSE) 开源。
