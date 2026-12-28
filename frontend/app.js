/* Equity Anchor Workbench — Single-Page Interactive Frontend */

const DEFAULT_QUICK_TICKERS = ["AAPL", "NVDA", "MSFT", "AMZN", "JPM", "O", "TSM"];
const THEME_STORAGE_KEY = "eaw_theme_pref";

const state = {
  ticker: "AAPL",
  data: null,
  watchlist: [],
  finMode: "Q",
  sensMode: "primary",
  themePref: localStorage.getItem(THEME_STORAGE_KEY) || "auto", // auto | light | dark
  resolvedTheme: "dark",
  apifyConfigured: false,
  demoMode: false,
  demoTickers: [],
  llmConfigured: false,
  llmModel: "",
  earningsDraft: null,
  earningsTranscript: null,
  transcriptFetching: false,
  transcriptTimer: null,
  earningsLlmGenerating: false,
  earningsLlmTimer: null,
  promptLlmGenerating: false,
  promptLlmTimer: null,
  globalLoadingTimer: null,
  ecoSyncing: false,
  earningsCards: [],
  aiNotes: [],
  noteRawIds: new Set(),
  compareMode: false,
  ecosystem: null,
  stockReqSeq: 0,
  stockAbortCtrl: null,
  charts: {
    football: null,
    finRev: null,
    finMargin: null,
    peerGrowth: null,
    recTrend: null,
  },
};

const $ = (id) => document.getElementById(id);
const I18N = window.EAW_I18N || {
  getLang: () => "zh",
  setLang: () => "zh",
  isEn: () => false,
  L: (zh) => zh,
  applyDomI18n: () => {},
  MAPS_EN: {},
};
const L = (zh, en) => I18N.L(zh, en);
const isEn = () => I18N.isEn();
const mapLbl = (enKey, zhMap, code) => {
  if (isEn()) return (I18N.MAPS_EN[enKey] && I18N.MAPS_EN[enKey][code]) || code;
  return zhMap[code] || code;
};

// ---------------------------------------------------------------------------
// Chinese Localization Maps (Forensic Red Flags, Dimensions, Signals, Regimes)
// ---------------------------------------------------------------------------

const SEVERITY_ZH = {
  CRITICAL: "严重",
  HIGH: "高风险",
  WARNING: "警示",
  INFO: "提示",
};

const DIM_LABEL_ZH = {
  profitability_moat: "盈利能力与护城河",
  cash_generation: "现金流创造力",
  financial_safety: "财务安全垫",
  shareholder_friendliness: "股东友好度",
  growth_quality: "成长质量",
};

const PEER_BENCH_ZH = {
  roic_pct: "投入资本回报率 (ROIC)",
  gross_margin_pct: "毛利率",
  operating_margin_pct: "营业利润率",
  fcf_margin_pct: "自由现金流利润率",
};

const PIOTROSKI_ZH = {
  F_ROA: "正 ROA",
  F_CFO: "正经营现金流",
  F_DELTA_ROA: "ROA 提升",
  F_ACCRUAL: "现金流优于净利",
  F_DELTA_LEVER: "杠杆率下降",
  F_DELTA_LIQUID: "流动比率提升",
  F_EQ_OFFER: "未增发稀释",
  F_DELTA_MARGIN: "毛利率提升",
  F_DELTA_TURN: "资产周转提升",
};

const RESTATEMENT_ZH = {
  NONE: "无重述异常",
  COMPARATIVE_RECLASSIFICATION: "常规比较口径重分类 (Little r)",
  AMENDED_FILING_REVISION: "财报更正申报 (10-K/A · 10-Q/A)",
  BIG_R_RESTATEMENT: "重大财报重述 (8-K 4.02)",
};

const RISK_ZH = {
  LOW_RISK: "低风险",
  CAUTION: "需留意",
  HIGH_RISK: "高风险",
  SAFE: "安全区",
  GREY: "灰色区",
  DISTRESS: "困境区",
  NOT_APPLICABLE: "不适用",
  INSUFFICIENT_DATA: "数据不足",
};

const REGIME_ZH = {
  PRICED_BELOW_FLOOR: "低于零增长底线",
  CONSERVATIVE_EXPECTATIONS: "隐含预期偏保守",
  FAIR_VALUE_RANGE: "处于合理估值区间",
  GROWTH_PREMIUM_PRICED_IN: "已计入成长溢价",
  ROE_PREMIUM_PRICED_IN: "已计入高 ROE 溢价",
  EXTREME_EXPECTATIONS_DIVERGENCE: "预期与多锚极度分歧",
  INCOMPLETE_ANCHORS: "锚点数据不完整",
};

const PROFILE_ZH = {
  profitable_compounder: "盈利复利型",
  cyclical_or_volatile: "强周期/波动型",
  growth_pre_profit: "未盈利高成长",
  distressed_negative_equity: "困境/负净资产",
  financial_bank_insurer: "银行/保险金融",
  utility: "公用事业",
  reit: "REITs",
  reit_phase2: "REITs",
  foreign_20f_phase2: "外企 20-F",
  unknown: "未分类",
};

const METHOD_ZH = {
  dcf: "自由现金流 DCF",
  revenue_dcf: "营收折现 DCF",
  residual_income: "剩余收益 RI",
  ffo_dcf: "FFO 折现",
  diagnostic_only: "仅资产底线诊断",
  skipped: "未建模",
};

const APPLICABILITY_ZH = {
  primary: "主参考",
  secondary: "辅助参考",
  caution: "谨慎/易失真",
  not_applicable: "不适用",
};

const REC_KEY_ZH = {
  strong_buy: "强力买入",
  buy: "买入",
  hold: "持有",
  underperform: "跑输大盘",
  sell: "卖出",
};

const CACHE_LAYER_ZH = {
  L1_FUNDAMENTAL: "L1 财报底稿层",
  L2_MARKET_DAILY: "L2 日级市场/同行层",
  L2_SPOT: "L2 实时现价层",
  DEMO_SNAPSHOT: "离线演示快照",
  USER_MANUAL: "用户手工模型",
  DERIVED: "本地实时派生",
};

const RED_FLAG_TITLE_ZH = {
  AR_REVENUE_DIVERGENCE: "应收账款增速显著快于营收",
  INVENTORY_REVENUE_DIVERGENCE: "存货增速显著快于营收",
  NEGATIVE_CFO_DESPITE_PROFIT: "账面盈利但经营现金流为负",
  LOW_FCF_CONVERSION: "自由现金流对净利润转化率偏低",
  HIGH_ACCRUAL_RATIO: "会计应计项占比偏高",
  HEAVY_SBC_DILUTION: "股权激励 (SBC) 负担与股本稀释偏重",
  HIGH_BENEISH_M_SCORE: "Beneish M-Score 触发盈余操纵高风险警示",
  ALTMAN_DISTRESS_ZONE: "Altman Z''-Score 处于财务困境区间",
  BIG_R_RESTATEMENT: "重大财报重述（8-K Item 4.02 不可依赖声明）",
  AMENDED_FILING_REVISION: "财报更正申报伴随实质性数据修订",
};

function localizeRedFlagDetail(rf) {
  const code = rf.code || "";
  const raw = String(rf.detail || "");
  let m;

  if (code === "AR_REVENUE_DIVERGENCE") {
    m = raw.match(/grew\s+([-\d.]+)%\s+YoY\s+vs\s+revenue\s+growth\s+([-\d.]+)%/i);
    if (m) {
      return `应收账款同比增速 ${m[1]}%，显著高于营收增速 ${m[2]}%（可能存在放宽信用赊销或回款变慢风险）。`;
    }
    return `应收账款增速持续显著高于营收增速，需核查回款质量与信用政策变化。`;
  }
  if (code === "INVENTORY_REVENUE_DIVERGENCE") {
    m = raw.match(/grew\s+([-\d.]+)%\s+YoY\s+vs\s+revenue\s+growth\s+([-\d.]+)%/i);
    if (m) {
      return `存货同比增速 ${m[1]}%，显著高于营收增速 ${m[2]}%（需警惕积压减值或需求放缓）。`;
    }
    return `存货增速持续显著高于营收增速，需排查主动备货还是去库受阻。`;
  }
  if (code === "NEGATIVE_CFO_DESPITE_PROFIT") {
    m = raw.match(/Net Income is\s+([-\d,.]+)\s+while Operating Cash Flow is\s+([-\d,.]+)/i);
    if (m) {
      return `近 12 个月净利润为 ${m[1]}，但经营现金流为负 (${m[2]})，盈利缺乏真实现金支撑。`;
    }
    return `账面录得正净利润，但经营活动现金流为负，盈利含金量存疑。`;
  }
  if (code === "LOW_FCF_CONVERSION") {
    m = raw.match(/conversion is\s+([-\d.]+)%/i);
    const valStr = m ? `${m[1]}%` : (rf.metric_value != null ? `${Number(rf.metric_value).toFixed(1)}%` : "偏低");
    return `近 12 个月自由现金流/净利润转化率仅 ${valStr}（低于健康阈值），需核查高资本开支或营运资本占用。`;
  }
  if (code === "HIGH_ACCRUAL_RATIO") {
    m = raw.match(/is\s+([-\d.]+)%/i);
    const valStr = m ? `${m[1]}%` : (rf.metric_value != null ? `${(Number(rf.metric_value) * 100).toFixed(1)}%` : "偏高");
    return `应计比率 (净利润 − 经营现金流) / 平均总资产为 ${valStr}（高于 10% 警戒线），利润中非现金应计成分偏高。`;
  }
  if (code === "HEAVY_SBC_DILUTION") {
    m = raw.match(/CAGR is\s+\+?([-\d.]+)%\/yr/i);
    const cagrStr = m ? `+${m[1]}%/年` : "偏高";
    const sbcMatch = raw.match(/SBC\/FCF[^0-9-]*([-\d.]+)%/i);
    const sbcExtra = sbcMatch ? `，且 SBC 占 FCF 高达 ${sbcMatch[1]}%` : "";
    return `近 3 年稀释股本年化扩张 ${cagrStr}${sbcExtra}，股东权益面临持续稀释压力。`;
  }
  if (code === "HIGH_BENEISH_M_SCORE") {
    const valStr = rf.metric_value != null ? Number(rf.metric_value).toFixed(2) : "高于阈值";
    return `Beneish M-Score 读数为 ${valStr}（超过 -1.78 警戒阈值），提示财务指标组合存在盈余管理或激进确认风险（高成长公司需结合现金流转化率复核）。`;
  }
  if (code === "ALTMAN_DISTRESS_ZONE") {
    const valStr = rf.metric_value != null ? Number(rf.metric_value).toFixed(2) : "偏低";
    return `账面净资产口径 Altman Z''-Score 为 ${valStr}（低于 1.23 困境线），提示资产负债表杠杆偏高或偿债缓冲偏薄。`;
  }
  if (code === "BIG_R_RESTATEMENT") {
    const cnt = rf.metric_value != null ? Math.round(Number(rf.metric_value)) : "多";
    return `近 5 年检测到 ${cnt} 次 Form 8-K Item 4.02（既往财报不可依赖声明），属于重大财务重述红线，质量分已被强制封顶。`;
  }
  if (code === "AMENDED_FILING_REVISION") {
    m = raw.match(/Detected\s+(\d+)\s+amended.*?accompanied by\s+(\d+)/i);
    if (m) {
      return `检测到 ${m[1]} 份更正申报文件 (10-K/A 或 10-Q/A)，并伴随 ${m[2]} 项历史对比数据实质性修订（未触发 8-K Item 4.02）。`;
    }
    return `检测到 10-K/A 或 10-Q/A 财报更正申报并伴随历史数值修订，建议核查修订原因。`;
  }
  return raw;
}

function localizeRedFlag(rf) {
  if (isEn()) {
    return {
      severityZh: mapLbl("SEVERITY", SEVERITY_ZH, rf.severity || "WARNING"),
      titleZh: rf.title || rf.code || "Red Flag",
      detailZh: rf.detail || "",
      rawDetail: rf.detail || "",
    };
  }
  return {
    severityZh: SEVERITY_ZH[rf.severity] || rf.severity || "警示",
    titleZh: RED_FLAG_TITLE_ZH[rf.code] || rf.title || rf.code,
    detailZh: localizeRedFlagDetail(rf),
    rawDetail: rf.detail || "",
  };
}

// ---------------------------------------------------------------------------
// Theme Management (Time-based Auto + Manual Toggle)
// ---------------------------------------------------------------------------

function resolveTheme(pref) {
  if (pref === "light" || pref === "dark") return pref;
  const hr = new Date().getHours();
  return hr >= 7 && hr < 19 ? "light" : "dark";
}

function getChartTheme() {
  const light = state.resolvedTheme === "light";
  return {
    text: light ? "#0f172a" : "#e2e8f0",
    muted: light ? "#475569" : "#94a3b8",
    axisLine: light ? "rgba(15,23,42,0.22)" : "rgba(148,163,184,0.28)",
    splitLine: light ? "rgba(15,23,42,0.09)" : "rgba(148,163,184,0.12)",
    tooltipBg: light ? "#ffffff" : "#0f172a",
    tooltipBorder: light ? "rgba(2,132,199,0.45)" : "rgba(56,189,248,0.45)",
    tooltipText: light ? "#0f172a" : "#f1f5f9",
    primary: light ? "#0284c7" : "#38bdf8",
    secondary: light ? "#6366f1" : "#818cf8",
    caution: light ? "#d97706" : "#fbbf24",
    na: light ? "#94a3b8" : "#475569",
    emerald: light ? "#059669" : "#34d399",
    spot: light ? "#e11d48" : "#fb7185",
    spotText: "#ffffff",
    diamondStroke: light ? "#ffffff" : "#04121f",
  };
}

function applyTheme(pref, rerenderCharts = true) {
  state.themePref = pref;
  localStorage.setItem(THEME_STORAGE_KEY, pref);
  state.resolvedTheme = resolveTheme(pref);
  document.documentElement.setAttribute("data-theme", state.resolvedTheme);

  const btn = $("btnThemeToggle");
  if (btn) {
    if (pref === "auto") {
      btn.textContent =
        state.resolvedTheme === "light"
          ? L("🌓 主题: 自动(浅)", "🌓 Theme: Auto (Light)")
          : L("🌓 主题: 自动(深)", "🌓 Theme: Auto (Dark)");
    } else if (pref === "light") {
      btn.textContent = L("☀ 主题: 浅色", "☀ Theme: Light");
    } else {
      btn.textContent = L("🌙 主题: 深色", "🌙 Theme: Dark");
    }
  }

  if (rerenderCharts && state.data) {
    renderFootballField(state.data);
    renderCapitalAndConsensus(state.data);
    renderPeers(state.data);
    renderFinancials(state.data);
  }
}

function cycleTheme() {
  const order = ["auto", "light", "dark"];
  const idx = order.indexOf(state.themePref);
  const next = order[(idx + 1) % order.length];
  applyTheme(next, true);
}

// ---------------------------------------------------------------------------
// Formatting Helpers
// ---------------------------------------------------------------------------

function fmtNum(v, dec = 2, prefix = "", suffix = "") {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "N/A";
  const n = Number(v);
  return `${prefix}${n.toLocaleString("en-US", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  })}${suffix}`;
}

function fmtSignedPct(v, dec = 1) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "N/A";
  const n = Number(v);
  return `${n >= 0 ? "+" : ""}${n.toFixed(dec)}%`;
}

function fmtMusd(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "N/A";
  return (Number(v) / 1e6).toLocaleString("en-US", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeUrl(raw) {
  if (!raw || typeof raw !== "string") return "";
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.href;
    }
  } catch {
    return "";
  }
  return "";
}

async function apiJson(url, opts = {}) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let detail = "";
    try {
      const errObj = await r.json();
      detail = errObj.detail || JSON.stringify(errObj);
    } catch {
      detail = await r.text().catch(() => "");
    }
    throw new Error(`HTTP ${r.status}${detail ? `: ${detail.slice(0, 220)}` : ""}`);
  }
  return r.json();
}

function showLoading(msg) {
  if (state.globalLoadingTimer) {
    clearInterval(state.globalLoadingTimer);
    state.globalLoadingTimer = null;
  }
  const startMs = Date.now();
  const update = () => {
    const sec = Math.floor((Date.now() - startMs) / 1000);
    $("loadingText").textContent = sec > 0 ? `${msg} (${sec}s)` : msg;
  };
  update();
  state.globalLoadingTimer = setInterval(update, 1000);
  $("loadingBar").classList.add("show");
  ["btnAnalyze", "btnRefreshSpot", "btnRefreshMarket", "btnRefreshAll"].forEach((id) => {
    $(id).disabled = true;
  });
}

function hideLoading() {
  if (state.globalLoadingTimer) {
    clearInterval(state.globalLoadingTimer);
    state.globalLoadingTimer = null;
  }
  $("loadingBar").classList.remove("show");
  ["btnAnalyze", "btnRefreshSpot", "btnRefreshMarket", "btnRefreshAll"].forEach((id) => {
    $(id).disabled = false;
  });
}

/**
 * Unified inline progress indicator for long-running buttons:
 * disables controls, ticks elapsed seconds on both the clicked button and an inline
 * spinner banner right next to the control, and restores cleanly on finish.
 */
function startInlineTask({ btn, disableEls = [], statusEl = null, busyLabel = "处理中", statusText = "" }) {
  const startMs = Date.now();
  const origLabel = btn ? btn.textContent : "";
  const allEls = [btn, ...disableEls].filter(Boolean);
  allEls.forEach((el) => {
    el.disabled = true;
  });
  const render = (sec) => {
    if (btn) btn.textContent = `⏳ ${busyLabel}… ${sec}s`;
    if (statusEl && statusText) {
      statusEl.innerHTML =
        `<div class="inline-loading-bar"><div class="spinner"></div><span>${esc(statusText)} <strong>${sec}s</strong></span></div>`;
    }
  };
  render(0);
  const timer = setInterval(() => {
    render(Math.floor((Date.now() - startMs) / 1000));
  }, 1000);
  let stopped = false;
  return {
    elapsedStr: () => ((Date.now() - startMs) / 1000).toFixed(1),
    stop: (restoreLabel = origLabel) => {
      if (stopped) return;
      stopped = true;
      clearInterval(timer);
      allEls.forEach((el) => {
        el.disabled = false;
      });
      if (btn) btn.textContent = restoreLabel;
    },
    finishBanner: (msg, kind = "ok") => {
      if (!statusEl) return;
      const cls = kind === "err" ? "banner-err" : kind === "warn" ? "banner-warn" : "banner-ok";
      statusEl.innerHTML = msg
        ? `<div class="banner ${cls}" style="margin:0;padding:7px 10px;font-size:12.5px;">${esc(msg)}</div>`
        : "";
    },
  };
}

async function copyTextToClipboard(text, sourceEl = null) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function" && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to execCommand fallback
    }
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.top = "-9999px";
  ta.style.left = "-9999px";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length);
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  document.body.removeChild(ta);
  if (!ok && sourceEl && typeof sourceEl.select === "function") {
    sourceEl.focus();
    sourceEl.select();
  }
  return ok;
}

function showAlert(messages, kind = "warn") {
  const box = $("alertBox");
  if (!messages || !messages.length) {
    box.innerHTML = "";
    return;
  }
  const cls = kind === "err" ? "banner-err" : kind === "ok" ? "banner-ok" : "banner-warn";
  box.innerHTML = messages.map((m) => `<div class="banner ${cls}">${esc(m)}</div>`).join("");
}

function getQueryOptions() {
  const params = new URLSearchParams();
  params.set("sbc_treatment", $("optSbc").value);
  params.set("capex_basis", $("optCapex").value);
  params.set("terminal_method", $("optTerminal").value);
  params.set("lang", I18N.getLang());
  const waccVal = parseFloat($("optWacc").value);
  if (!Number.isNaN(waccVal) && waccVal >= 4 && waccVal <= 25) {
    params.set("global_wacc", (waccVal / 100).toFixed(4));
  }
  const tyVal = parseFloat($("optTargetYield").value);
  if (!Number.isNaN(tyVal) && tyVal >= 1.5 && tyVal <= 20) {
    params.set("target_fcf_yield_mid", (tyVal / 100).toFixed(4));
  }
  return params;
}

// ---------------------------------------------------------------------------
// API Calls
// ---------------------------------------------------------------------------

async function loadHealth() {
  try {
    const r = await fetch("/api/health");
    const h = await r.json();
    const badges = [];
    state.apifyConfigured = Boolean(h.apify?.configured);
    state.demoMode = Boolean(h.demo?.enabled);
    state.demoTickers = Array.isArray(h.demo?.available_tickers) ? h.demo.available_tickers : [];
    if (h.apify?.configured) {
      const user = h.apify.username ? ` (${h.apify.username})` : "";
      badges.push(`<span class="badge b-ok" title="${esc(h.apify.source)}">${L("Apify 就绪", "Apify Ready")}${esc(user)}</span>`);
    } else if (state.demoTickers.length) {
      badges.push(
        `<span class="badge b-warn" title="${esc(L("未检测到 Apify 凭证，点击演示标的即可零 Key 体验", "No Apify credentials detected; click a demo ticker to explore offline with zero keys"))}">${L("离线 Demo 模式", "Offline Demo Mode")}</span>`
      );
    } else {
      badges.push(`<span class="badge b-err">${L("Apify 未登录", "Apify Not Logged In")}</span>`);
    }
    renderEmptyDemoBox();
    const apis = ["yfinance"];
    if (h.market_apis?.finnhub_configured) apis.push("Finnhub");
    if (h.market_apis?.fmp_configured) apis.push("FMP");
    badges.push(`<span class="badge b-info">${L("行情源", "Market")}: ${apis.join(" → ")}</span>`);
    if (h.market_apis?.proxy_in_use) {
      badges.push(`<span class="badge">${L("代理已启用", "Proxy On")}</span>`);
    }
    state.llmConfigured = Boolean(h.llm?.configured);
    state.llmModel = h.llm?.model || "";
    const llmBtn = $("btnGenerateEarningsLLM");
    const promptLlmBtn = $("btnGeneratePromptLLM");
    [
      [
        llmBtn,
        L(
          `使用本机配置模型 (${state.llmModel}) 一键生成并存档财报对比卡片`,
          `Generate and archive earnings card via local model (${state.llmModel})`
        ),
      ],
      [
        promptLlmBtn,
        L(
          `使用本机配置模型 (${state.llmModel}) 一键生成深度分析并自动存档`,
          `Generate and archive research analysis via local model (${state.llmModel})`
        ),
      ],
    ].forEach(([btn, enabledTitle]) => {
      if (!btn) return;
      if (state.llmConfigured) {
        btn.disabled = false;
        btn.title = enabledTitle;
      } else {
        btn.disabled = true;
        btn.title = L(
          "未检测到 OPENAI_API_KEY，请使用手工复制 Prompt 模式",
          "OPENAI_API_KEY not configured; use manual Prompt copy mode instead"
        );
      }
    });
    $("healthBadges").innerHTML = badges.join("");
  } catch (err) {
    $("healthBadges").innerHTML = `<span class="badge b-err">${L("后端连接异常", "Backend Offline")}</span>`;
  }
}

function renderEmptyDemoBox() {
  const box = $("emptyDemoBox");
  if (!box) return;
  if (!state.demoTickers.length || (state.apifyConfigured && !state.demoMode)) {
    box.style.display = "none";
    box.innerHTML = "";
    return;
  }
  const btns = state.demoTickers
    .map(
      (tk) =>
        `<button class="btn btn-primary" type="button" data-demo-tk="${esc(tk)}">${L(`体验 ${tk} 离线演示`, `Explore ${tk} Offline Demo`)}</button>`
    )
    .join("");
  box.style.display = "block";
  box.innerHTML =
    `<div style="font-size:13.5px; color:var(--muted); margin-bottom:10px;">` +
    L(
      "未检测到 Apify 凭证也没关系——可直接加载内置脱敏快照，零 API Key 完整体验质地排雷、七锚足球场图、历季财报与 Prompt 工坊：",
      "No Apify credentials yet? Load a bundled sanitized snapshot with zero API keys to explore forensic screening, 7-anchor Football Field, financials, and Prompt Workshop:"
    ) +
    `</div>` +
    `<div style="display:flex; gap:8px; justify-content:center; flex-wrap:wrap;">${btns}</div>`;
  box.querySelectorAll("[data-demo-tk]").forEach((btn) => {
    btn.addEventListener("click", () => loadStock(btn.getAttribute("data-demo-tk"), "auto"));
  });
}

async function loadWatchlist() {
  try {
    const r = await fetch("/api/watchlist");
    const data = await r.json();
    state.watchlist = data.items || [];
    renderWatchlist();
  } catch (err) {
    console.warn("watchlist load failed", err);
  }
}

function renderWatchlist() {
  const bar = $("watchlistBar");
  const seen = new Set();
  const chips = [];
  for (const item of state.watchlist) {
    seen.add(item.ticker);
    const active = state.data && state.data.ticker === item.ticker ? "active" : "";
    chips.push(
      `<span class="chip ${active}" data-tk="${esc(item.ticker)}">` +
        `<strong>${esc(item.ticker)}</strong>` +
        (item.name ? `<span style="opacity:.75;max-width:105px;overflow:hidden;text-overflow:ellipsis;">${esc(item.name)}</span>` : "") +
        `<span class="x" data-del="${esc(item.ticker)}" title="移出观察池">×</span>` +
      `</span>`
    );
  }
  for (const tk of DEFAULT_QUICK_TICKERS) {
    if (seen.has(tk)) continue;
    const active = state.data && state.data.ticker === tk ? "active" : "";
    chips.push(`<span class="chip ${active}" data-tk="${tk}">${tk}</span>`);
  }
  bar.innerHTML = `<span class="muted" style="font-size:13.5px; margin-right:4px;">${L("观察池 / 快捷：", "Watchlist / Quick:")}</span>` + chips.join("");
}

async function loadStock(ticker, refreshMode = "auto") {
  const sym = (ticker || $("tickerInput").value || "").trim().toUpperCase();
  if (!sym) return;
  if (state.stockAbortCtrl) {
    state.stockAbortCtrl.abort();
  }
  const ctrl = new AbortController();
  state.stockAbortCtrl = ctrl;
  const reqSeq = ++state.stockReqSeq;

  state.ticker = sym;
  $("tickerInput").value = sym;
  const modeDesc = {
    auto: L(
      "优先读取 SQLite 分层缓存，未命中时调用 Apify 云端双引擎与多源行情...",
      "Checking SQLite tiered cache / offline demo first, then fetching Apify & market data..."
    ),
    spot: L(
      "仅刷新实时现价并在本地零成本重锚所有收益率与偏离度...",
      "Refreshing spot price only and re-anchoring yields & spreads locally (0 Apify calls)..."
    ),
    market: L(
      "正在刷新同行可比倍数与华尔街前瞻一致预期...",
      "Refreshing horizontal peer multiples and Wall Street forward consensus..."
    ),
    all: L(
      "正在强制重跑 Apify 质地排雷与四锚估值引擎（预计 10–25 秒）...",
      "Force re-running Apify SEC forensic & 4-anchor valuation engines (~10–25s)..."
    ),
  };
  showLoading(`[${sym}] ${modeDesc[refreshMode] || modeDesc.auto}`);
  showAlert([]);

  try {
    const params = getQueryOptions();
    params.set("refresh_mode", refreshMode);
    const data = await apiJson(`/api/stock/${encodeURIComponent(sym)}?${params.toString()}`, {
      signal: ctrl.signal,
    });
    if (reqSeq !== state.stockReqSeq) return; // stale out-of-order response
    state.data = data;
    // Auto-select Annual financials for 20-F foreign private issuers that lack quarterly XBRL series
    const hasQ = (data.financials?.quarterly || []).length > 0;
    const hasA = (data.financials?.annual || []).length > 0;
    state.finMode = !hasQ && hasA ? "A" : "Q";

    $("emptyState").style.display = "none";
    $("mainContent").style.display = "block";
    if (data.warnings && data.warnings.length) {
      showAlert(data.warnings, "warn");
    }
    $("promptOutput").value = "";
    $("promptStats").textContent = "";
    $("earningsPromptOutput").value = "";
    resetTranscriptFetchUi();
    resetInlineLlmUi();
    $("earningsTranscriptInput").value = "";
    $("earningsTranscriptMeta").innerHTML = "";
    const qSel = $("earningsTranscriptQuarter");
    if (qSel) {
      qSel.innerHTML = "";
      qSel.style.display = "none";
    }
    $("earningsActionStatus").innerHTML = "";
    $("promptLlmStatus").innerHTML = "";
    if ($("peersActionStatus")) $("peersActionStatus").innerHTML = "";
    if ($("sotpActionStatus")) $("sotpActionStatus").innerHTML = "";
    if ($("ecoActionStatus")) $("ecoActionStatus").innerHTML = "";
    renderAll();
    loadWatchlist();
    loadNotes(sym);
    loadEarningsCards(sym);
    loadCachedEarningsDraft(sym);
    loadCachedEarningsTranscript(sym);
    loadEcosystem(sym);
  } catch (err) {
    if (err.name === "AbortError") return;
    if (reqSeq !== state.stockReqSeq) return;
    showAlert([`加载 ${sym} 失败：${err.message}`], "err");
  } finally {
    if (reqSeq === state.stockReqSeq) {
      hideLoading();
    }
  }
}

// ---------------------------------------------------------------------------
// Rendering: Identity, KPIs, Football Field, Applicability
// ---------------------------------------------------------------------------

function renderAll() {
  const d = state.data;
  if (!d) return;
  renderIdentityStrip(d);
  renderKpis(d);
  renderFootballField(d);
  renderApplicability(d);
  renderSensitivityAndSbc(d);
  renderCapitalAndConsensus(d);
  renderPeers(d);
  renderSotpEditor(d);
  renderQuality(d);
  renderFinancials(d);
}

function renderIdentityStrip(d) {
  const items = [];
  items.push(`<strong style="font-size:17px;color:var(--text);">${esc(d.ticker)} · ${esc(d.company_name || d.ticker)}</strong>`);
  if (d.is_demo) {
    items.push(
      `<span class="badge b-warn" title="${esc(L("内置脱敏离线快照，未调用 Apify 或实时行情", "Bundled sanitized offline snapshot; zero external API calls"))}">${L("离线演示快照 · 截止", "Offline Demo · As of")} ${esc(d.demo_snapshot_date || "N/A")}</span>`
    );
  }
  if (d.sic) items.push(`<span class="badge">SIC ${esc(d.sic)} ${esc(d.sic_description || "")}</span>`);
  items.push(
    `<span class="badge b-violet" title="${esc(d.valuation_profile)} / ${esc(d.valuation_method)}">${L("路由", "Route")}: ${esc(mapLbl("PROFILE", PROFILE_ZH, d.valuation_profile))} · ${esc(mapLbl("METHOD", METHOD_ZH, d.valuation_method))}</span>`
  );
  if (d.as_of_filing_date) items.push(`<span class="badge">${L("财报披露日", "Filed")}: ${esc(d.as_of_filing_date)}</span>`);
  if (d.native_currency && d.native_currency !== d.currency) {
    items.push(`<span class="badge b-warn">20-F ${L("原币", "Native")} ${esc(d.native_currency)} → ${esc(d.currency)} (FX ${d.fx_rate_used || "N/A"}, ADR ${d.adr_ratio_used || 1}:1)</span>`);
  }
  for (const c of d.cache_status || []) {
    const cls = c.hit ? "b-ok" : "b-info";
    const tag = c.revalidated
      ? L("SEC续期命中", "SEC Revalidated")
      : c.hit
      ? L("缓存命中", "Cache Hit")
      : L("实时拉取", "Live Fetch");
    items.push(`<span class="badge ${cls}" title="${L("来源", "Source")}: ${esc(c.source)} | ${L("过期", "Expires")}: ${esc(c.expires_at)}">${esc(c.key)}: ${tag}</span>`);
  }
  $("identityStrip").innerHTML = items.join("");
}

function renderKpis(d) {
  const ff = d.football_field;
  const fr = d.forensic_report || {};
  const val = d.valuation_report || {};
  const ce = d.capital_efficiency || {};
  const cons = d.consensus || {};

  const chgCls = (d.spot.change_pct || 0) >= 0 ? "pos" : "neg";
  const medCls = (ff.vs_median_pct || 0) >= 0 ? "pos" : "neg";
  const qScore = fr.final_quality_score;
  const qCls = qScore >= 75 ? "pos" : qScore >= 55 ? "warn-txt" : qScore != null ? "neg" : "";

  const imp = val.implied_growth_or_roe;
  const hist = val.historical_growth_or_roe;
  const gap = val.expectations_gap_pp;
  const isRoe = d.valuation_method === "residual_income";

  const spotSubParts = [];
  if (d.spot.change_pct != null) {
    spotSubParts.push(`<span class="${chgCls}">${fmtSignedPct(d.spot.change_pct, 2)}</span>`);
  }
  spotSubParts.push(`TTM P/E <strong>${fmtNum(cons.trailing_pe, 1, "", "x")}</strong>`);
  if (cons.forward_pe != null) {
    spotSubParts.push(`Fwd ${fmtNum(cons.forward_pe, 1, "", "x")}`);
  }

  const cards = [
    {
      lbl: L("当前股价", "Spot Price"),
      lblRight: ff.price_as_of || "",
      lblTitle: `${ff.price_source || "N/A"} · ${ff.price_as_of || ""}`,
      val: fmtNum(ff.current_price, 2, "$"),
      cls: "",
      sub: spotSubParts.join(" · "),
    },
    {
      lbl: L("白盒质地总分", "White-Box Quality Score"),
      val: qScore != null ? `${Number(qScore).toFixed(1)} <span style="font-size:15px;">(${esc(fr.quality_grade || "-")})</span>` : "N/A",
      cls: qCls,
      sub: `F-Score ${fr.piotroski_f_score ?? "N/A"}/9 · M ${fr.beneish_m_score ?? "N/A"} · ${L("红旗", "Flags")} ${fr.red_flag_count ?? 0}${fr.veto_triggered ? L(" (否决)", " (Veto)") : ""}`,
    },
    {
      lbl: L("七锚综合中枢价", "7-Anchor Composite Mid"),
      val: fmtNum(ff.all_anchors_median, 2, "$"),
      cls: medCls,
      sub: `${L("较现价", "vs Spot")} <strong class="${medCls}">${fmtSignedPct(ff.vs_median_pct)}</strong> · ${L("全区间", "Range")} ${fmtNum(ff.all_anchors_low, 0, "$")}–${fmtNum(ff.all_anchors_high, 0, "$")}`,
    },
    {
      lbl: isRoe ? L("锚1 市场隐含 ROE", "Anchor 1 Implied ROE") : L("锚1 市场隐含 CAGR", "Anchor 1 Implied CAGR"),
      val: imp != null ? `${(imp * 100).toFixed(1)}%` : "N/A",
      cls: gap != null ? (gap > 5 ? "neg" : gap < -2 ? "pos" : "") : "",
      sub: `${L("历史", "Hist")} ${hist != null ? (hist * 100).toFixed(1) + "%" : "N/A"} · ${L("预期差", "Gap")} ${gap != null ? (gap >= 0 ? "+" : "") + gap.toFixed(1) + "pp" : "N/A"}`,
    },
    {
      lbl: L("资本效率 ROIC vs WACC", "Capital Efficiency (ROIC/WACC)"),
      val: ce.roic_pct != null ? `${ce.roic_pct.toFixed(1)}%` : "N/A",
      cls: (ce.roic_wacc_spread_pp || 0) >= 0 ? "pos" : "neg",
      sub: `WACC ${ce.wacc_pct != null ? ce.wacc_pct.toFixed(2) + "%" : "N/A"} · ${L("价差", "Spread")} ${ce.roic_wacc_spread_pp != null ? (ce.roic_wacc_spread_pp >= 0 ? "+" : "") + ce.roic_wacc_spread_pp.toFixed(1) + "pp" : "N/A"}`,
    },
    {
      lbl: L("真实股东回报 (扣SBC)", "Net Shareholder Yield (ex-SBC)"),
      val: ce.net_shareholder_yield_pct != null ? fmtSignedPct(ce.net_shareholder_yield_pct, 2) : "N/A",
      cls: (ce.net_shareholder_yield_pct || 0) >= 0 ? "pos" : "neg",
      sub: (() => {
        const capexMode = $("optCapex")?.value || "total_capex";
        const sbcMode = $("optSbc")?.value || "deduct_from_fcf";
        let fcfLbl, fcfVal;
        if (capexMode === "maintenance_proxy") {
          fcfLbl = L("维持 FCF Yield (扣SBC)", "Maint FCF Yield (ex-SBC)");
          fcfVal = ce.maint_fcf_yield_pct;
        } else if (sbcMode === "ignore") {
          fcfLbl = L("标准 FCF Yield", "Std FCF Yield");
          fcfVal = ce.standard_fcf_yield_pct;
        } else {
          fcfLbl = L("真实 FCF Yield", "True FCF Yield");
          fcfVal = ce.owner_earnings_fcf_yield_pct;
        }
        return `${fcfLbl} ${fcfVal != null ? fcfVal.toFixed(2) + "%" : "N/A"} · ${L("SBC拖累", "SBC Drag")} ${ce.sbc_dilution_drag_pct != null ? ce.sbc_dilution_drag_pct.toFixed(2) + "%" : "N/A"}`;
      })(),
    },
  ];

  $("kpiGrid").innerHTML = cards
    .map(
      (c) =>
        `<div class="kpi"${c.lblTitle ? ` title="${esc(c.lblTitle)}"` : ""}><div class="lbl"><span>${c.lbl}</span>${c.lblRight ? `<span style="font-size:11.5px;font-weight:500;color:var(--dim);">${esc(c.lblRight)}</span>` : ""}</div><div class="val ${c.cls}">${c.val}</div><div class="sub">${c.sub}</div></div>`
    )
    .join("");
}

function fmtBarPrice(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "N/A";
  const n = Number(v);
  return Math.abs(n) >= 100 ? n.toFixed(0) : n.toFixed(1);
}

function wrapAxisNote(raw, maxUnits = 54) {
  const clean = String(raw || "").replace(/[{}]/g, "").trim();
  if (!clean) return "";
  const charUnits = (ch) => (ch.charCodeAt(0) > 255 ? 2 : 1);
  let total = 0;
  for (const ch of clean) total += charUnits(ch);
  if (total <= maxUnits) return clean;

  // Prefer a balanced 2-line wrap near natural punctuation or spaces
  const target = Math.min(maxUnits, Math.ceil(total / 2) + 4);
  const lines = [];
  let cur = "";
  let curUnits = 0;
  let lastBreakIdx = -1;

  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    const u = charUnits(ch);
    cur += ch;
    curUnits += u;
    if ("，。；：、,; ".includes(ch)) {
      lastBreakIdx = cur.length;
    }
    const limit = lines.length === 0 ? target : maxUnits;
    if (curUnits >= limit) {
      if (lastBreakIdx > Math.floor(cur.length * 0.45)) {
        lines.push(cur.slice(0, lastBreakIdx).trim());
        cur = cur.slice(lastBreakIdx).trimStart();
      } else {
        lines.push(cur.trim());
        cur = "";
      }
      curUnits = 0;
      for (const c2 of cur) curUnits += charUnits(c2);
      lastBreakIdx = -1;
      if (lines.length === 2) {
        if (cur.length > 0 || i < clean.length - 1) {
          lines[1] = lines[1].replace(/[，。；：、,;\s]+$/, "") + "…";
        }
        return lines.join("\n");
      }
    }
  }
  if (cur.trim()) lines.push(cur.trim());
  return lines.slice(0, 2).join("\n");
}

function renderFootballField(d) {
  const ff = d.football_field;
  const spot = ff.current_price;
  const ct = getChartTheme();

  $("ffSubline").textContent = L(
    `水平区间条 = 低位 — 中枢(◆) — 高位，红虚线 = 现价 (${fmtNum(spot, 2, "$")})，点击左侧锚点名称或条带即可零黑盒溯源`,
    `Horizontal bar = Low — Mid(◆) — High; dashed line = Spot (${fmtNum(spot, 2, "$")}). Click any left-side anchor or bar for white-box provenance.`
  );
  const regBadge = $("ffRegimeBadge");
  const rawRegime = ff.valuation_regime || "INCOMPLETE_ANCHORS";
  const regBaseLbl = mapLbl("REGIME", REGIME_ZH, rawRegime);
  const triggers = Array.isArray(ff.regime_triggers) ? ff.regime_triggers : [];

  const fmtTriggerShort = (t) => {
    const code = t.code;
    if (code === "REVERSE_SOLVER_CENSORED_ABOVE_MAX") {
      return L("求解触上限", "Solver Hit Max");
    }
    if (code === "REVERSE_SOLVER_CENSORED_BELOW_MIN") {
      return L("求解触下限", "Solver Hit Min");
    }
    if (code === "EXPECTATIONS_GAP_HIGH") {
      const n = Number(t.actual);
      const v = Number.isFinite(n) ? `${n >= 0 ? "+" : ""}${n.toFixed(1)}pp` : String(t.actual ?? "");
      return L(`预期差 ${v}`, `Gap ${v}`);
    }
    if (code === "ANCHOR_DISPERSION_HIGH") {
      const n = Number(t.actual);
      const v = Number.isFinite(n) ? n.toFixed(2) : String(t.actual ?? "");
      return L(`三锚 CV ${v}`, `CV ${v}`);
    }
    return "";
  };

  if (rawRegime === "EXTREME_EXPECTATIONS_DIVERGENCE" && triggers.length) {
    const shortTags = triggers.map(fmtTriggerShort).filter(Boolean);
    regBadge.textContent = shortTags.length ? `${regBaseLbl} · ${shortTags.join(" · ")}` : regBaseLbl;
  } else {
    regBadge.textContent = regBaseLbl;
  }

  // Build rich multi-line hover tooltip with full 3-rule checklist for red-flag regime
  const tipLines = [rawRegime];
  if (ff.regime_reason) tipLines.push(ff.regime_reason);
  if (rawRegime === "EXTREME_EXPECTATIONS_DIVERGENCE") {
    const val = d.valuation_report || {};
    const expGap = val.expectations_gap_pp;
    const revSt = (val.reverse_dcf || val.reverse_implied_roe || val.reverse_ffo_dcf || {}).status || "N/A";
    const dispCv = ff.anchor_dispersion_cv ?? val.anchor_dispersion_cv;
    const codes = new Set(triggers.map((t) => t.code));
    const hitGap = codes.has("EXPECTATIONS_GAP_HIGH");
    const hitBound = codes.has("REVERSE_SOLVER_CENSORED_ABOVE_MAX") || codes.has("REVERSE_SOLVER_CENSORED_BELOW_MIN");
    const hitCv = codes.has("ANCHOR_DISPERSION_HIGH");
    const solverZh = {
      converged: L("已收敛", "Converged"),
      censored_above_max: L("超出上限截断", "Censored above max"),
      censored_below_min: L("低于下限截断", "Censored below min"),
    }[revSt] || revSt;
    tipLines.push(L("─── 三项红灯判定核对（命中任意 1 条即触发）───", "─── 3-Rule Divergence Checklist (any 1 triggers) ───"));
    tipLines.push(
      `${hitGap ? "✓" : "✕"} ${L("预期差", "Expectations Gap")}: ${expGap != null ? `${Number(expGap) >= 0 ? "+" : ""}${Number(expGap).toFixed(1)}pp` : "N/A"} (${L("阈值 ≥ +12.0pp", "threshold >= +12.0pp")})`
    );
    tipLines.push(
      `${hitBound ? "✓" : "✕"} ${L("反向求解状态", "Reverse Solver")}: ${solverZh} (${L("触及上下限边界即触发", "triggers if censored at bounds")})`
    );
    tipLines.push(
      `${hitCv ? "✓" : "✕"} ${L("三锚离散度 CV", "Anchor Dispersion CV")}: ${dispCv != null ? Number(dispCv).toFixed(3) : "N/A"} (${L("阈值 ≥ 0.65", "threshold >= 0.65")})`
    );
  }
  regBadge.title = tipLines.join("\n");
  regBadge.className = "badge " + (
    ["PRICED_BELOW_FLOOR", "CONSERVATIVE_EXPECTATIONS", "FAIR_VALUE_RANGE"].includes(rawRegime)
      ? "b-ok"
      : rawRegime === "EXTREME_EXPECTATIONS_DIVERGENCE"
      ? "b-err"
      : "b-warn"
  );

  const divEl = $("ffDivergenceNote");
  if (ff.max_divergence_note) {
    divEl.style.display = "block";
    divEl.className =
      ff.max_divergence_note.includes("核心分歧") || ff.max_divergence_note.includes("Key divergence")
        ? "banner banner-warn"
        : "banner banner-ok";
    divEl.textContent = ff.max_divergence_note;
  } else {
    divEl.style.display = "none";
  }

  // Include ALL anchors (Anchor 1 at top, Anchors 2-7, optional SOTP, plus any unplotted anchors)
  const bandsAll = ff.bands || [];
  const plotRows = bandsAll.map((b) => ({
    ...b,
    is_anchor1: b.anchor_id === "anchor_1",
    is_unplotted: b.anchor_id !== "anchor_1" && b.mid == null && b.low == null && b.high == null,
  }));

  // Optional 52-week trading range reference bar (strictly excluded from anchor medians/audit)
  const has52w =
    ff.fifty_two_week_low != null &&
    ff.fifty_two_week_high != null &&
    ff.fifty_two_week_high > ff.fifty_two_week_low;
  if (has52w) {
    plotRows.push({
      anchor_id: "__ref_52w__",
      anchor_num: L("参考", "Ref"),
      name: L("52 周交易区间", "52-Week Range"),
      low: ff.fifty_two_week_low,
      mid: spot ?? (ff.fifty_two_week_low + ff.fifty_two_week_high) / 2,
      high: ff.fifty_two_week_high,
      vs_spot_mid_pct: null,
      applicability: "not_applicable",
      applicability_note: L("仅作市场价格位置参考，不参与七锚中枢计算", "Market price reference only; excluded from anchor median"),
      provenance: { source: "yfinance (52W)", as_of: ff.price_as_of || "N/A" },
      is_ref: true,
    });
  }

  const dom = $("footballChart");
  if (!state.charts.football) {
    state.charts.football = echarts.init(dom);
  }
  const chart = state.charts.football;

  if (!plotRows.length) {
    dom.style.height = "300px";
    chart.resize();
    chart.clear();
    chart.setOption(
      {
        backgroundColor: "transparent",
        graphic: [
          {
            type: "text",
            left: "center",
            top: "middle",
            style: {
              text: L("暂无可绘制的估值锚点", "No valuation anchors available"),
              fill: ct.muted,
              font: "600 15px sans-serif",
            },
          },
        ],
      },
      true
    );
    return;
  }

  const rows = [...plotRows].reverse();
  const appFullTag = (b) => {
    if (b.is_ref) return `{ref|${L("参考", "Ref")}}`;
    const lbl = mapLbl("APPLICABILITY", APPLICABILITY_ZH, b.applicability);
    if (b.applicability === "primary") return `{primary|${lbl}}`;
    if (b.applicability === "secondary") return `{secondary|${lbl}}`;
    if (b.applicability === "caution") return `{caution|${lbl}}`;
    return `{ref|${lbl}}`;
  };
  const labels = rows.map((b) => {
    const safeTitle = String(`${b.anchor_num} · ${b.name}`).replace(/[{}]/g, "");
    const auditHint = b.is_ref ? "" : `  {audit|${L("溯源↗", "Audit↗")}}`;
    const head = `${appFullTag(b)}  {title|${safeTitle}}${auditHint}`;
    const note = wrapAxisNote(b.applicability_note || "", isEn() ? 58 : 54);
    if (!note) return head;
    const noteLines = note.split("\n").map((ln) => `{note|${ln}}`).join("\n");
    return `${head}\n${noteLines}`;
  });
  const targetH = Math.max(380, rows.length * 76 + 64);
  if (dom.style.height !== `${targetH}px`) {
    dom.style.height = `${targetH}px`;
    chart.resize();
  }
  const allVals = [];
  if (spot && spot > 0) allVals.push(spot);
  rows.forEach((b) => {
    [b.low, b.mid, b.high].forEach((x) => {
      if (x != null && x > 0) allVals.push(x);
    });
  });
  const xMin = allVals.length ? Math.max(0, Math.floor(Math.min(...allVals) * 0.82)) : 0;
  const xMax = allVals.length ? Math.ceil(Math.max(...allVals) * 1.24) : 100;
  const xMidFallback = (xMin + xMax) / 2;

  const colorByApp = {
    primary: ct.primary,
    secondary: ct.secondary,
    caution: ct.caution,
    not_applicable: ct.na,
  };

  const customData = rows.map((b, idx) => {
    if (b.is_anchor1) {
      const xSpot = spot && spot > 0 ? spot : xMidFallback;
      return [idx, xSpot, xSpot, xSpot, b.applicability, b.anchor_id];
    }
    if (b.is_unplotted) {
      return [idx, xMidFallback, xMidFallback, xMidFallback, b.applicability, b.anchor_id];
    }
    const lo = b.low ?? b.mid ?? b.high;
    const hi = b.high ?? b.mid ?? b.low;
    const mid = b.mid ?? (lo + hi) / 2;
    return [idx, lo, hi, mid, b.applicability, b.anchor_id];
  });

  const estTextWidth = (str) => {
    let units = 0;
    for (const ch of String(str || "")) units += ch.charCodeAt(0) > 255 ? 2 : 1;
    return units * 6.8 + 20;
  };

  const option = {
    backgroundColor: "transparent",
    grid: { left: 14, right: 230, top: 38, bottom: 28, containLabel: true },
    tooltip: {
      trigger: "item",
      backgroundColor: ct.tooltipBg,
      borderColor: ct.tooltipBorder,
      textStyle: { color: ct.tooltipText, fontSize: 13.5 },
      extraCssText: "max-width: 420px; white-space: normal;",
      formatter: (params) => {
        const idx = params.value?.[0];
        const b = rows[idx];
        if (!b) return "";
        const headlineRow = b.headline_metric ? `${L("核心读数", "Metric")}: <b>${esc(b.headline_metric)}</b><br/>` : "";
        const clickHint = b.is_ref
          ? ""
          : `<div style="margin-top:4px; opacity:.75; font-size:12px;">💡 ${L("点击左侧锚点名称或图形打开零黑盒溯源抽屉", "Click left anchor label or bar to open white-box provenance drawer")}</div>`;
        if (b.is_anchor1) {
          return (
            `<strong>${esc(b.anchor_num)} · ${esc(b.name)}</strong><br/>` +
            `${L("锚定现价", "Anchored at Spot")}: <b>${fmtNum(spot, 2, "$")}</b><br/>` +
            headlineRow +
            `${L("适用性", "Applicability")}: <b>${esc(mapLbl("APPLICABILITY", APPLICABILITY_ZH, b.applicability))}</b> — ${esc(b.applicability_note)}<br/>` +
            `<span style="opacity:.78;">${L("来源", "Source")}: ${esc(b.provenance?.source)} (${esc(b.provenance?.as_of || "N/A")})</span>` +
            clickHint
          );
        }
        let extraCapRow = "";
        if (b.anchor_id === "anchor_7" && d.capital_efficiency) {
          const ce = d.capital_efficiency;
          const sp = ce.roic_wacc_spread_pp != null ? `${ce.roic_wacc_spread_pp >= 0 ? "+" : ""}${ce.roic_wacc_spread_pp.toFixed(1)}pp` : "N/A";
          extraCapRow =
            `ROIC / WACC: <b>${fmtNum(ce.roic_pct, 1, "", "%")}</b> / <b>${fmtNum(ce.wacc_pct, 2, "", "%")}</b> (${L("价差", "Spread")} ${sp})<br/>` +
            `${L("股息 + 回购 − SBC", "Div + Buyback − SBC")}: <b>${fmtNum(ce.dividend_yield_pct, 2, "", "%")} + ${fmtNum(ce.buyback_yield_pct, 2, "", "%")} − ${fmtNum(ce.sbc_dilution_drag_pct, 2, "", "%")}</b> = <b>${fmtSignedPct(ce.net_shareholder_yield_pct, 2)}</b><br/>`;
        }
        return (
          `<strong>${esc(b.anchor_num)} · ${esc(b.name)}</strong><br/>` +
          `${L("低位", "Low")}: <b>${fmtNum(b.low, 2, "$")}</b> · ${L("中枢", "Mid")}: <b>${fmtNum(b.mid, 2, "$")}</b> · ${L("高位", "High")}: <b>${fmtNum(b.high, 2, "$")}</b><br/>` +
          `${L("较现价", "vs Spot")}: <b>${fmtSignedPct(b.vs_spot_mid_pct)}</b><br/>` +
          headlineRow +
          extraCapRow +
          `${L("适用性", "Applicability")}: <b>${esc(mapLbl("APPLICABILITY", APPLICABILITY_ZH, b.applicability))}</b> — ${esc(b.applicability_note)}<br/>` +
          `<span style="opacity:.78;">${L("来源", "Source")}: ${esc(b.provenance?.source)} (${esc(b.provenance?.as_of || "N/A")})</span>` +
          clickHint
        );
      },
    },
    xAxis: {
      type: "value",
      min: xMin,
      max: xMax,
      axisLabel: { color: ct.muted, fontSize: 13, formatter: (v) => `$${v}` },
      splitLine: { lineStyle: { color: ct.splitLine } },
    },
    yAxis: {
      type: "category",
      data: labels,
      triggerEvent: true,
      axisLabel: {
        color: ct.text,
        fontSize: 13.5,
        fontWeight: 600,
        margin: 14,
        overflow: "none",
        rich: {
          title: {
            color: ct.text,
            fontSize: 13.5,
            fontWeight: 700,
            lineHeight: 21,
          },
          audit: {
            color: ct.primary,
            fontSize: 11.5,
            fontWeight: 600,
          },
          note: {
            color: ct.muted,
            fontSize: 11.5,
            fontWeight: 400,
            lineHeight: 16,
            padding: [2, 0, 0, 0],
          },
          primary: {
            color: ct.primary,
            borderColor: ct.primary,
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
            fontSize: 11.5,
            fontWeight: 700,
          },
          secondary: {
            color: ct.secondary,
            borderColor: ct.secondary,
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
            fontSize: 11.5,
            fontWeight: 700,
          },
          caution: {
            color: ct.caution,
            borderColor: ct.caution,
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
            fontSize: 11.5,
            fontWeight: 700,
          },
          ref: {
            color: ct.muted,
            borderColor: ct.muted,
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
            fontSize: 11.5,
            fontWeight: 700,
          },
        },
      },
      axisLine: { lineStyle: { color: ct.axisLine } },
    },
    series: [
      {
        type: "custom",
        name: "估值区间",
        renderItem: (params, api) => {
          const yIdx = api.value(0);
          const lo = api.value(1);
          const hi = api.value(2);
          const mid = api.value(3);
          const app = api.value(4);
          const pLo = api.coord([lo, yIdx]);
          const pHi = api.coord([hi, yIdx]);
          const pMid = api.coord([mid, yIdx]);
          const barH = 22;
          const color = colorByApp[app] || ct.primary;
          const width = Math.max(pHi[0] - pLo[0], 7);
          const startX = pHi[0] - pLo[0] < 7 ? pMid[0] - 3.5 : pLo[0];
          const b = rows[yIdx];

          // Anchor 1: spot-anchored expectations marker + dynamic-side callout badge
          if (b.is_anchor1) {
            const labelTxt = b.headline_metric || L("无隐含预期数据", "N/A");
            const chartW = api.getWidth();
            const pillW = Math.min(Math.max(estTextWidth(labelTxt), 120), Math.max(220, chartW - params.coordSys.x - 30));
            const placeRight = pMid[0] + 14 + pillW <= chartW - 10;
            const pillX = placeRight ? pMid[0] + 14 : Math.max(params.coordSys.x + 6, pMid[0] - 14 - pillW);
            return {
              type: "group",
              children: [
                {
                  type: "polygon",
                  shape: {
                    points: [
                      [pMid[0], pMid[1] - 9],
                      [pMid[0] + 8, pMid[1]],
                      [pMid[0], pMid[1] + 9],
                      [pMid[0] - 8, pMid[1]],
                    ],
                  },
                  style: { fill: color, stroke: ct.diamondStroke, lineWidth: 1.8 },
                },
                {
                  type: "rect",
                  shape: { x: pillX, y: pMid[1] - 13, width: pillW, height: 26, r: 6 },
                  style: {
                    fill: color,
                    opacity: state.resolvedTheme === "light" ? 0.14 : 0.22,
                    stroke: color,
                    lineWidth: 1.4,
                  },
                },
                {
                  type: "text",
                  style: {
                    x: pillX + 10,
                    y: pMid[1],
                    text: labelTxt,
                    fill: ct.text,
                    font: "700 12.5px sans-serif",
                    verticalAlign: "middle",
                  },
                },
              ],
            };
          }

          // Unplotted / N/A anchor (no numeric price range)
          if (b.is_unplotted) {
            const naTxt = L("暂无价格区间（点击左侧溯源）", "No price range (click left to audit)");
            const midX = params.coordSys.x + params.coordSys.width / 2;
            const boxW = estTextWidth(naTxt);
            return {
              type: "group",
              children: [
                {
                  type: "rect",
                  shape: { x: midX - boxW / 2, y: pMid[1] - 12, width: boxW, height: 24, r: 6 },
                  style: { fill: ct.na, opacity: 0.1, stroke: ct.muted, lineWidth: 1, lineDash: [4, 3] },
                },
                {
                  type: "text",
                  style: {
                    x: midX,
                    y: pMid[1],
                    text: naTxt,
                    fill: ct.muted,
                    font: "600 12px sans-serif",
                    textAlign: "center",
                    verticalAlign: "middle",
                  },
                },
              ],
            };
          }

          if (b.is_ref) {
            const pctPos =
              spot != null && hi > lo ? Math.max(0, Math.min(100, ((spot - lo) / (hi - lo)) * 100)) : null;
            const refTxt = `$${fmtBarPrice(lo)}–$${fmtBarPrice(hi)}` + (pctPos != null ? ` (${pctPos.toFixed(0)}%)` : "");
            return {
              type: "group",
              children: [
                {
                  type: "rect",
                  shape: { x: startX, y: pLo[1] - 9, width, height: 18, r: 4 },
                  style: { fill: ct.na, opacity: 0.14, stroke: ct.muted, lineWidth: 1.3, lineDash: [4, 3] },
                },
                {
                  type: "text",
                  style: {
                    x: Math.max(pHi[0], pMid[0]) + 10,
                    y: pMid[1],
                    text: refTxt,
                    fill: ct.muted,
                    font: "600 12.5px sans-serif",
                    verticalAlign: "middle",
                  },
                },
              ],
            };
          }
          const vsStr = b.vs_spot_mid_pct != null ? ` (${fmtSignedPct(b.vs_spot_mid_pct, 0)})` : "";
          const hasBand = b.low != null && b.high != null && Math.abs(hi - lo) >= 0.5;
          const valLabel = hasBand
            ? `$${fmtBarPrice(lo)} – $${Number(mid).toFixed(1)} – $${fmtBarPrice(hi)}${vsStr}`
            : `$${Number(mid).toFixed(1)}${vsStr}`;

          return {
            type: "group",
            children: [
              {
                type: "rect",
                shape: { x: startX, y: pLo[1] - barH / 2, width, height: barH, r: 6 },
                style: { fill: color, opacity: state.resolvedTheme === "light" ? 0.24 : 0.32, stroke: color, lineWidth: 1.8 },
              },
              {
                type: "polygon",
                shape: {
                  points: [
                    [pMid[0], pMid[1] - 8],
                    [pMid[0] + 7, pMid[1]],
                    [pMid[0], pMid[1] + 8],
                    [pMid[0] - 7, pMid[1]],
                  ],
                },
                style: { fill: color, stroke: ct.diamondStroke, lineWidth: 1.5 },
              },
              {
                type: "text",
                style: {
                  x: Math.max(pHi[0], pMid[0]) + 10,
                  y: pMid[1],
                  text: valLabel,
                  fill: ct.text,
                  font: "700 12.5px sans-serif",
                  verticalAlign: "middle",
                },
              },
            ],
          };
        },
        data: customData,
        markLine: spot
          ? {
              silent: true,
              symbol: ["none", "none"],
              lineStyle: { color: ct.spot, width: 2.4, type: "dashed" },
              label: {
                show: true,
                position: "end",
                formatter: `${L("现价", "Spot")} $${Number(spot).toFixed(2)}`,
                backgroundColor: ct.spot,
                color: ct.spotText,
                padding: [4, 8],
                borderRadius: 6,
                fontSize: 13,
                fontWeight: 800,
              },
              data: [{ xAxis: spot }],
            }
          : undefined,
      },
    ],
  };

  chart.setOption(option, true);
  chart.off("click");
  chart.off("mouseover");
  chart.off("mouseout");
  chart.on("click", (params) => {
    if (params.componentType === "yAxis") {
      const idx = typeof params.dataIndex === "number" ? params.dataIndex : labels.indexOf(params.value);
      const b = rows[idx];
      if (b && b.anchor_id && b.anchor_id !== "__ref_52w__") openAnchorAudit(b.anchor_id);
      return;
    }
    const aid = params.value?.[5];
    if (aid && aid !== "__ref_52w__") openAnchorAudit(aid);
  });
  chart.on("mouseover", (params) => {
    if (params.componentType === "yAxis") {
      const idx = typeof params.dataIndex === "number" ? params.dataIndex : labels.indexOf(params.value);
      const b = rows[idx];
      if (b && b.anchor_id && b.anchor_id !== "__ref_52w__") {
        chart.getZr().setCursorStyle("pointer");
      }
    }
  });
  chart.on("mouseout", (params) => {
    if (params.componentType === "yAxis") {
      chart.getZr().setCursorStyle("default");
    }
  });
}

function renderApplicability(d) {
  const app = d.applicability;
  const badge = $("appVerdictBadge");
  const mapVerdict = {
    sufficient: { cls: "b-ok", label: L("适用性: 高度适用", "Applicability: High") },
    needs_supplement: { cls: "b-warn", label: L("适用性: 需补充/分歧", "Applicability: Check") },
    structural_gap: { cls: "b-err", label: L("适用性: 结构性盲区", "Applicability: Gap") },
  };
  const vm = mapVerdict[app.verdict_level] || mapVerdict.needs_supplement;
  badge.className = `badge ${vm.cls}`;
  badge.textContent = vm.label;

  $("appSummary").innerHTML = `<strong>${esc(app.verdict_title)}</strong><span class="muted"> · ${esc(app.summary)}</span>`;
  $("appTags").innerHTML = (app.detected_archetypes || [])
    .map((t) => `<span class="badge b-info">${esc(t)}</span>`)
    .join("");

  const warns = [];
  if (app.sector_bubble_warning) {
    warns.push(`<div class="banner banner-err" style="margin-top:9px; margin-bottom:0;">⚠️ ${esc(app.sector_bubble_warning)}</div>`);
  }
  if (app.missing_specialized_anchors?.length) {
    const missingTxt = app.missing_specialized_anchors.join(L("；", "; "));
    const hasSotp = /SOTP/i.test(missingTxt);
    const sotpBtn = hasSotp
      ? ` <button type="button" class="audit-link" data-jump-sotp="1" style="margin-left:6px;">${L("前往补齐 SOTP ↓", "Jump to SOTP ↓")}</button>`
      : "";
    warns.push(`<div class="banner banner-warn" style="margin-top:9px; margin-bottom:0;">${L("缺失/待补锚：", "Missing / Suggested Anchors: ")}${esc(missingTxt)}${sotpBtn}</div>`);
  }
  $("appWarnings").innerHTML = warns.join("");
}

// ---------------------------------------------------------------------------
// Tab 2: Forensic Quality (Localized Chinese Red Flags & Signals)
// ---------------------------------------------------------------------------

function renderQuality(d) {
  const fr = d.forensic_report;
  if (!fr) {
    $("qualityDimsBox").innerHTML = `<div class="muted">${L("暂无质地评估报告（Apify 质地引擎未返回数据）。", "No forensic quality report available.")}</div>`;
    $("forensicCoreBox").innerHTML = "";
    $("redFlagsBox").innerHTML = "";
    $("piotroskiBox").innerHTML = "";
    return;
  }

  const rawScore = fr.raw_quality_score ?? fr.quality?.raw_quality_score;
  const finalScore = fr.final_quality_score ?? fr.quality?.final_quality_score;
  const penalties = fr.quality?.penalties_applied || [];

  $("qualityGradeBadge").textContent = finalScore != null
    ? L(`最终 ${Number(finalScore).toFixed(1)} / 100 · 等级 ${fr.quality_grade || "-"}`, `Final ${Number(finalScore).toFixed(1)} / 100 · Grade ${fr.quality_grade || "-"}`)
    : `${L("状态", "Status")}: ${fr.status}`;

  const METRIC_FMT = {
    roic_pct: (v) => `ROIC ${Number(v).toFixed(1)}%`,
    operating_margin_ttm_pct: (v) => `${L("营业利润率", "Op Margin")} ${Number(v).toFixed(1)}%`,
    gross_margin_3y_std_pp: (v) => `${L("毛利3Y波动", "GM 3Y Std")} ${Number(v).toFixed(1)}pp`,
    operating_margin_3y_std_pp: (v) => `${L("营利3Y波动", "OM 3Y Std")} ${Number(v).toFixed(1)}pp`,
    fcf_margin_ttm_pct: (v) => `${L("FCF利润率", "FCF Margin")} ${Number(v).toFixed(1)}%`,
    fcf_to_net_income_pct: (v) => `${L("FCF/净利", "FCF/NI")} ${Number(v).toFixed(0)}%`,
    cfo_positive_years: (v) => `${L("正CFO", "+CFO")} ${v}${L("年", "Y")}`,
    net_debt_to_fcf_years: (v) => `${L("净债/FCF", "NetDebt/FCF")} ${Number(v).toFixed(2)}${L("年", "x")}`,
    interest_coverage_x: (v) => `${L("利息覆盖", "Int Cov")} ${Number(v).toFixed(1)}x`,
    current_ratio: (v) => `${L("流动比率", "Curr Ratio")} ${Number(v).toFixed(2)}`,
    diluted_shares_cagr_3y_pct: (v) => `${L("3Y股本CAGR", "3Y Shares CAGR")} ${Number(v) >= 0 ? "+" : ""}${Number(v).toFixed(2)}%`,
    sbc_to_fcf_pct: (v) => `SBC/FCF ${Number(v).toFixed(1)}%`,
    buyback_offset_ratio: (v) => `${L("回购对冲", "Buyback Offset")} ${Number(v).toFixed(2)}x`,
    revenue_cagr_3y_pct: (v) => `${L("3Y营收CAGR", "3Y Rev CAGR")} ${Number(v).toFixed(1)}%`,
    operating_income_cagr_3y_pct: (v) => `${L("3Y营利CAGR", "3Y OpInc CAGR")} ${Number(v).toFixed(1)}%`,
    positive_fcf_backed: (v) => (v ? L("FCF支撑增长 ✓", "FCF-Backed ✓") : L("无FCF支撑", "No FCF Backing")),
  };

  const dims = fr.quality?.dimensions || [];
  if (dims.length) {
    // White-box Raw -> Penalties -> Final bridge bar
    let bridgeHtml = "";
    if (rawScore != null && finalScore != null) {
      const penList = penalties.map((p) => {
        const name = isEn() ? (p.reason || p.code) : (RED_FLAG_TITLE_ZH[p.code] || p.reason || p.code);
        const valTxt = p.penalty_type === "CAP" ? `${L("封顶", "Cap")} ≤${p.value}` : `${Number(p.value) > 0 ? "-" : ""}${p.value}${L(" 分", " pts")}`;
        return `${name} (${valTxt})`;
      });
      const diff = Number(finalScore) - Number(rawScore);
      const hasPen = penalties.length > 0 || Math.abs(diff) > 0.01;
      bridgeHtml = `<div class="banner ${hasPen ? "banner-warn" : "banner-ok"}" style="margin-bottom:12px;">
        <strong>${L("白盒得分算式：", "Score Bridge: ")}</strong>${L("原始五维加权总分", "5-Dim Weighted Base")} <b>${Number(rawScore).toFixed(2)}</b>
        ${hasPen ? ` → ${L("排雷扣减/封顶", "Forensic Penalties/Cap")} <b>${diff.toFixed(2)}</b>` : L(" → 无红旗扣分", " → No Red-Flag Deductions")}
        → ${L("最终质量分", "Final Quality Score")} <b>${Number(finalScore).toFixed(2)}</b>
        ${penList.length ? `<div style="font-size:12.5px;margin-top:3px;">${L("扣分/封顶项：", "Penalties/Caps: ")}${esc(penList.join(L("；", "; ")))}</div>` : ""}
      </div>`;
    }

    const dimsHtml = dims
      .map((dim) => {
        const sc = Number(dim.raw_score_pct ?? dim.score ?? 0);
        const ws = dim.weighted_score != null ? ` (+${Number(dim.weighted_score).toFixed(1)})` : "";
        const col = sc >= 75 ? "#10b981" : sc >= 55 ? "#0ea5e9" : sc >= 40 ? "#f59e0b" : "#f43f5e";
        const dimLabel = mapLbl("DIM_LABEL", DIM_LABEL_ZH, dim.key) || dim.label || dim.key;
        const mBits = Object.entries(dim.metrics || {})
          .filter(([, v]) => v !== null && v !== undefined)
          .map(([k, v]) => (METRIC_FMT[k] ? METRIC_FMT[k](v) : `${k}: ${v}`));
        return `<div style="margin-bottom:11px;">
          <div class="prog-row" style="margin-bottom:3px; grid-template-columns: 185px 1fr 112px;">
            <span>${esc(dimLabel)} <span class="muted">(${dim.weight}%)</span></span>
            <div class="prog-bg"><div class="prog-fill" style="width:${Math.min(100, Math.max(0, sc))}%;background:${col};"></div></div>
            <span class="num" style="font-weight:700;" title="${L("百分制原始分 / 加权贡献分", "Raw score / Weighted contribution")}">${sc.toFixed(1)}<span class="muted" style="font-weight:500;font-size:12px;">${ws}</span></span>
          </div>
          ${mBits.length ? `<div class="muted" style="font-size:12px; padding-left:2px;">${esc(mBits.join(" · "))}</div>` : ""}
        </div>`;
      })
      .join("");

    $("qualityDimsBox").innerHTML = bridgeHtml + dimsHtml;
  } else {
    $("qualityDimsBox").innerHTML = `<div class="muted">${esc(fr.status_reason || L("金融/REIT 行业跳过常规五维经营评分", "Standard 5-dimension operating score skipped for Financials/REITs"))}</div>`;
  }

  // Peer benchmarks from SEC xbrl/frames
  const pb = fr.peer_benchmarks;
  if (pb && pb.metrics) {
    const pbRows = Object.entries(pb.metrics)
      .map(([k, v]) => {
        const label = mapLbl("PEER_BENCH", PEER_BENCH_ZH, k);
        const pct = v?.percentile != null ? `P${Number(v.percentile).toFixed(1)}` : "N/A";
        const med =
          v?.universe_median != null
            ? L(`（全市场中位 ${Number(v.universe_median).toFixed(1)}%）`, ` (Market Med ${Number(v.universe_median).toFixed(1)}%)`)
            : "";
        return `<div class="kv"><span>${esc(label)}</span><span>${pct}${med}</span></div>`;
      })
      .join("");
    $("peerBenchBox").innerHTML = `<h3 style="color:var(--cyan);">${L("SEC 全市场横向百分位", "SEC Cross-Sectional Percentiles")} (${esc(pb.frame_year || "")})</h3>${pbRows}`;
  } else {
    $("peerBenchBox").innerHTML = "";
  }

  const restat = fr.restatement_severity || "NONE";
  const rb = $("restatementBadge");
  rb.textContent = `${L("重述分级", "Restatements")}: ${mapLbl("RESTATEMENT", RESTATEMENT_ZH, restat)}`;
  rb.className = "badge " + (restat === "NONE" ? "b-ok" : restat === "BIG_R_RESTATEMENT" ? "b-err" : "b-warn");

  const fo = fr.forensics || {};
  const mRisk = mapLbl("RISK", RISK_ZH, fr.beneish_risk_level || "N/A");
  const zZone = mapLbl("RISK", RISK_ZH, fr.altman_zone || "N/A");
  const coreKvs = [
    [L("Piotroski F-Score 财务强度", "Piotroski F-Score"), `${fr.piotroski_f_score ?? "N/A"} / 9`],
    [L("Beneish M-Score 盈余操纵检验", "Beneish M-Score"), `${fr.beneish_m_score ?? "N/A"} (${esc(mRisk)})`],
    [L("Altman Z''-Score 偿债安全区", "Altman Z''-Score"), `${fr.altman_z_double_prime ?? "N/A"} (${esc(zZone)})`],
    [L("近 3 年 FCF / 净利润转化率", "3Y Avg FCF / Net Income"), fmtNum(fo.cash_conversion?.fcf_to_net_income_3y_avg_pct, 1, "", "%")],
    [L("SBC / FCF 占比与回购对冲倍数", "SBC/FCF & Buyback Offset"), `${fmtNum(fo.sbc_dilution?.sbc_to_fcf_pct, 1, "", "%")} · ${L("回购对冲", "Offset")} ${fmtNum(fo.sbc_dilution?.buyback_offset_ratio, 2, "", "x")}`],
    [L("近 3 年稀释股本年化变化", "3Y Diluted Shares CAGR"), fmtNum(fo.sbc_dilution?.diluted_shares_cagr_3y_pct, 2, "", "%")],
  ];
  $("forensicCoreBox").innerHTML = coreKvs.map(([k, v]) => `<div class="kv"><span>${k}</span><span>${v}</span></div>`).join("");

  const rfs = fo.red_flags || [];
  $("redFlagsBox").innerHTML = rfs.length
    ? rfs
        .map((rf) => {
          const loc = localizeRedFlag(rf);
          const isSevere = rf.severity === "CRITICAL" || rf.severity === "HIGH";
          return `<div class="banner ${isSevere ? "banner-err" : "banner-warn"}" style="margin-bottom:8px;" title="${esc(loc.rawDetail)}">
            <strong>[${esc(loc.severityZh)}] ${esc(loc.titleZh)}</strong>
            <div style="font-size:13.5px;margin-top:3px;">${esc(loc.detailZh)}</div>
          </div>`;
        })
        .join("")
    : `<div class="banner banner-ok">${L("未触发财务红旗警示项", "No forensic red flags triggered")}</div>`;

  const fSignals = fr.quality?.piotroski_f_score?.signals;
  if (Array.isArray(fSignals) && fSignals.length) {
    $("piotroskiBox").innerHTML = fSignals
      .map((s) => {
        const label = mapLbl("PIOTROSKI", PIOTROSKI_ZH, s.code);
        return `<span class="badge ${s.passed ? "b-ok" : "b-err"}" title="${esc(s.code)}: ${esc(s.note || "")}">${s.passed ? "✓" : "✕"} ${esc(label)}</span>`;
      })
      .join("");
  } else if (fSignals && typeof fSignals === "object" && Object.keys(fSignals).length) {
    $("piotroskiBox").innerHTML = Object.entries(fSignals)
      .map(([k, v]) => `<span class="badge ${v ? "b-ok" : "b-err"}">${v ? "✓" : "✕"} ${esc(mapLbl("PIOTROSKI", PIOTROSKI_ZH, k))}</span>`)
      .join("");
  } else {
    $("piotroskiBox").innerHTML = `<span class="muted">${L("无 F-Score 明细", "No F-Score signals")}</span>`;
  }
}

// ---------------------------------------------------------------------------
// Tab 1: Sensitivity, SBC, Capital Efficiency, Peers, SOTP
// ---------------------------------------------------------------------------

function renderSensitivityAndSbc(d) {
  const val = d.valuation_report || {};
  const adj = val.adjusted_dcf || {};
  const sbc = adj.sbc_impact;

  if (sbc && (sbc.base_fv_with_sbc_deducted != null || sbc.base_fv_ignoring_sbc != null)) {
    $("sbcBox").innerHTML = `
      <div class="banner banner-warn" style="margin-bottom:0;">
        <strong>${L("SBC 估值折价对比（真实所有者盈余 vs 朴素 FCF）", "SBC Valuation Haircut (True Owner Earnings vs Naive FCF)")}</strong><br/>
        ${L("扣减 SBC 公允价", "Ex-SBC Fair Value")}: <b>${fmtNum(sbc.base_fv_with_sbc_deducted, 2, "$")}</b> &nbsp;|&nbsp;
        ${L("忽略 SBC 公允价", "Ignoring SBC")}: <b>${fmtNum(sbc.base_fv_ignoring_sbc, 2, "$")}</b> &nbsp;|&nbsp;
        ${L("SBC 折价幅度", "SBC Haircut")}: <b>${fmtNum(sbc.sbc_haircut_pct, 1, "", "%")}</b>
      </div>`;
  } else {
    $("sbcBox").innerHTML = `<div class="muted" style="font-size:13.5px;">${L("当前估值模型为", "Active valuation route:")} [${esc(mapLbl("METHOD", METHOD_ZH, d.valuation_method))}] — ${L("无 SBC DCF 折价项。", "no SBC DCF haircut.")}</div>`;
  }

  const primaryGrid =
    adj.sensitivity ||
    (val.residual_income && val.residual_income.sensitivity) ||
    (val.ffo_dcf && val.ffo_dcf.sensitivity);
  const exitGrid = adj.exit_multiple_sensitivity;

  $("btnSensExit").style.display = exitGrid ? "inline-flex" : "none";
  const isExitActive = state.sensMode === "exit" && Boolean(exitGrid);
  $("btnSensPrimary").className = `btn btn-sm ${isExitActive ? "" : "btn-primary"}`;
  $("btnSensExit").className = `btn btn-sm ${isExitActive ? "btn-primary" : ""}`;
  const grid = isExitActive ? exitGrid : primaryGrid;
  const spot = d.football_field.current_price;

  if (!grid || !grid.rows || !grid.cols) {
    $("sensWrap").innerHTML = `<div class="muted" style="padding:18px;text-align:center;">暂无 5×5 敏感性矩阵</div>`;
    return;
  }

  const isExit = state.sensMode === "exit" && exitGrid;
  const colHdrs = grid.cols.map((c) => `<th>${isExit ? Number(c).toFixed(1) + "x" : (Number(c) * 100).toFixed(2) + "%"}</th>`).join("");
  const rowsHtml = grid.rows
    .map((rVal, ri) => {
      const cells = (grid.values_per_share[ri] || [])
        .map((cell) => {
          if (cell == null) return `<td>—</td>`;
          let bg = "transparent";
          if (spot && spot > 0) {
            const diff = (cell - spot) / spot;
            if (diff >= 0.15) bg = "rgba(16,185,129,0.26)";
            else if (diff >= 0.0) bg = "rgba(16,185,129,0.12)";
            else if (diff <= -0.15) bg = "rgba(244,63,94,0.22)";
            else bg = "rgba(245,158,11,0.14)";
          }
          return `<td style="background:${bg}; font-weight:700;">$${Number(cell).toFixed(1)}</td>`;
        })
        .join("");
      return `<tr><th>${(Number(rVal) * 100).toFixed(2)}%</th>${cells}</tr>`;
    })
    .join("");

  $("sensWrap").innerHTML = `<table class="heatmap"><thead><tr><th>${esc(grid.row_label)} \\ ${esc(grid.col_label)}</th>${colHdrs}</tr></thead><tbody>${rowsHtml}</tbody></table>`;
}

function renderCapitalAndConsensus(d) {
  const cons = d.consensus || {};
  const fwdRevG = cons.revenue_growth_next_y_pct != null ? `${fmtSignedPct(cons.revenue_growth_next_y_pct, 1)} (+1Y)` : (cons.revenue_growth_est_pct != null ? `${fmtSignedPct(cons.revenue_growth_est_pct, 1)} (TTM)` : "N/A");
  const fwdEpsG = cons.eps_growth_next_y_pct != null ? `${fmtSignedPct(cons.eps_growth_next_y_pct, 1)} (+1Y)` : (cons.earnings_growth_est_pct != null ? `${fmtSignedPct(cons.earnings_growth_est_pct, 1)} (TTM)` : "N/A");
  const ckvs = [
    [L("滚动 TTM EPS / TTM P/E", "Trailing TTM EPS / TTM P/E"), `${fmtNum(cons.trailing_eps, 2, "$")} / ${fmtNum(cons.trailing_pe, 2, "", "x")}`],
    [L("前瞻 Forward EPS / Forward P/E", "Forward EPS / Forward P/E"), `${fmtNum(cons.forward_eps, 2, "$")} / ${fmtNum(cons.forward_pe, 2, "", "x")}`],
    [L("预期增速（营收 / EPS）", "Consensus Growth (Rev / EPS)"), `${fwdRevG} / ${fwdEpsG}`],
    [L("分析师目标价 Low / Med / High", "Analyst Target Low / Med / High"), `${fmtNum(cons.target_low, 2, "$")} / ${fmtNum(cons.target_median || cons.target_mean, 2, "$")} / ${fmtNum(cons.target_high, 2, "$")}`],
    [L("分析师覆盖 / 综合评级", "Analysts / Consensus Rating"), `${cons.analyst_count ?? "N/A"} ${L("位", "analysts")} · ${esc(mapLbl("REC_KEY", REC_KEY_ZH, cons.recommendation_key || "N/A"))} (${cons.recommendation_mean ?? "N/A"})`],
    [L("数据源与降级链", "Source & Fallback Chain"), `${esc(cons.source)} (${esc((cons.fallback_chain || []).join(" → "))})`],
  ];
  $("consensusBox").innerHTML = ckvs.map(([k, v]) => `<div class="kv"><span>${k}</span><span>${v}</span></div>`).join("");

  // Expectations revisions & positioning (zero extra API keys)
  const sent = d.sentiment;
  const sentEl = $("sentimentBox");
  const recDom = $("recTrendChart");
  if (!sent || sent.source === "missing") {
    sentEl.innerHTML = `<div class="muted" style="font-size:13px;">${L("当前快照暂无预期修正与仓位情绪数据（在线刷新或非演示标的将自动从 yfinance 拉取）。", "No revisions/positioning data in this snapshot (fetched automatically for live tickers via yfinance).")}</div>`;
    recDom.style.display = "none";
    return;
  }

  const fmtShares = (n) => {
    if (n == null) return "N/A";
    const abs = Math.abs(n);
    const sign = n > 0 ? "+" : (n < 0 ? "-" : "");
    if (abs >= 1e6) return `${sign}${(abs / 1e6).toFixed(2)}M`;
    if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(1)}K`;
    return `${sign}${abs}`;
  };
  const skvs = [
    [L("次财年 EPS 修正（30D / 90D）", "Next-FY EPS Rev (30D / 90D)"), `${fmtNum(sent.eps_next_fy, 2, "$")} · ${fmtSignedPct(sent.eps_rev_30d_pct, 1)} / ${fmtSignedPct(sent.eps_rev_90d_pct, 1)}`],
    [L("30 天上修 / 下修分析师家数", "30D Revisions (Up / Down)"), `${sent.eps_up_30d ?? "N/A"} ↑ / ${sent.eps_down_30d ?? "N/A"} ↓`],
    [L("空头持仓 / 回补天数 / 月环比", "Short % Float / DTC / MoM"), `${fmtNum(sent.short_pct_float, 2, "", "%")} / ${fmtNum(sent.short_days_to_cover, 1, "", "d")} / ${fmtSignedPct(sent.short_change_mom_pct, 1)}`],
    [L("内部人近 6 月净变动", "Insider Net Activity (6M)"), `${fmtShares(sent.insider_net_shares)}${sent.insider_net_pct != null ? ` (${fmtSignedPct(sent.insider_net_pct, 2)})` : ""}`],
  ];
  sentEl.innerHTML =
    skvs.map(([k, v]) => `<div class="kv"><span>${k}</span><span>${v}</span></div>`).join("") +
    `<div class="muted" style="font-size:12px; margin-top:5px;">${L("来源", "Source")}: ${esc(sent.source)} (${esc(sent.as_of || "N/A")})</div>`;

  const recTrend = sent.recommendations_trend || [];
  if (recTrend.length) {
    recDom.style.display = "block";
    if (!state.charts.recTrend) state.charts.recTrend = echarts.init(recDom);
    const ct = getChartTheme();
    const periods = recTrend.map((r) => r.period);
    state.charts.recTrend.setOption({
      backgroundColor: "transparent",
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, backgroundColor: ct.tooltipBg, borderColor: ct.tooltipBorder, textStyle: { color: ct.tooltipText, fontSize: 12.5 } },
      legend: { top: 0, textStyle: { color: ct.muted, fontSize: 11.5 } },
      grid: { left: 32, right: 12, top: 28, bottom: 22 },
      xAxis: { type: "category", data: periods, axisLabel: { color: ct.muted, fontSize: 12 } },
      yAxis: { type: "value", axisLabel: { color: ct.muted, fontSize: 11.5 }, splitLine: { lineStyle: { color: ct.splitLine } } },
      series: [
        { name: L("强买", "Strong Buy"), type: "bar", stack: "rec", itemStyle: { color: "#16a34a" }, data: recTrend.map((r) => r.strong_buy || 0) },
        { name: L("买入", "Buy"), type: "bar", stack: "rec", itemStyle: { color: "#4ade80" }, data: recTrend.map((r) => r.buy || 0) },
        { name: L("持有", "Hold"), type: "bar", stack: "rec", itemStyle: { color: "#f59e0b" }, data: recTrend.map((r) => r.hold || 0) },
        { name: L("卖出", "Sell"), type: "bar", stack: "rec", itemStyle: { color: "#f87171" }, data: recTrend.map((r) => r.sell || 0) },
        { name: L("强卖", "Strong Sell"), type: "bar", stack: "rec", itemStyle: { color: "#dc2626" }, data: recTrend.map((r) => r.strong_sell || 0) },
      ],
    }, true);
  } else {
    recDom.style.display = "none";
  }
}

function renderPeers(d) {
  const pc = d.peer_comps || {};
  $("peersEditInput").value = (pc.peer_tickers || []).join(",");
  $("peersStatsNote").textContent = pc.note || "";
  const tbody = $("peersTable").querySelector("tbody");
  const chartDom = $("peerGrowthChart");
  const fitNote = $("peerGrowthFitNote");

  if (!pc.peers || !pc.peers.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="muted" style="text-align:center;">${L("暂无同行数据，请在右上角输入逗号分隔 Ticker 后保存。", "No peer data yet. Enter comma-separated tickers above and save.")}</td></tr>`;
    chartDom.style.display = "none";
    fitNote.textContent = "";
    return;
  }
  tbody.innerHTML = pc.peers
    .map((p) => {
      const hasFwdG = p.revenue_growth_next_y_pct != null;
      const gVal = hasFwdG ? p.revenue_growth_next_y_pct : p.revenue_growth_pct;
      const gTitle = hasFwdG ? L("前瞻 +1Y 一致预期增速", "Forward +1Y consensus rev growth") : L("TTM 历史同比增速", "Trailing YoY rev growth");
      return `<tr>
      <td><strong>${esc(p.ticker)}</strong> <span class="muted" style="font-size:12.5px;">${esc((p.company_name || "").slice(0, 18))}</span></td>
      <td class="num">${fmtNum(p.forward_pe, 1, "", "x")}</td>
      <td class="num">${fmtNum(p.trailing_pe, 1, "", "x")}</td>
      <td class="num">${fmtNum(p.ev_to_ebitda, 1, "", "x")}</td>
      <td class="num">${fmtNum(p.ev_to_sales, 1, "", "x")}</td>
      <td class="num">${fmtNum(p.price_to_book, 1, "", "x")}</td>
      <td class="num">${fmtNum(p.operating_margin_pct, 1, "", "%")}</td>
      <td class="num" title="${esc(gTitle)}">${fmtNum(gVal, 1, "", "%")}${hasFwdG ? '<span class="muted" style="font-size:11px;">*</span>' : ""}</td>
      <td class="muted" style="font-size:12.5px;">${esc(p.source)}</td>
    </tr>`;
    })
    .join("");

  const fit = pc.pe_growth_fit;
  if (!fit || !fit.points || fit.points.length < 3) {
    chartDom.style.display = "none";
    fitNote.textContent = "";
    return;
  }
  chartDom.style.display = "block";
  if (!state.charts.peerGrowth) state.charts.peerGrowth = echarts.init(chartDom);
  const ct = getChartTheme();
  const xs = fit.points.map((p) => p.growth_pct);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const padX = Math.max(2, (maxX - minX) * 0.12);
  const lx1 = minX - padX;
  const lx2 = maxX + padX;
  const lineData = [
    [lx1, Number((fit.slope * lx1 + fit.intercept).toFixed(2))],
    [lx2, Number((fit.slope * lx2 + fit.intercept).toFixed(2))],
  ];

  state.charts.peerGrowth.setOption({
    backgroundColor: "transparent",
    title: {
      text: L("Forward P/E vs 营收增速（OLS 回归）", "Forward P/E vs Revenue Growth (OLS Fit)"),
      left: 8,
      top: 4,
      textStyle: { color: ct.text, fontSize: 13, fontWeight: 700 },
    },
    tooltip: {
      trigger: "item",
      backgroundColor: ct.tooltipBg,
      borderColor: ct.tooltipBorder,
      textStyle: { color: ct.tooltipText, fontSize: 12.5 },
      formatter: (params) => {
        const raw = params.data;
        if (!raw || !raw.meta) return "";
        const m = raw.meta;
        return `<strong>${esc(m.ticker)}</strong>${m.is_target ? ` (${L("当前标的", "Target")})` : ""}<br/>Fwd P/E: <b>${m.forward_pe}x</b><br/>${L("营收增速", "Rev Growth")}: <b>${m.growth_pct}%</b> (${esc(m.basis === "forward_next_y" ? "+1Y" : "TTM")})`;
      },
    },
    grid: { left: 46, right: 20, top: 38, bottom: 32 },
    xAxis: {
      type: "value",
      name: L("增速%", "Growth%"),
      nameLocation: "middle",
      nameGap: 20,
      nameTextStyle: { color: ct.muted, fontSize: 11.5 },
      axisLabel: { color: ct.muted, fontSize: 11.5, formatter: (v) => `${v}%` },
      splitLine: { lineStyle: { color: ct.splitLine } },
    },
    yAxis: {
      type: "value",
      name: "Fwd P/E",
      nameTextStyle: { color: ct.muted, fontSize: 11.5 },
      axisLabel: { color: ct.muted, fontSize: 11.5, formatter: (v) => `${v}x` },
      splitLine: { lineStyle: { color: ct.splitLine } },
    },
    series: [
      {
        type: "line",
        silent: true,
        symbol: "none",
        lineStyle: { color: ct.muted, type: "dashed", width: 1.5 },
        data: lineData,
      },
      {
        type: "scatter",
        data: fit.points.map((pt) => ({
          value: [pt.growth_pct, pt.forward_pe],
          symbol: pt.is_target ? "diamond" : "circle",
          symbolSize: pt.is_target ? 16 : 11,
          itemStyle: { color: pt.is_target ? ct.spot : ct.primary, borderColor: ct.diamondStroke, borderWidth: 1.2 },
          label: { show: true, position: "top", formatter: pt.ticker, color: pt.is_target ? ct.spot : ct.text, fontSize: 11.5, fontWeight: pt.is_target ? 700 : 500 },
          meta: pt,
        })),
      },
    ],
  }, true);

  const basisTxt = fit.growth_basis === "forward_next_y" ? L("全部为前瞻 +1Y 增速", "all forward +1Y growth") : L("含 TTM 增速回退（* 为 +1Y）", "mixed with TTM fallback (* = +1Y)");
  fitNote.textContent = L(
    `回归拟合（n=${fit.n}）：PE = ${fit.slope >= 0 ? "+" : ""}${fit.slope.toFixed(3)} × 增速(%) + ${fit.intercept.toFixed(2)} · R² = ${fit.r2 != null ? fit.r2.toFixed(3) : "N/A"} · 口径：${basisTxt}。点在虚线下方代表相对增速估值更便宜。`,
    `OLS fit (n=${fit.n}): PE = ${fit.slope >= 0 ? "+" : ""}${fit.slope.toFixed(3)} × Growth(%) + ${fit.intercept.toFixed(2)} · R² = ${fit.r2 != null ? fit.r2.toFixed(3) : "N/A"} · Basis: ${basisTxt}. Points below the dashed line trade cheaper relative to growth.`
  );
}

function renderSotpEditor(d) {
  const sotp = d.sotp_model || { segments: [], notes: "" };
  $("sotpNotes").value = sotp.notes || "";
  const tbody = $("sotpTable").querySelector("tbody");
  tbody.innerHTML = "";
  (sotp.segments || []).forEach((seg) => appendSotpRow(seg));
}

function appendSotpRow(seg = {}) {
  const tbody = $("sotpTable").querySelector("tbody");
  const tr = document.createElement("tr");
  const mtype = seg.metric_type || "ebitda";
  const isCustomEv = mtype === "custom_ev";
  tr.innerHTML = `
    <td><input class="s-name" type="text" value="${esc(seg.name || "")}" placeholder="如 AWS / 广告" style="width:120px;padding:5px 7px;" /></td>
    <td>
      <select class="s-type" style="padding:5px 6px;font-size:13px;">
        ${["revenue", "ebit", "ebitda", "net_income", "fcf", "book_value", "custom_ev"]
          .map((t) => `<option value="${t}" ${t === mtype ? "selected" : ""}>${t === "custom_ev" ? "custom_ev (直接EV)" : t}</option>`)
          .join("")}
      </select>
    </td>
    <td><input class="s-val" type="number" step="100" value="${seg.metric_value_musd ?? ""}" placeholder="10000" style="width:88px;padding:5px 7px;" /></td>
    <td><input class="s-lo" type="number" step="0.5" value="${isCustomEv ? 1 : (seg.multiple_low ?? 10)}" ${isCustomEv ? "disabled" : ""} style="width:62px;padding:5px 7px;" /></td>
    <td><input class="s-mid" type="number" step="0.5" value="${isCustomEv ? 1 : (seg.multiple_mid ?? 15)}" ${isCustomEv ? "disabled" : ""} style="width:62px;padding:5px 7px;" /></td>
    <td><input class="s-hi" type="number" step="0.5" value="${isCustomEv ? 1 : (seg.multiple_high ?? 20)}" ${isCustomEv ? "disabled" : ""} style="width:62px;padding:5px 7px;" /></td>
    <td><button class="btn btn-sm s-del" type="button">删</button></td>
  `;
  const sel = tr.querySelector(".s-type");
  const multInputs = [tr.querySelector(".s-lo"), tr.querySelector(".s-mid"), tr.querySelector(".s-hi")];
  sel.addEventListener("change", () => {
    const direct = sel.value === "custom_ev";
    multInputs.forEach((inp) => {
      inp.disabled = direct;
      if (direct) inp.value = "1";
    });
  });
  tr.querySelector(".s-del").addEventListener("click", () => tr.remove());
  tbody.appendChild(tr);
}

// ---------------------------------------------------------------------------
// Tab 3: Quarterly / Annual Financials
// ---------------------------------------------------------------------------

function renderFinancials(d) {
  const fin = d.financials || { quarterly: [], annual: [] };
  const rows = state.finMode === "Q" ? fin.quarterly : fin.annual;
  const ct = getChartTheme();

  $("btnFinQ").className = `btn btn-sm ${state.finMode === "Q" ? "btn-primary" : ""}`;
  $("btnFinA").className = `btn btn-sm ${state.finMode === "A" ? "btn-primary" : ""}`;

  const tbody = $("finTable").querySelector("tbody");
  if (!rows || !rows.length) {
    tbody.innerHTML = `<tr><td colspan="14" class="muted" style="text-align:center;">${L("暂无该口径财报序列（20-F 外企请切换年度明细）。", "No financial series for this period type (switch to Annual for 20-F foreign issuers).")}</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const qBadge = r.is_derived_q4
        ? ` <span class="badge ${r.derived_q4_unreliable ? "b-err" : "b-warn"}" style="padding:1px 6px;font-size:11px;">${L("推算Q4", "Derived Q4")}</span>`
        : "";
      const yoyCls = r.revenue_yoy_pct == null ? "" : r.revenue_yoy_pct >= 0 ? "pos" : "neg";
      return `<tr>
        <td><strong>${esc(r.fiscal_label)}</strong>${qBadge}</td>
        <td class="muted">${esc(r.period_end)}</td>
        <td class="num">${fmtMusd(r.revenue)}</td>
        <td class="num ${yoyCls}">${fmtSignedPct(r.revenue_yoy_pct)}</td>
        <td class="num">${fmtNum(r.gross_margin_pct, 1, "", "%")}</td>
        <td class="num">${fmtMusd(r.operating_income)}</td>
        <td class="num">${fmtNum(r.operating_margin_pct, 1, "", "%")}</td>
        <td class="num">${fmtMusd(r.net_income)}</td>
        <td class="num">${fmtNum(r.eps_diluted, 2, "$")}</td>
        <td class="num">${fmtMusd(r.cfo)}</td>
        <td class="num">${fmtMusd(r.fcf)}</td>
        <td class="num">${fmtMusd(r.sbc)}</td>
        <td class="num">${fmtMusd(r.owner_earnings_fcf)}</td>
        <td class="muted">${esc(r.filed || "-")}</td>
      </tr>`;
    })
    .join("");

  const asc = [...rows].slice(0, 12).reverse();
  const xLabs = asc.map((r) => r.fiscal_label);

  if (!state.charts.finRev) state.charts.finRev = echarts.init($("finRevChart"));
  state.charts.finRev.setOption({
    backgroundColor: "transparent",
    title: { text: L("营收 ($M) & YoY 增速", "Revenue ($M) & YoY Growth"), textStyle: { color: ct.text, fontSize: 13.5 }, left: 4 },
    tooltip: { trigger: "axis", backgroundColor: ct.tooltipBg, borderColor: ct.tooltipBorder, textStyle: { color: ct.tooltipText } },
    grid: { left: 12, right: 12, top: 40, bottom: 26, containLabel: true },
    xAxis: { type: "category", data: xLabs, axisLabel: { color: ct.muted, fontSize: 12 } },
    yAxis: [
      { type: "value", axisLabel: { color: ct.muted, fontSize: 12 }, splitLine: { lineStyle: { color: ct.splitLine } } },
      { type: "value", axisLabel: { color: ct.emerald, fontSize: 12, formatter: "{value}%" }, splitLine: { show: false } },
    ],
    series: [
      { name: L("营收($M)", "Revenue ($M)"), type: "bar", data: asc.map((r) => (r.revenue != null ? +(r.revenue / 1e6).toFixed(1) : null)), itemStyle: { color: ct.primary, borderRadius: [4, 4, 0, 0] } },
      { name: "YoY%", type: "line", yAxisIndex: 1, smooth: true, data: asc.map((r) => r.revenue_yoy_pct), itemStyle: { color: ct.emerald } },
    ],
  }, true);

  if (!state.charts.finMargin) state.charts.finMargin = echarts.init($("finMarginChart"));
  state.charts.finMargin.setOption({
    backgroundColor: "transparent",
    title: { text: L("毛利率 / 营业利润率 / FCF 利润率 (%)", "Gross / Operating / FCF Margin (%)"), textStyle: { color: ct.text, fontSize: 13.5 }, left: 4 },
    tooltip: { trigger: "axis", backgroundColor: ct.tooltipBg, borderColor: ct.tooltipBorder, textStyle: { color: ct.tooltipText } },
    legend: { right: 8, top: 2, textStyle: { color: ct.muted, fontSize: 12 } },
    grid: { left: 12, right: 16, top: 40, bottom: 26, containLabel: true },
    xAxis: { type: "category", data: xLabs, axisLabel: { color: ct.muted, fontSize: 12 } },
    yAxis: { type: "value", axisLabel: { color: ct.muted, fontSize: 12, formatter: "{value}%" }, splitLine: { lineStyle: { color: ct.splitLine } } },
    series: [
      { name: L("毛利率", "Gross Margin"), type: "line", smooth: true, data: asc.map((r) => r.gross_margin_pct), itemStyle: { color: ct.primary } },
      { name: L("营业利润率", "Op Margin"), type: "line", smooth: true, data: asc.map((r) => r.operating_margin_pct), itemStyle: { color: ct.emerald } },
      { name: L("FCF利润率", "FCF Margin"), type: "line", smooth: true, data: asc.map((r) => r.fcf_margin_pct), itemStyle: { color: ct.caution } },
    ],
  }, true);
}

// ---------------------------------------------------------------------------
// Tab 4: Post-Earnings Comparison Cards (Draft, Prompt, Local LLM, Side-by-Side)
// ---------------------------------------------------------------------------

const VERDICT_META = {
  beat_and_raise: { cls: "b-ok", label: "Beat & Raise（超预期并上调指引）" },
  beat_and_maintain: { cls: "b-info", label: "Beat & Maintain（超预期维持指引）" },
  mixed: { cls: "b-warn", label: "Mixed（喜忧参半）" },
  miss_or_cut: { cls: "b-err", label: "Miss / Cut（不及预期或下调指引）" },
};

const GUIDE_CHANGE_ZH = {
  raised: "上调全年指引 ▲",
  maintained: "维持全年指引 ●",
  lowered: "下调全年指引 ▼",
  none: "未披露/无变动",
};

const TRANSCRIPT_COVERAGE_META = {
  full_transcript: { cls: "b-ok", zh: "完整电话会", en: "Full Transcript" },
  prepared_remarks_only: { cls: "b-info", zh: "仅管理层陈述", en: "Prepared Remarks Only" },
  press_release_only: { cls: "b-warn", zh: "SEC 新闻稿兜底", en: "SEC Release Fallback" },
  not_found: { cls: "b-warn", zh: "未找到电话会", en: "Not Found" },
  error: { cls: "b-err", zh: "拉取异常", en: "Error" },
};

const QOQ_TONE_META = {
  more_confident: { cls: "b-ok", zh: "QoQ 语气更自信 ▲", en: "QoQ Tone: More Confident ▲" },
  stable: { cls: "b-info", zh: "QoQ 语气平稳 ●", en: "QoQ Tone: Stable ●" },
  more_cautious: { cls: "b-warn", zh: "QoQ 语气转谨慎 ▼", en: "QoQ Tone: More Cautious ▼" },
  more_uncertain: { cls: "b-err", zh: "QoQ 不确定性上升 ▼", en: "QoQ Tone: More Uncertain ▼" },
};

function renderTranscriptQuarterSelector(tr) {
  const sel = $("earningsTranscriptQuarter");
  if (!sel) return;
  const list = (tr && Array.isArray(tr.quarters_available)) ? tr.quarters_available : [];
  if (!list.length) {
    sel.innerHTML = "";
    sel.style.display = "none";
    return;
  }
  sel.innerHTML = list
    .map((q) => {
      const tag = q.is_latest ? L("最新", "Latest") : L("历史", "Prior");
      const dtBit = q.call_date ? ` · ${q.call_date}` : "";
      return `<option value="${esc(q.quarter_key)}">${esc(q.fiscal_quarter)} (${tag}${esc(dtBit)})</option>`;
    })
    .join("");
  if (tr.selected_quarter_key) {
    sel.value = tr.selected_quarter_key;
  }
  sel.style.display = "inline-block";
}

function getSelectedTranscriptContext() {
  const tr = state.earningsTranscript;
  if (!tr || tr.status === "not_cached" || tr.is_latest_quarter !== false) {
    return {
      target_quarter: null,
      target_period_end: null,
      target_call_date: null,
      is_historical_quarter: false,
    };
  }
  return {
    target_quarter: tr.fiscal_quarter || tr.selected_quarter_key || null,
    target_period_end: tr.period_end || null,
    target_call_date: tr.call_date || tr.filing_date || null,
    is_historical_quarter: true,
  };
}

async function loadCachedEarningsTranscript(ticker, quarterKey = null) {
  if (!quarterKey) state.earningsTranscript = null;
  const metaEl = $("earningsTranscriptMeta");
  if (!metaEl) return;
  try {
    const mode = $("earningsTranscriptMode") ? $("earningsTranscriptMode").value : "slices";
    const qs = new URLSearchParams({
      cached_only: "true",
      mode,
      lang: I18N.getLang(),
    });
    if (quarterKey) qs.set("quarter_key", quarterKey);
    const r = await fetch(
      `/api/stock/${encodeURIComponent(ticker)}/earnings/transcript?${qs.toString()}`
    );
    if (!r.ok) return;
    const tr = await r.json();
    if (state.data && state.data.ticker !== ticker) return;
    if (tr && tr.status !== "not_cached" && tr.paste_text) {
      state.earningsTranscript = tr;
      if ($("earningsTranscriptMode") && tr.mode) {
        $("earningsTranscriptMode").value = tr.mode;
      }
      renderTranscriptQuarterSelector(tr);
      $("earningsTranscriptInput").value = tr.paste_text;
      const switchNote = quarterKey
        ? L(
            `已切换至 ${tr.fiscal_quarter || quarterKey}（${tr.is_latest_quarter ? "最新季" : "历史季度补录模式 · 已隔离最新季 8-K"}，${tr.paste_text.length.toLocaleString()} 字符）。`,
            `Switched to ${tr.fiscal_quarter || quarterKey} (${tr.is_latest_quarter ? "Latest quarter" : "Historical backfill mode · latest 8-K isolated"}, ${tr.paste_text.length.toLocaleString()} chars).`
          )
        : "";
      renderEarningsTranscriptMeta(tr, switchNote);
      return;
    }
  } catch (err) {
    console.warn("loadCachedEarningsTranscript failed", err);
  }
  if (!quarterKey) {
    renderTranscriptQuarterSelector(null);
    metaEl.innerHTML = "";
  }
}

function resetTranscriptFetchUi() {
  if (state.transcriptTimer) {
    clearInterval(state.transcriptTimer);
    state.transcriptTimer = null;
  }
  state.transcriptFetching = false;
  const btnFetch = $("btnFetchTranscript");
  const btnForce = $("btnForceTranscript");
  const selMode = $("earningsTranscriptMode");
  const selQ = $("earningsTranscriptQuarter");
  if (btnFetch) {
    btnFetch.disabled = false;
    btnFetch.textContent = L("🎙 Actor 获取电话会", "🎙 Fetch via Actor");
  }
  if (btnForce) {
    btnForce.disabled = false;
    btnForce.textContent = L("↻ 强刷", "↻ Refresh");
  }
  if (selMode) {
    selMode.disabled = false;
  }
  if (selQ) {
    selQ.disabled = false;
  }
}

async function fetchEarningsTranscript(force = false) {
  if (!state.data || state.transcriptFetching) return;
  const sym = state.data.ticker;
  const mode = $("earningsTranscriptMode") ? $("earningsTranscriptMode").value : "slices";
  const modeLabel = mode === "full"
    ? L("完整逐字稿", "full transcript")
    : L("AI 精选切片（6主题 + Q&A + QoQ）", "AI research slices (6 topics + Q&A + QoQ)");

  const btnFetch = $("btnFetchTranscript");
  const btnForce = $("btnForceTranscript");
  const selMode = $("earningsTranscriptMode");
  const selQ = $("earningsTranscriptQuarter");
  const metaEl = $("earningsTranscriptMeta");
  const activeBtn = force ? btnForce : btnFetch;
  const startMs = Date.now();

  state.transcriptFetching = true;
  if (btnFetch) btnFetch.disabled = true;
  if (btnForce) btnForce.disabled = true;
  if (selMode) selMode.disabled = true;
  if (selQ) selQ.disabled = true;

  const renderInFlight = (elapsedSec) => {
    if (activeBtn) {
      activeBtn.textContent = force
        ? L(`⏳ 强刷中… ${elapsedSec}s`, `⏳ Refreshing… ${elapsedSec}s`)
        : L(`⏳ 获取中… ${elapsedSec}s`, `⏳ Fetching… ${elapsedSec}s`);
    }
    if (metaEl) {
      const actionTxt = force
        ? L(
            `已启动强刷：跳过本地缓存，正在调用 Apify 云端 Actor 拉取 ${sym} 最新电话会${modeLabel}（约 10–30 秒）…`,
            `Force refresh started: bypassing local cache and running Apify Actor for ${sym} ${modeLabel} (~10–30s)…`
          )
        : L(
            `已启动获取：正在拉取 ${sym} 电话会${modeLabel}（优先读本地缓存，未命中则调用 Apify 云端 Actor，约 10–30 秒）…`,
            `Fetch started: loading ${sym} ${modeLabel} (local cache first, otherwise Apify Actor ~10–30s)…`
          );
      metaEl.innerHTML =
        `<div class="inline-loading-bar">` +
        `<div class="spinner"></div>` +
        `<span>${esc(actionTxt)} <strong>${elapsedSec}s</strong></span>` +
        `</div>`;
    }
  };

  renderInFlight(0);
  state.transcriptTimer = setInterval(() => {
    const sec = Math.floor((Date.now() - startMs) / 1000);
    renderInFlight(sec);
  }, 1000);

  showLoading(
    `[${sym}] ${L(
      `正在通过 Apify Actor 获取电话会${modeLabel}（预计 10–30 秒，命中缓存将秒级返回）...`,
      `Fetching earnings call ${modeLabel} via Apify Actor (~10–30s; instant if cached)...`
    )}`
  );
  try {
    const tr = await apiJson(
      `/api/stock/${encodeURIComponent(sym)}/earnings/transcript/fetch?lang=${encodeURIComponent(I18N.getLang())}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode,
          force,
          quarters: 2,
          max_tokens: 5000,
        }),
      }
    );
    if (state.data && state.data.ticker !== sym) return;
    const elapsedStr = ((Date.now() - startMs) / 1000).toFixed(1);
    state.earningsTranscript = tr;
    renderTranscriptQuarterSelector(tr);
    if (tr.paste_text) {
      $("earningsTranscriptInput").value = tr.paste_text;
    }
    const qCnt = (tr.quarters_available || []).length;
    const qHint = qCnt >= 2
      ? L(`（已缓存近 ${qCnt} 季，可在上方下拉框切换历史季补录卡片）`, ` (${qCnt} quarters cached; switch in dropdown above to backfill prior quarter)`)
      : "";
    const statusNote = tr.paste_text
      ? tr.cache_hit
        ? L(
            `✓ 已从本地缓存秒级加载 ${sym} ${tr.fiscal_quarter || ""} 电话会${mode === "full" ? "完整原文" : "精选切片"}（${tr.paste_text.length.toLocaleString()} 字符，耗时 ${elapsedStr}s，未消耗 Apify 调用）${qHint}。`,
            `✓ Loaded ${sym} ${tr.fiscal_quarter || ""} ${mode === "full" ? "full transcript" : "AI slices"} from local cache (${tr.paste_text.length.toLocaleString()} chars, ${elapsedStr}s, 0 Apify calls)${qHint}.`
          )
        : L(
            `✓ 已通过 Apify Actor 拉取完成并写入本地缓存（${sym} ${tr.fiscal_quarter || ""} · ${tr.paste_text.length.toLocaleString()} 字符 · 耗时 ${elapsedStr}s）${qHint}。`,
            `✓ Fetched via Apify Actor and cached locally (${sym} ${tr.fiscal_quarter || ""} · ${tr.paste_text.length.toLocaleString()} chars · ${elapsedStr}s)${qHint}.`
          )
      : "";
    renderEarningsTranscriptMeta(tr, statusNote);
    if (tr.warnings && tr.warnings.length) {
      showAlert(tr.warnings, "warn");
    } else if (statusNote) {
      showAlert([statusNote], "ok");
    }
  } catch (err) {
    if (state.data && state.data.ticker === sym) {
      const errMsg = `${L("通过 Actor 获取电话会失败：", "Failed to fetch transcript via Actor: ")}${err.message}`;
      if (metaEl) {
        metaEl.innerHTML = `<div class="banner banner-err" style="margin:0;padding:8px 10px;font-size:12.5px;">${esc(errMsg)}</div>`;
      }
      showAlert([errMsg], "err");
    }
  } finally {
    resetTranscriptFetchUi();
    hideLoading();
  }
}

function renderEarningsTranscriptMeta(tr, statusNote = "") {
  const metaEl = $("earningsTranscriptMeta");
  if (!metaEl) return;
  if (!tr || tr.status === "not_cached") {
    metaEl.innerHTML = "";
    return;
  }
  const bits = [];
  const cov = TRANSCRIPT_COVERAGE_META[tr.coverage_level] || TRANSCRIPT_COVERAGE_META.not_found;
  bits.push(`<span class="badge ${cov.cls}">🎙 ${esc(L(cov.zh, cov.en))}</span>`);
  if (tr.is_latest_quarter === false) {
    bits.push(
      `<span class="badge b-warn" title="${esc(L("生成 Prompt 或一键生成卡片时，将自动屏蔽最新季 8-K 原文以防串季", "Latest quarter 8-K press release is automatically isolated when generating a historical card"))}">🕒 ${L("历史季补录（防串季）", "Historical Backfill")}</span>`
    );
  }
  if (tr.fiscal_quarter) {
    bits.push(`<span class="badge b-info">${esc(tr.fiscal_quarter)}${tr.call_date ? ` · ${esc(tr.call_date)}` : ""}</span>`);
  } else if (tr.call_date) {
    bits.push(`<span class="badge b-info">${esc(tr.call_date)}</span>`);
  }
  if (tr.primary_source) {
    bits.push(`<span class="badge">${L("来源", "Source")}: ${esc(tr.primary_source)}</span>`);
  }
  if (tr.word_count) {
    const qaBit = tr.qa_exchange_count ? ` · ${tr.qa_exchange_count} ${L("轮问答", "Q&A")}` : "";
    bits.push(`<span class="badge">${tr.word_count.toLocaleString()} ${L("词", "words")}${qaBit}</span>`);
  }
  if (tr.llm_pack_tokens && tr.mode === "slices") {
    bits.push(`<span class="badge b-info">~${tr.llm_pack_tokens.toLocaleString()} tokens</span>`);
  }
  if (tr.sec_aligned) {
    bits.push(`<span class="badge b-ok">${L("SEC 8-K 已对齐", "SEC 8-K Aligned")}</span>`);
  }
  if (tr.qoq_tone_verdict && QOQ_TONE_META[tr.qoq_tone_verdict]) {
    const tm = QOQ_TONE_META[tr.qoq_tone_verdict];
    bits.push(`<span class="badge ${tm.cls}">${esc(L(tm.zh, tm.en))}</span>`);
  }
  if (tr.fetched_at) {
    bits.push(
      `<span class="badge ${tr.cache_hit ? "b-ok" : "b-info"}">${tr.cache_hit ? L("本地缓存", "Cached") : L("刚刚拉取", "Fetched")} · ${esc(tr.fetched_at.slice(0, 16).replace("T", " "))} UTC</span>`
    );
  }
  const srcUrl = safeUrl(tr.transcript_url);
  if (srcUrl) {
    bits.push(
      `<a class="badge b-info" href="${esc(srcUrl)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">🔗 ${L("查看原文链接", "Source Link")}</a>`
    );
  }
  let html = `<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">${bits.join("")}</div>`;
  if (statusNote) {
    html += `<div class="banner banner-ok" style="margin-top:6px;margin-bottom:0;padding:7px 10px;font-size:12.5px;">${esc(statusNote)}</div>`;
  }
  if (tr.warnings && tr.warnings.length) {
    html += `<div class="banner banner-warn" style="margin-top:6px;margin-bottom:0;padding:8px 10px;font-size:12.5px;">${esc(tr.warnings.join("；"))}</div>`;
  }
  metaEl.innerHTML = html;
}

async function loadCachedEarningsDraft(ticker) {
  state.earningsDraft = null;
  try {
    const r = await fetch(`/api/stock/${encodeURIComponent(ticker)}/earnings/draft?cached_only=true`);
    if (!r.ok) return;
    const draft = await r.json();
    if (draft && draft.source !== "not_cached" && (draft.accession || (draft.surprises && draft.surprises.length))) {
      state.earningsDraft = draft;
      renderEarningsDraft(draft);
      return;
    }
  } catch (err) {
    console.warn("loadCachedEarningsDraft failed", err);
  }
  $("earningsDraftMeta").innerHTML = `<span class="muted" style="font-size:13px;">${L("该标的尚未拉取过 8-K 草稿，点击右上角「📥 拉取最新官方 8-K」抓取后将自动持久化保存至本地数据库。", "No cached 8-K/6-K draft yet. Click 'Fetch Official 8-K' above to download and save it locally.")}</span>`;
  $("earningsSurpriseWrap").innerHTML = "";
}

function resetInlineLlmUi() {
  if (state.earningsLlmTimer) {
    clearInterval(state.earningsLlmTimer);
    state.earningsLlmTimer = null;
  }
  if (state.promptLlmTimer) {
    clearInterval(state.promptLlmTimer);
    state.promptLlmTimer = null;
  }
  state.earningsLlmGenerating = false;
  state.promptLlmGenerating = false;
  const eBtn = $("btnGenerateEarningsLLM");
  if (eBtn) {
    eBtn.disabled = !state.llmConfigured;
    eBtn.textContent = L("✨ 本机 LLM 一键生成", "✨ Generate via Local LLM");
  }
  const pBtn = $("btnGeneratePromptLLM");
  if (pBtn) {
    pBtn.disabled = !state.llmConfigured;
    pBtn.textContent = L("✨ 本机 LLM 一键生成", "✨ Generate via Local LLM");
  }
  const dBtn = $("btnFetchDraft");
  if (dBtn) {
    dBtn.disabled = false;
    dBtn.textContent = L("📥 拉取最新官方 8-K", "📥 Fetch Official 8-K");
  }
}

async function fetchEarningsDraft(force = false) {
  if (!state.data) return;
  const sym = state.data.ticker;
  const btn = $("btnFetchDraft");
  const statusEl = $("earningsActionStatus");
  const startMs = Date.now();
  if (btn) {
    btn.disabled = true;
    btn.textContent = L("⏳ 拉取中…", "⏳ Fetching…");
  }
  if (statusEl) {
    statusEl.innerHTML =
      `<div class="inline-loading-bar"><div class="spinner"></div><span>${esc(
        L(
          `正在拉取 ${sym} SEC 官方 8-K/6-K 财报新闻稿与业绩预期差…`,
          `Fetching official SEC 8-K/6-K press release & surprises for ${sym}…`
        )
      )}</span></div>`;
  }
  showLoading(`[${sym}] 正在拉取 SEC 官方 8-K/6-K 财报新闻稿与盈利预期差...`);
  try {
    const r = await fetch(`/api/stock/${encodeURIComponent(sym)}/earnings/draft?force=${force}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}（如刚更新代码请重启 uvicorn）`);
    const draft = await r.json();
    if (state.data && state.data.ticker !== sym) return;
    const elapsedStr = ((Date.now() - startMs) / 1000).toFixed(1);
    state.earningsDraft = draft;
    renderEarningsDraft(draft);
    if (statusEl) {
      statusEl.innerHTML = `<div class="banner banner-ok" style="margin:0;padding:7px 10px;font-size:12.5px;">${esc(
        L(
          `✓ 已拉取 ${sym} 官方财报草稿并保存至本地（耗时 ${elapsedStr}s）。`,
          `✓ Fetched and cached ${sym} official earnings draft (${elapsedStr}s).`
        )
      )}</div>`;
    }
  } catch (err) {
    const msg = `${L("拉取官方财报草稿失败：", "Failed to fetch official earnings draft: ")}${err.message}`;
    if (statusEl) {
      statusEl.innerHTML = `<div class="banner banner-err" style="margin:0;padding:7px 10px;font-size:12.5px;">${esc(msg)}</div>`;
    }
    showAlert([msg], "err");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = L("📥 拉取最新官方 8-K", "📥 Fetch Official 8-K");
    }
    hideLoading();
  }
}

function renderEarningsDraft(draft) {
  const metaEl = $("earningsDraftMeta");
  const surpWrap = $("earningsSurpriseWrap");
  if (!draft) {
    metaEl.innerHTML = "";
    surpWrap.innerHTML = "";
    return;
  }
  const bits = [];
  if (draft.form && draft.filing_date) {
    bits.push(`<span class="badge b-ok">SEC ${esc(draft.form)} · ${L("披露日", "Filed")} ${esc(draft.filing_date)}</span>`);
  }
  if (draft.period_end) bits.push(`<span class="badge">${L("报告期末", "Period End")} ${esc(draft.period_end)}</span>`);
  if (draft.press_char_count) bits.push(`<span class="badge b-info">${L("新闻稿正文", "Release")} ${draft.press_char_count.toLocaleString()} ${L("字", "chars")}</span>`);
  if (draft.fetched_at) {
    const isCached = (draft.source || "").includes("cached");
    bits.push(`<span class="badge ${isCached ? "b-ok" : "b-info"}">${isCached ? L("已入库缓存", "Cached") : L("刚刚拉取", "Fetched")} · ${esc(draft.fetched_at.slice(0, 16).replace("T", " "))} UTC</span>`);
  }
  const relUrl = safeUrl(draft.release_url);
  if (relUrl) {
    bits.push(`<a class="badge b-info" href="${esc(relUrl)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">🔗 ${L("查看 SEC 官方原文", "Open Official SEC Release")}</a>`);
  }
  let html = `<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">${bits.join("")}</div>`;
  if (draft.warnings?.length) {
    html += `<div class="banner banner-warn" style="margin-top:8px;margin-bottom:0;">${esc(draft.warnings.join("；"))}</div>`;
  }
  metaEl.innerHTML = html;

  const surps = draft.surprises || [];
  if (!surps.length) {
    surpWrap.innerHTML = `<div class="muted" style="padding:10px;font-size:13px;">暂无结构化 EPS/营收预期差记录。</div>`;
    return;
  }
  const rows = surps
    .slice(0, 4)
    .map((s) => {
      const spCls = s.eps_surprise_pct == null ? "" : s.eps_surprise_pct >= 0 ? "pos" : "neg";
      const rspCls = s.revenue_surprise_pct == null ? "" : s.revenue_surprise_pct >= 0 ? "pos" : "neg";
      return `<tr>
        <td>${esc(s.report_date || s.period || "N/A")}</td>
        <td class="num">${fmtNum(s.eps_actual, 2, "$")}</td>
        <td class="num">${fmtNum(s.eps_estimate, 2, "$")}</td>
        <td class="num ${spCls}"><strong>${fmtSignedPct(s.eps_surprise_pct, 2)}</strong></td>
        <td class="num">${s.revenue_actual != null ? fmtMusd(s.revenue_actual) : "N/A"}</td>
        <td class="num">${s.revenue_estimate != null ? fmtMusd(s.revenue_estimate) : "N/A"}</td>
        <td class="num ${rspCls}"><strong>${fmtSignedPct(s.revenue_surprise_pct, 2)}</strong></td>
        <td class="muted" style="font-size:12.5px;">${esc(s.source)}</td>
      </tr>`;
    })
    .join("");
  surpWrap.innerHTML = `<table><thead><tr><th>报告期/日期</th><th class="num">EPS 实际</th><th class="num">EPS 预期</th><th class="num">EPS Surprise</th><th class="num">营收实际($M)</th><th class="num">营收预期($M)</th><th class="num">营收 Surprise</th><th>来源</th></tr></thead><tbody>${rows}</tbody></table>`;
}

async function buildEarningsPrompt() {
  if (!state.data) return;
  const sym = state.data.ticker;
  const ctx = getSelectedTranscriptContext();
  const statusEl = $("earningsActionStatus");
  const task = startInlineTask({
    btn: $("btnBuildEarningsPrompt"),
    statusEl,
    busyLabel: L("拼装中", "Building"),
    statusText: L(
      `正在拼装 ${sym}${ctx.is_historical_quarter && ctx.target_quarter ? ` ${ctx.target_quarter}` : ""} 防幻觉财报对比 Prompt（如未缓存 8-K 将先自动拉取）…`,
      `Building anti-hallucination earnings prompt for ${sym} (fetching 8-K if not cached)…`
    ),
  });
  showLoading(`[${sym}] ${L("正在拼装防幻觉财报对比 Prompt...", "Building anti-hallucination earnings prompt...")}`);
  try {
    const res = await apiJson(`/api/stock/${encodeURIComponent(sym)}/earnings/prompt?lang=${encodeURIComponent(I18N.getLang())}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        transcript_text: $("earningsTranscriptInput").value,
        force_refresh_draft: false,
        ...ctx,
      }),
    });
    if (state.data && state.data.ticker !== sym) return;
    state.earningsDraft = res.draft;
    renderEarningsDraft(res.draft);
    $("earningsPromptOutput").value = res.prompt_markdown || "";
    task.finishBanner(
      ctx.is_historical_quarter
        ? L(
            `✓ 已拼装 ${sym} ${ctx.target_quarter} 历史季防幻觉 Prompt（已隔离最新季 8-K，${res.char_count.toLocaleString()} 字符，耗时 ${task.elapsedStr()}s）。`,
            `✓ Built historical earnings prompt for ${sym} ${ctx.target_quarter} (latest 8-K isolated, ${res.char_count.toLocaleString()} chars, ${task.elapsedStr()}s).`
          )
        : L(
            `✓ 已拼装 ${sym} 最新季防幻觉 Prompt（${res.char_count.toLocaleString()} 字符${res.has_prev_baseline ? ` · 已内嵌上季基线 ${res.prev_quarter_label}` : ""}，耗时 ${task.elapsedStr()}s）。`,
            `✓ Built latest earnings prompt for ${sym} (${res.char_count.toLocaleString()} chars${res.has_prev_baseline ? ` · embedded prior baseline ${res.prev_quarter_label}` : ""}, ${task.elapsedStr()}s).`
          ),
      "ok"
    );
  } catch (err) {
    const errMsg = `${L("生成财报 Prompt 失败：", "Failed to build earnings prompt: ")}${err.message}`;
    task.finishBanner(errMsg, "err");
    showAlert([errMsg], "err");
  } finally {
    task.stop(L("📋 生成防幻觉财报 Prompt", "📋 Build Earnings Prompt"));
    hideLoading();
  }
}

async function generateEarningsCardViaLLM() {
  if (!state.data || state.earningsLlmGenerating) return;
  const sym = state.data.ticker;
  const ctx = getSelectedTranscriptContext();
  const btn = $("btnGenerateEarningsLLM");
  const statusEl = $("earningsActionStatus");
  const modelName = state.llmModel || "OpenAI";
  const startMs = Date.now();

  state.earningsLlmGenerating = true;
  if (btn) btn.disabled = true;

  const qTag = ctx.is_historical_quarter && ctx.target_quarter ? ` ${ctx.target_quarter}` : "";
  const renderGenerating = (sec) => {
    if (btn) btn.textContent = L(`⏳ 生成中… ${sec}s`, `⏳ Generating… ${sec}s`);
    if (statusEl) {
      const txt = L(
        `已启动本机 LLM（${modelName}）：正在生成 ${sym}${qTag} 结构化财报对比卡片并自动存档（通常 10–35 秒）…`,
        `Local LLM (${modelName}) running: generating and archiving structured earnings card for ${sym}${qTag} (~10–35s)…`
      );
      statusEl.innerHTML =
        `<div class="inline-loading-bar"><div class="spinner"></div><span>${esc(txt)} <strong>${sec}s</strong></span></div>`;
    }
  };
  renderGenerating(0);
  state.earningsLlmTimer = setInterval(() => {
    renderGenerating(Math.floor((Date.now() - startMs) / 1000));
  }, 1000);

  showLoading(`[${sym}] ${L(`正在调用本机 LLM (${modelName}) 生成财报对比卡片（约 10–30 秒）...`, `Generating earnings card via local LLM (${modelName}, ~10–30s)...`)}`);
  try {
    const res = await apiJson(`/api/stock/${encodeURIComponent(sym)}/earnings/generate-llm?lang=${encodeURIComponent(I18N.getLang())}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        transcript_text: $("earningsTranscriptInput").value,
        force_refresh_draft: false,
        ...ctx,
      }),
    });
    if (state.data && state.data.ticker !== sym) return;
    const elapsedStr = ((Date.now() - startMs) / 1000).toFixed(1);
    const msgs = [
      L(
        `✓ 已通过本机 LLM (${res.model_used}) 生成并存档 ${sym} 财报对比卡片（耗时 ${elapsedStr}s，请查看下方已存档卡片）！` +
          (res.parse_warning ? "（JSON 未完全规范，已按 Markdown 存档）" : ""),
        `✓ Generated and archived ${sym} earnings card via local LLM (${res.model_used}, ${elapsedStr}s). See archived cards below.` +
          (res.parse_warning ? " (Saved as Markdown fallback)" : "")
      ),
    ];
    if (res.duplicate_warning) msgs.push(res.duplicate_warning);
    const cls = res.duplicate_warning ? "banner-warn" : "banner-ok";
    if (statusEl) {
      statusEl.innerHTML = `<div class="banner ${cls}" style="margin:0;padding:8px 10px;font-size:12.5px;">${esc(msgs.join(" "))}</div>`;
    }
    showAlert(msgs, res.duplicate_warning ? "warn" : "ok");
    await loadEarningsCards(sym);
  } catch (err) {
    if (state.data && state.data.ticker === sym) {
      const errMsg = `${L("本机 LLM 生成失败（可改用手工复制 Prompt 模式）：", "Local LLM generation failed (use manual Prompt copy instead): ")}${err.message}`;
      if (statusEl) {
        statusEl.innerHTML = `<div class="banner banner-err" style="margin:0;padding:8px 10px;font-size:12.5px;">${esc(errMsg)}</div>`;
      }
      showAlert([errMsg], "err");
    }
  } finally {
    if (state.earningsLlmTimer) {
      clearInterval(state.earningsLlmTimer);
      state.earningsLlmTimer = null;
    }
    state.earningsLlmGenerating = false;
    if (btn) {
      btn.disabled = !state.llmConfigured;
      btn.textContent = L("✨ 本机 LLM 一键生成", "✨ Generate via Local LLM");
    }
    hideLoading();
  }
}

async function savePastedEarningsCard() {
  if (!state.data) return;
  const raw = $("earningsCardPasteInput").value.trim();
  if (!raw) return;
  const sym = state.data.ticker;
  const ctx = getSelectedTranscriptContext();
  try {
    const res = await apiJson(`/api/stock/${encodeURIComponent(sym)}/earnings/cards`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        raw_content: raw,
        fiscal_quarter: $("earningsQuarterOverride").value.trim() || (ctx.is_historical_quarter ? (ctx.target_quarter || "") : ""),
        period_end: ctx.is_historical_quarter ? ctx.target_period_end : (state.earningsDraft?.period_end || null),
        report_date: ctx.is_historical_quarter ? ctx.target_call_date : (state.earningsDraft?.filing_date || null),
        prompt_snapshot: $("earningsPromptOutput").value,
        source_accession: ctx.is_historical_quarter ? null : (state.earningsDraft?.accession || null),
      }),
    });
    $("earningsCardPasteInput").value = "";
    $("earningsQuarterOverride").value = "";
    const msgs = [
      res.structured_parsed
        ? "财报对比卡片已成功解析为结构化卡片并存档！"
        : "未检测到标准 JSON，已自动按 Markdown 文本卡片存档。",
    ];
    if (res.duplicate_warning) msgs.push(res.duplicate_warning);
    showAlert(msgs, res.duplicate_warning ? "warn" : "ok");
    await loadEarningsCards(sym);
  } catch (err) {
    showAlert([`保存财报对比卡片失败：${err.message}`], "err");
  }
}

async function loadEarningsCards(ticker) {
  try {
    const r = await fetch(`/api/stock/${encodeURIComponent(ticker)}/earnings/cards`);
    state.earningsCards = await r.json();
    renderEarningsCards();
  } catch (err) {
    console.warn("loadEarningsCards failed", err);
  }
}

window.deleteEarningsCard = async function (cardId) {
  try {
    await apiJson(`/api/earnings/cards/${cardId}`, { method: "DELETE" });
    if (state.data) loadEarningsCards(state.data.ticker);
  } catch (err) {
    showAlert([`删除财报卡片失败：${err.message}`], "err");
  }
};

function renderSingleEarningsCardHtml(rec) {
  const vm = VERDICT_META[rec.overall_verdict] || VERDICT_META.mixed;
  const c = rec.card;
  if (!c) {
    return `<div class="ecard">
      <div class="ecard-head">
        <strong>${esc(rec.fiscal_quarter)} <span class="muted" style="font-weight:400;">(${esc(rec.report_date || rec.created_at.slice(0, 10))})</span></strong>
        <span style="display:flex;gap:6px;align-items:center;">
          <span class="badge ${vm.cls}">${esc(vm.label)}</span>
          <button class="btn btn-sm" onclick="deleteEarningsCard(${rec.id})">删</button>
        </span>
      </div>
      <pre style="white-space:pre-wrap;font-family:inherit;font-size:14px;">${esc(rec.raw_markdown)}</pre>
    </div>`;
  }

  const kpiRows = (c.kpi_scorecard || [])
    .map((k) => {
      const bmCls = k.beat_miss === "beat" ? "b-ok" : k.beat_miss === "miss" ? "b-err" : "b-info";
      const bmTxt = k.beat_miss === "beat" ? "Beat" : k.beat_miss === "miss" ? "Miss" : k.beat_miss === "meet" ? "符合" : "-";
      return `<tr>
        <td><strong>${esc(k.metric)}</strong></td>
        <td class="num">${esc(k.actual)}</td>
        <td class="num muted">${esc(k.consensus)}</td>
        <td class="num">${esc(k.yoy)}</td>
        <td><span class="badge ${bmCls}">${bmTxt}</span></td>
        <td style="white-space:normal;">${esc(k.note)}</td>
      </tr>`;
    })
    .join("");

  const g = c.guidance_delta || {};
  const gCls = g.full_year_change === "raised" ? "banner-ok" : g.full_year_change === "lowered" ? "banner-err" : "banner-warn";

  const quotesHtml = (c.management_quotes || [])
    .map(
      (q) => `<div class="quote-box">
        <div><span class="badge b-info">${esc(q.topic)}</span> <strong>${esc(q.speaker || "管理层")}</strong>：${esc(q.summary_zh)}</div>
        ${q.quote_en ? `<div class="q-en">“${esc(q.quote_en)}”</div>` : ""}
      </div>`
    )
    .join("");

  const diff = c.vs_prev_quarter || {};
  const impList = (diff.incremental_improvements || []).map((x) => `<li>${esc(x)}</li>`).join("") || "<li class='muted'>无</li>";
  const regList = (diff.regressions_or_risks || []).map((x) => `<li>${esc(x)}</li>`).join("") || "<li class='muted'>无</li>";

  return `<div class="ecard">
    <div class="ecard-head">
      <div>
        <strong style="font-size:16px;">${esc(rec.fiscal_quarter)}</strong>
        <span class="muted" style="margin-left:8px;font-size:13px;">期末 ${esc(rec.period_end || "-")} · 披露 ${esc(rec.report_date || rec.created_at.slice(0, 10))}</span>
      </div>
      <span style="display:flex;gap:6px;align-items:center;">
        <span class="badge ${vm.cls}">${esc(vm.label)}</span>
        <span class="badge">管理层语气: ${esc(diff.tone_shift || "中性")}</span>
        <button class="btn btn-sm" onclick="deleteEarningsCard(${rec.id})">删</button>
      </span>
    </div>
    ${c.one_line_takeaway ? `<div class="banner banner-ok" style="margin-bottom:10px;"><strong>核心结论：</strong>${esc(c.one_line_takeaway)}</div>` : ""}
    ${kpiRows ? `<div class="table-wrap" style="margin-bottom:10px;"><table><thead><tr><th>核心 KPI</th><th class="num">实际</th><th class="num">预期</th><th class="num">YoY</th><th>表现</th><th>备注</th></tr></thead><tbody>${kpiRows}</tbody></table></div>` : ""}
    <div class="banner ${gCls}" style="margin-bottom:10px;">
      <strong>指引变化（${esc(GUIDE_CHANGE_ZH[g.full_year_change] || g.full_year_change || "无")}）：</strong>${esc(g.summary || "")}
      ${g.next_quarter_rev || g.next_quarter_margin ? `<div style="margin-top:4px;font-size:13px;">下季营收指引：${esc(g.next_quarter_rev || "-")} &nbsp;|&nbsp; 毛利率/利润率指引：${esc(g.next_quarter_margin || "-")}</div>` : ""}
    </div>
    ${quotesHtml ? `<h3 style="color:var(--cyan);margin-bottom:6px;">管理层原话摘录（利润率 / CapEx / 需求）</h3>${quotesHtml}` : ""}
    <div class="diff-grid">
      <div class="diff-col" style="background:var(--banner-ok-bg); color:var(--banner-ok-txt);">
        <strong>▲ 较上季度增量改善</strong>
        <ul>${impList}</ul>
      </div>
      <div class="diff-col" style="background:var(--banner-err-bg); color:var(--banner-err-txt);">
        <strong>▼ 较上季度退步与新风险</strong>
        <ul>${regList}</ul>
      </div>
    </div>
  </div>`;
}

function renderEarningsCards() {
  const cards = state.earningsCards || [];
  const selA = $("selCompareA");
  const selB = $("selCompareB");
  const box = $("earningsCardsContainer");

  const opts = cards.map((c) => `<option value="${c.id}">${esc(c.fiscal_quarter)} (${esc(c.report_date || c.created_at.slice(0, 10))})</option>`).join("");
  selA.innerHTML = opts;
  selB.innerHTML = opts;
  if (cards.length >= 2) selB.value = String(cards[1].id);

  if (!cards.length) {
    box.innerHTML = `<div class="muted" style="padding:18px;text-align:center;">${L("暂无已存档的财报对比卡片。请点击上方「生成防幻觉财报 Prompt」或「本机 LLM 一键生成」。", "No archived earnings cards yet. Click 'Build Earnings Prompt' or 'Generate via Local LLM' above.")}</div>`;
    return;
  }

  if (state.compareMode && cards.length >= 2) {
    const cA = cards.find((c) => String(c.id) === selA.value) || cards[0];
    const cB = cards.find((c) => String(c.id) === selB.value) || cards[1];
    box.innerHTML = `<div class="ecard-compare-grid">${renderSingleEarningsCardHtml(cA)}${renderSingleEarningsCardHtml(cB)}</div>`;
  } else {
    box.innerHTML = cards.map((rec) => renderSingleEarningsCardHtml(rec)).join("");
  }
}

// ---------------------------------------------------------------------------
// Tab 5: Ecosystem Radar (Manual Sync, Star, Soft-Delete, 7d/15d Retention)
// ---------------------------------------------------------------------------

const REL_META = {
  self: { cls: "b-ok", label: "📌 本标的" },
  supplier: { cls: "b-violet", label: "上游" },
  customer: { cls: "b-info", label: "下游" },
  competitor: { cls: "b-warn", label: "竞品" },
  peer: { cls: "b-info", label: "同行" },
};

async function loadEcosystem(ticker) {
  const sym = ticker || state.data?.ticker;
  if (!sym) return;
  const rel = $("ecoFilterRel").value;
  const itype = $("ecoFilterType").value;
  const srcFilter = $("ecoFilterSource").value;
  const limit = $("ecoLimitSelect").value;
  const starred = $("ecoFilterStarred").checked;
  try {
    const r = await fetch(
      `/api/stock/${encodeURIComponent(sym)}/ecosystem?relation=${encodeURIComponent(rel)}&item_type=${encodeURIComponent(itype)}&source_filter=${encodeURIComponent(srcFilter)}&starred_only=${starred}&limit=${encodeURIComponent(limit)}`
    );
    if (!r.ok) {
      $("ecoItemsList").innerHTML = `<div class="banner banner-err">加载生态接口失败 (HTTP ${r.status})：请确认后端 uvicorn 已重启加载最新代码。</div>`;
      return;
    }
    state.ecosystem = await r.json();
    renderEcosystem(state.ecosystem);
  } catch (err) {
    console.warn("loadEcosystem failed", err);
  }
}

async function syncEcosystemCurrent(force = false, triggerBtn = null) {
  if (!state.data || state.ecoSyncing) return;
  const sym = state.data.ticker;
  state.ecoSyncing = true;
  const activeBtn = triggerBtn || $("btnSyncEco");
  const otherBtns = [$("btnSyncEco"), $("btnSyncAllEco"), $("btnSaveEcoMap")].filter((el) => el && el !== activeBtn);
  const task = startInlineTask({
    btn: activeBtn,
    disableEls: otherBtns,
    statusEl: $("ecoActionStatus"),
    busyLabel: L("同步中", "Syncing"),
    statusText: L(
      `已启动同步：正在抓取 ${sym} 上下游与竞争对手新闻、Seeking Alpha RSS、近期 SEC 财报摘要及中文标题（约 10–30 秒）…`,
      `Sync started: fetching ${sym} supply-chain & competitor news, Seeking Alpha RSS, and SEC filings (~10–30s)…`
    ),
  });
  showLoading(`[${sym}] 正在抓取上下游与竞争对手新闻、Seeking Alpha RSS、近期 SEC 财报摘要及中文标题...`);
  try {
    const r = await fetch(`/api/stock/${encodeURIComponent(sym)}/ecosystem/sync?force=${force}`, { method: "POST" });
    if (!r.ok) throw new Error(`HTTP ${r.status}（请确认后端 uvicorn 已重启加载 Phase 2 路由）`);
    const res = await r.json();
    const okMsg = L(
      `✓ ${sym} 生态同步完成（耗时 ${task.elapsedStr()}s）：覆盖 ${res.related_count} 家关联公司，新增 ${res.inserted} 条，去重跳过 ${res.skipped} 条，自动清理过期未标星 ${res.pruned_unstarred} 条（当前保留窗口 ${res.effective_retention_days} 天）。`,
      `✓ ${sym} ecosystem synced (${task.elapsedStr()}s): ${res.related_count} companies, +${res.inserted} new, ${res.skipped} skipped, ${res.pruned_unstarred} expired pruned (${res.effective_retention_days}d window).`
    );
    task.finishBanner(okMsg, "ok");
    showAlert([okMsg], "ok");
    await loadEcosystem(sym);
  } catch (err) {
    const errMsg = `${L("生态同步失败：", "Ecosystem sync failed: ")}${err.message}`;
    task.finishBanner(errMsg, "err");
    showAlert([errMsg], "err");
  } finally {
    state.ecoSyncing = false;
    task.stop(
      activeBtn === $("btnSaveEcoMap")
        ? L("💾 保存图谱并立即同步", "💾 Save Graph & Sync")
        : L("🔄 手动同步当前标的", "🔄 Sync Current Ticker")
    );
    hideLoading();
  }
}

async function syncEcosystemAllWatchlist() {
  if (state.ecoSyncing) return;
  state.ecoSyncing = true;
  const task = startInlineTask({
    btn: $("btnSyncAllEco"),
    disableEls: [$("btnSyncEco"), $("btnSaveEcoMap")],
    statusEl: $("ecoActionStatus"),
    busyLabel: L("全量同步", "Syncing All"),
    statusText: L(
      "已启动观察池全量同步：正在依次抓取全部观察池标的的上下游与竞品生态（通常 30–120 秒，请耐心等待）…",
      "Full watchlist sync started: fetching supply-chain & competitor updates for every watchlist ticker (~30–120s)…"
    ),
  });
  showLoading("正在同步观察池中全部标的的上下游与竞品生态（请稍候）...");
  try {
    const r = await fetch("/api/ecosystem/sync-watchlist", { method: "POST" });
    if (!r.ok) throw new Error(`HTTP ${r.status}（请确认后端 uvicorn 已重启）`);
    const res = await r.json();
    const okMsg = L(
      `✓ 已完成 ${res.synced_count} 个观察池标的的生态动态同步（耗时 ${task.elapsedStr()}s）！`,
      `✓ Synced ecosystem updates for ${res.synced_count} watchlist tickers (${task.elapsedStr()}s).`
    );
    task.finishBanner(okMsg, "ok");
    showAlert([okMsg], "ok");
    if (state.data) await loadEcosystem(state.data.ticker);
  } catch (err) {
    const errMsg = `${L("全量同步失败：", "Watchlist sync failed: ")}${err.message}`;
    task.finishBanner(errMsg, "err");
    showAlert([errMsg], "err");
  } finally {
    state.ecoSyncing = false;
    task.stop(L("🌐 同步全部观察池", "🌐 Sync All Watchlist"));
    hideLoading();
  }
}

async function saveEcosystemMap() {
  if (!state.data || state.ecoSyncing) return;
  const parseList = (id) =>
    $(id)
      .value.split(/[\s,]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
  const payload = {
    suppliers: parseList("ecoSuppliers"),
    customers: parseList("ecoCustomers"),
    competitors: parseList("ecoCompetitors"),
    taiwan_supply_codes: parseList("ecoTaiwanCodes"),
  };
  const btn = $("btnSaveEcoMap");
  if (btn) btn.disabled = true;
  try {
    await apiJson(`/api/stock/${encodeURIComponent(state.data.ticker)}/ecosystem/map`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    await syncEcosystemCurrent(true, btn);
  } catch (err) {
    if (btn) btn.disabled = false;
    const errMsg = `${L("保存生态图谱失败：", "Failed to save ecosystem graph: ")}${err.message}`;
    if ($("ecoActionStatus")) {
      $("ecoActionStatus").innerHTML = `<div class="banner banner-err" style="margin:0;padding:7px 10px;font-size:12.5px;">${esc(errMsg)}</div>`;
    }
    showAlert([errMsg], "err");
  }
}

window.toggleEcoStar = async function (itemId, nextStar) {
  try {
    await apiJson(`/api/ecosystem/items/${itemId}/star`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ starred: nextStar }),
    });
    if (state.data) loadEcosystem(state.data.ticker);
  } catch (err) {
    showAlert([`更新重点标记失败：${err.message}`], "err");
  }
};

window.deleteEcoItem = async function (itemId) {
  try {
    await apiJson(`/api/ecosystem/items/${itemId}`, { method: "DELETE" });
    if (state.data) loadEcosystem(state.data.ticker);
  } catch (err) {
    showAlert([`删除生态条目失败：${err.message}`], "err");
  }
};

function renderEcosystem(eco) {
  if (!eco) return;
  const m = eco.ecosystem_map || {};
  $("ecoSuppliers").value = (m.suppliers || []).join(",");
  $("ecoCustomers").value = (m.customers || []).join(",");
  $("ecoCompetitors").value = (m.competitors || []).join(",");
  $("ecoTaiwanCodes").value = (m.taiwan_supply_codes || []).join(",");

  const st = eco.stats || {};
  const lastSync = eco.last_synced_at ? eco.last_synced_at.slice(0, 16).replace("T", " ") + " UTC" : L("尚未同步", "Not synced yet");
  $("ecoStatsLine").textContent = L(
    `上次同步: ${lastSync} · 当前展示 ${st.shown_count || 0} / 总计 ${st.total_active || 0} 条（本标的 ${st.self_count || 0} · SA ${st.sa_count || 0} · ⭐ 重点 ${st.starred_count || 0} · 财报 ${st.earnings_count || 0}）`,
    `Last sync: ${lastSync} · Showing ${st.shown_count || 0} / ${st.total_active || 0} (Target ${st.self_count || 0} · SA ${st.sa_count || 0} · ⭐ Starred ${st.starred_count || 0} · Filings ${st.earnings_count || 0})`
  );
  $("ecoRetentionPill").textContent = L(
    `排序: 重点 → 本标的 → 财报/SA 优先 · 保留 ${st.effective_retention_days || 15} 天`,
    `Order: Starred → Target → Filings/SA · Retention ${st.effective_retention_days || 15}d`
  );

  const listBox = $("ecoItemsList");
  const items = eco.items || [];
  if (!items.length) {
    listBox.innerHTML = `<div class="muted" style="padding:24px;text-align:center;">${L("暂无生态动态，请点击右上角「🔄 手动同步当前标的」立即抓取。", "No ecosystem items yet. Click 'Sync Current Ticker' above to fetch.")}</div>`;
  } else {
    const relLabelEn = { self: "📌 Target", supplier: "Supplier", customer: "Customer", competitor: "Competitor", peer: "Peer" };
    listBox.innerHTML = items
      .map((it) => {
        const rm = REL_META[it.relation] || REL_META.competitor;
        const relTxt = isEn() ? (relLabelEn[it.relation] || it.relation) : rm.label;
        const isEarn = it.item_type === "earnings_filing";
        const isSelf = it.relation === "self";
        const isSA = (it.source || "").startsWith("Seeking Alpha");
        const typeBadge = isEarn
          ? `<span class="badge b-info">${L("📑 财报摘要", "📑 Earnings")}</span>`
          : `<span class="badge">${L("📰 资讯", "📰 News")}</span>`;
        const srcBadge = `<span class="badge ${isSA ? "b-warn" : ""}">${esc(it.source)}</span>`;
        const mainTitle = isEn() ? (it.title || it.title_zh) : (it.title_zh || it.title);
        const origTitle = !isEn() && it.title_zh && it.title_zh !== it.title ? `<div class="eco-sub">${esc(it.title)}</div>` : "";
        const pub = (it.published_at || "").slice(0, 16).replace("T", " ");
        const validHref = safeUrl(it.url);
        const titleEl = validHref
          ? `<a class="eco-title" href="${esc(validHref)}" target="_blank" rel="noopener noreferrer">${esc(mainTitle)}</a>`
          : `<span class="eco-title">${esc(mainTitle)}</span>`;

        return `<div class="eco-card ${it.is_starred ? "starred" : ""} ${isEarn ? "earnings-item" : isSelf ? "self-item" : ""}">
          <div class="eco-head">
            <div style="flex:1; min-width:260px;">
              <div class="eco-meta">
                <span class="badge ${rm.cls}">${relTxt} · ${esc(it.related_ticker)}</span>
                ${typeBadge}
                ${srcBadge}
                <span class="muted" style="font-size:12.5px;">${esc(pub)}</span>
              </div>
              <div>${titleEl}</div>
              ${origTitle}
              ${it.summary ? `<div class="eco-sub" style="margin-top:5px;white-space:pre-line;">${esc(it.summary)}</div>` : ""}
            </div>
            <div class="eco-actions">
              <button class="btn btn-sm btn-star ${it.is_starred ? "active" : ""}" onclick="toggleEcoStar(${it.id}, ${!it.is_starred})" title="${esc(it.is_starred ? L("取消重点（将恢复自动过期）", "Unstar (subject to adaptive pruning)") : L("标记重点（置顶、永久保留且优先注入 Prompt）", "Star to pin permanently and prioritize in Prompts"))}">
                ${it.is_starred ? L("★ 已标重点", "★ Starred") : L("☆ 标重点", "☆ Star")}
              </button>
              <button class="btn btn-sm" onclick="deleteEcoItem(${it.id})" title="${esc(L("手工删除（后续定期抓取不会复活）", "Soft-delete (never resurrected by future syncs)"))}">${L("🗑 删", "🗑 Del")}</button>
            </div>
          </div>
        </div>`;
      })
      .join("");
  }

  // Taiwan monthly supply chain table
  const tw = eco.taiwan_supply || [];
  const twPanel = $("ecoTaiwanPanel");
  if (!tw.length) {
    twPanel.style.display = "none";
  } else {
    twPanel.style.display = "block";
    $("ecoTaiwanTable").querySelector("tbody").innerHTML = tw
      .map((r) => {
        const yoyCls = r.yoy_pct == null ? "" : r.yoy_pct >= 0 ? "pos" : "neg";
        const momCls = r.mom_pct == null ? "" : r.mom_pct >= 0 ? "pos" : "neg";
        return `<tr>
          <td><strong>${esc(r.code)}</strong></td>
          <td>${esc(r.name)}</td>
          <td class="muted">${esc(r.role)}</td>
          <td>${esc(r.month || "-")}</td>
          <td class="num">${fmtNum(r.revenue_ntd_b, 2)}</td>
          <td class="num ${momCls}">${fmtSignedPct(r.mom_pct)}</td>
          <td class="num ${yoyCls}"><strong>${fmtSignedPct(r.yoy_pct)}</strong></td>
          <td class="num">${fmtSignedPct(r.yoy_3m_avg)}</td>
        </tr>`;
      })
      .join("");
  }
}

// ---------------------------------------------------------------------------
// Tab 6: Prompt Builder & Notes Archive
// ---------------------------------------------------------------------------

async function buildPrompt() {
  if (!state.data) return;
  const sym = state.data.ticker;
  const params = getQueryOptions();
  const body = {
    template: $("promptTemplate").value,
    include_quality: $("chkQuality").checked,
    include_anchors: $("chkAnchors").checked,
    include_applicability: $("chkApp").checked,
    include_financials: $("chkFin").checked,
    include_earnings_card: $("chkEarnCard").checked,
    include_ecosystem: $("chkEco").checked,
    quarters_count: 8,
    custom_focus: $("promptCustomFocus").value,
  };
  const task = startInlineTask({
    btn: $("btnBuildPrompt"),
    statusEl: $("promptLlmStatus"),
    busyLabel: L("生成中", "Building"),
    statusText: L(`正在汇总 ${sym} 全景数据拼装防幻觉 Prompt…`, `Building anti-hallucination Prompt for ${sym}…`),
  });
  try {
    const res = await apiJson(`/api/stock/${encodeURIComponent(sym)}/prompt?${params.toString()}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    $("promptOutput").value = res.prompt_markdown || "";
    $("promptStats").textContent = L(`${res.char_count} 字符 · 约 ${res.approx_tokens} tokens`, `${res.char_count} chars · ~${res.approx_tokens} tokens`);
    task.finishBanner(
      L(
        `✓ 已生成 ${sym} 防幻觉 Prompt（${res.char_count.toLocaleString()} 字符 · 约 ${res.approx_tokens.toLocaleString()} tokens，耗时 ${task.elapsedStr()}s）。`,
        `✓ Prompt built for ${sym} (${res.char_count.toLocaleString()} chars · ~${res.approx_tokens.toLocaleString()} tokens, ${task.elapsedStr()}s).`
      ),
      "ok"
    );
  } catch (err) {
    const errMsg = `${L("生成 Prompt 失败：", "Failed to build prompt: ")}${err.message}`;
    task.finishBanner(errMsg, "err");
    showAlert([errMsg], "err");
  } finally {
    task.stop(L("生成 Prompt", "Build Prompt"));
  }
}

async function generatePromptAnalysisViaLLM() {
  if (!state.data || state.promptLlmGenerating) return;
  const sym = state.data.ticker;
  const params = getQueryOptions();
  if (state.data.is_demo) params.set("demo", "true");
  const body = {
    template: $("promptTemplate").value,
    include_quality: $("chkQuality").checked,
    include_anchors: $("chkAnchors").checked,
    include_applicability: $("chkApp").checked,
    include_financials: $("chkFin").checked,
    include_earnings_card: $("chkEarnCard").checked,
    include_ecosystem: $("chkEco").checked,
    quarters_count: 8,
    custom_focus: $("promptCustomFocus").value,
    title: $("noteTitle").value.trim(),
  };
  const btn = $("btnGeneratePromptLLM");
  const statusEl = $("promptLlmStatus");
  const modelName = state.llmModel || "OpenAI";
  const startMs = Date.now();

  state.promptLlmGenerating = true;
  if (btn) btn.disabled = true;

  const renderGenerating = (sec) => {
    if (btn) btn.textContent = L(`⏳ 生成中… ${sec}s`, `⏳ Generating… ${sec}s`);
    if (statusEl) {
      const txt = L(
        `已启动本机 LLM（${modelName}）：正在生成 ${sym} 深度投研分析并自动存档（通常 10–40 秒）…`,
        `Local LLM (${modelName}) running: generating and archiving research note for ${sym} (~10–40s)…`
      );
      statusEl.innerHTML =
        `<div class="inline-loading-bar"><div class="spinner"></div><span>${esc(txt)} <strong>${sec}s</strong></span></div>`;
    }
  };
  renderGenerating(0);
  state.promptLlmTimer = setInterval(() => {
    renderGenerating(Math.floor((Date.now() - startMs) / 1000));
  }, 1000);

  showLoading(
    `[${sym}] ${L(
      `正在调用本机 LLM (${modelName}) 生成深度分析并存档（约 10–40 秒）...`,
      `Generating and archiving research analysis via local LLM (${modelName}, ~10–40s)...`
    )}`
  );
  try {
    const res = await apiJson(`/api/stock/${encodeURIComponent(sym)}/prompt/generate-llm?${params.toString()}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (state.data && state.data.ticker !== sym) return;
    const elapsedStr = ((Date.now() - startMs) / 1000).toFixed(1);
    $("promptOutput").value = res.prompt_markdown || "";
    $("promptStats").textContent = L(
      `${res.char_count} 字符 · 约 ${res.approx_tokens} tokens`,
      `${res.char_count} chars · ~${res.approx_tokens} tokens`
    );
    $("noteTitle").value = "";
    const okMsg = L(
      `✓ 已通过本机 LLM (${res.model_used}) 生成并存档 ${sym} 深度分析（耗时 ${elapsedStr}s），请在下方「历史 AI 分析存档」查看。`,
      `✓ Generated and archived ${sym} research analysis via local LLM (${res.model_used}, ${elapsedStr}s). See Archived AI Notes below.`
    );
    if (statusEl) {
      statusEl.innerHTML = `<div class="banner banner-ok" style="margin:0;padding:8px 10px;font-size:12.5px;">${esc(okMsg)}</div>`;
    }
    showAlert([okMsg], "ok");
    await loadNotes(sym);
  } catch (err) {
    if (state.data && state.data.ticker === sym) {
      const errMsg = `${L(
        "本机 LLM 生成失败（可改用「一键复制」手工粘贴给外部 AI）：",
        "Local LLM generation failed (you can still copy the prompt manually): "
      )}${err.message}`;
      if (statusEl) {
        statusEl.innerHTML = `<div class="banner banner-err" style="margin:0;padding:8px 10px;font-size:12.5px;">${esc(errMsg)}</div>`;
      }
      showAlert([errMsg], "err");
    }
  } finally {
    if (state.promptLlmTimer) {
      clearInterval(state.promptLlmTimer);
      state.promptLlmTimer = null;
    }
    state.promptLlmGenerating = false;
    if (btn) {
      btn.disabled = !state.llmConfigured;
      btn.textContent = L("✨ 本机 LLM 一键生成", "✨ Generate via Local LLM");
    }
    hideLoading();
  }
}

async function loadNotes(ticker) {
  try {
    const list = await apiJson(`/api/stock/${encodeURIComponent(ticker)}/notes`);
    state.aiNotes = Array.isArray(list) ? list : [];
    renderNotes();
  } catch (err) {
    console.warn("loadNotes failed", err);
  }
}

function renderInlineMd(rawText) {
  const codeSpans = [];
  let s = String(rawText || "").replace(/`([^`\n]+)`/g, (_, code) => {
    const idx = codeSpans.length;
    codeSpans.push(`<code>${esc(code)}</code>`);
    return `\u0000CODE${idx}\u0000`;
  });

  // Escape all raw HTML before applying whitelisted Markdown inline rules
  s = esc(s);

  // Links: [label](url) with strict http(s) protocol validation
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, url) => {
    const clean = safeUrl(url);
    if (!clean) return label;
    return `<a href="${esc(clean)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  });

  // Bold + Italic, Bold, Italic, Strikethrough
  s = s.replace(/\*\*\*([^*\n]+)\*\*\*/g, "<strong><em>$1</em></strong>");
  s = s.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  s = s.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");

  // Restore protected inline code spans
  s = s.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => codeSpans[Number(idx)] || "");
  return s;
}

function renderMarkdownSafe(mdText) {
  const src = String(mdText || "").replace(/\r\n?/g, "\n");
  if (!src.trim()) return "";

  // Extract fenced code blocks first so their contents stay verbatim and escaped
  const codeBlocks = [];
  const withPlaceholders = src.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = codeBlocks.length;
    const langCls = lang ? ` class="lang-${esc(lang)}"` : "";
    codeBlocks.push(`<pre class="md-code"><code${langCls}>${esc(code.replace(/\n$/, ""))}</code></pre>`);
    return `\n\u0000FENCE${idx}\u0000\n`;
  });

  const lines = withPlaceholders.split("\n");
  const out = [];
  let i = 0;

  const splitTableRow = (line) => {
    let trimmed = line.trim();
    if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
    if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
    return trimmed.split("|").map((c) => c.trim());
  };
  const isTableSep = (line) => /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line);

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // Fenced code block placeholder
    const fenceMatch = trimmed.match(/^\u0000FENCE(\d+)\u0000$/);
    if (fenceMatch) {
      out.push(codeBlocks[Number(fenceMatch[1])] || "");
      i += 1;
      continue;
    }

    // Horizontal rule
    if (/^(\*{3,}|-{3,}|_{3,})$/.test(trimmed)) {
      out.push("<hr />");
      i += 1;
      continue;
    }

    // Headings h1 - h4
    const hMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (hMatch) {
      const level = hMatch[1].length;
      out.push(`<h${level}>${renderInlineMd(hMatch[2].replace(/\s+#+\s*$/, ""))}</h${level}>`);
      i += 1;
      continue;
    }

    // GFM Table
    if (trimmed.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const headers = splitTableRow(line);
      const aligns = splitTableRow(lines[i + 1]).map((cell) => {
        if (cell.startsWith(":") && cell.endsWith(":")) return "center";
        if (cell.endsWith(":")) return "right";
        return "left";
      });
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        bodyRows.push(splitTableRow(lines[i]));
        i += 1;
      }
      const thead = headers
        .map((h, idx) => `<th style="text-align:${aligns[idx] || "left"};">${renderInlineMd(h)}</th>`)
        .join("");
      const tbody = bodyRows
        .map(
          (row) =>
            `<tr>${headers
              .map((_, idx) => `<td style="text-align:${aligns[idx] || "left"};">${renderInlineMd(row[idx] ?? "")}</td>`)
              .join("")}</tr>`
        )
        .join("");
      out.push(`<div class="table-wrap"><table><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table></div>`);
      continue;
    }

    // Blockquote
    if (/^>\s?/.test(trimmed)) {
      const bqLines = [];
      while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
        bqLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      out.push(`<blockquote>${bqLines.map((l) => renderInlineMd(l)).join("<br />")}</blockquote>`);
      continue;
    }

    // Unordered list
    if (/^[-*+]\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        items.push(`<li>${renderInlineMd(lines[i].replace(/^\s*[-*+]\s+/, ""))}</li>`);
        i += 1;
      }
      out.push(`<ul>${items.join("")}</ul>`);
      continue;
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(`<li>${renderInlineMd(lines[i].replace(/^\s*\d+\.\s+/, ""))}</li>`);
        i += 1;
      }
      out.push(`<ol>${items.join("")}</ol>`);
      continue;
    }

    // Paragraph (coalesce contiguous plain lines)
    const pLines = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\u0000FENCE\d+\u0000$/.test(lines[i].trim()) &&
      !/^(#{1,4})\s+/.test(lines[i].trim()) &&
      !/^(\*{3,}|-{3,}|_{3,})$/.test(lines[i].trim()) &&
      !/^>\s?/.test(lines[i].trim()) &&
      !/^\s*[-*+]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !(lines[i].includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1]))
    ) {
      pLines.push(renderInlineMd(lines[i].trim()));
      i += 1;
    }
    if (pLines.length) {
      out.push(`<p>${pLines.join("<br />")}</p>`);
    }
  }

  return out.join("\n");
}

function renderNotes() {
  const list = state.aiNotes || [];
  const box = $("notesList");
  if (!box) return;
  if (!list.length) {
    box.innerHTML = `<div class="muted" style="font-size:13.5px;">${L("暂无已存档的外部 AI 分析记录。", "No archived AI analysis notes yet.")}</div>`;
    return;
  }
  box.innerHTML = list
    .map((n) => {
      const showRaw = state.noteRawIds.has(n.id);
      const bodyHtml = showRaw
        ? `<pre>${esc(n.ai_response_md)}</pre>`
        : `<div class="md-preview">${renderMarkdownSafe(n.ai_response_md)}</div>`;
      return `<div class="note-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong>${esc(n.title)}</strong>
          <span style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <span class="badge">${esc(n.template_type)} · ${esc(n.created_at.slice(0, 16).replace("T", " "))}</span>
            <button class="btn btn-sm" type="button" onclick="toggleNoteViewMode(${n.id})">${showRaw ? L("👁 MD 预览", "👁 Preview") : L("</> 源码", "</> Raw")}</button>
            <button class="btn btn-sm" type="button" onclick="copyNoteMarkdown(${n.id}, this)">${L("📋 一键复制", "📋 Copy")}</button>
            <button class="btn btn-sm" type="button" onclick="downloadNoteMarkdown(${n.id})">${L("⬇ 下载 .md", "⬇ Download .md")}</button>
            <button class="btn btn-sm" type="button" onclick="deleteNote(${n.id})">${L("删", "Del")}</button>
          </span>
        </div>
        ${bodyHtml}
      </div>`;
    })
    .join("");
}

window.toggleNoteViewMode = function (noteId) {
  if (state.noteRawIds.has(noteId)) {
    state.noteRawIds.delete(noteId);
  } else {
    state.noteRawIds.add(noteId);
  }
  renderNotes();
};

window.copyNoteMarkdown = async function (noteId, btnEl) {
  const note = (state.aiNotes || []).find((n) => n.id === noteId);
  if (!note) return;
  const txt = note.ai_response_md || "";
  if (!txt) return;
  const ok = await copyTextToClipboard(txt);
  if (ok) {
    if (btnEl) {
      const orig = L("📋 一键复制", "📋 Copy");
      btnEl.textContent = L("✓ 已复制", "✓ Copied");
      setTimeout(() => {
        btnEl.textContent = orig;
      }, 1600);
    }
  } else {
    showAlert(
      [L("当前浏览器限制自动写入剪贴板，请使用「⬇ 下载 .md」或手动选中文本复制。", "Clipboard write blocked by browser; use 'Download .md' or select text manually.")],
      "warn"
    );
  }
};

window.downloadNoteMarkdown = function (noteId) {
  const note = (state.aiNotes || []).find((n) => n.id === noteId);
  if (!note) return;
  const sym = (note.ticker || state.data?.ticker || "STOCK").toUpperCase();
  const datePart = (note.created_at || "").slice(0, 10) || "note";
  const safeTitle = String(note.title || note.template_type || "analysis")
    .replace(/[\\/:*?"<>|\s]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 48);
  const filename = `${sym}_${datePart}_${safeTitle || "analysis"}.md`;
  const body = (note.ai_response_md || "").trim();
  const header = `<!-- Ticker: ${sym} | Template: ${note.template_type || ""} | Saved: ${note.created_at || ""} -->\n`;
  const content = body.startsWith("#") ? `${header}${body}\n` : `# ${note.title || `${sym} AI Analysis`}\n\n${header}\n${body}\n`;
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

window.deleteNote = async function (noteId) {
  try {
    await apiJson(`/api/notes/${noteId}`, { method: "DELETE" });
    if (state.data) loadNotes(state.data.ticker);
  } catch (err) {
    showAlert([`删除笔记失败：${err.message}`], "err");
  }
};

// ---------------------------------------------------------------------------
// Audit Drawer (Zero-Black-Box Provenance)
// ---------------------------------------------------------------------------

function openDrawer(title, html) {
  $("drawerTitle").textContent = title;
  $("drawerBody").innerHTML = html;
  $("drawerBackdrop").classList.add("open");
  $("auditDrawer").classList.add("open");
}

function closeDrawer() {
  $("drawerBackdrop").classList.remove("open");
  $("auditDrawer").classList.remove("open");
}

function openAnchorAudit(anchorId) {
  if (!state.data) return;
  const band = (state.data.football_field.bands || []).find((b) => b.anchor_id === anchorId);
  if (!band) return;
  const p = band.provenance || {};
  const appBadgeCls = {
    primary: "b-ok",
    secondary: "b-info",
    caution: "b-warn",
    not_applicable: "",
  };
  const appLbl = mapLbl("APPLICABILITY", APPLICABILITY_ZH, band.applicability);
  const vsStr = band.vs_spot_mid_pct != null ? ` (${fmtSignedPct(band.vs_spot_mid_pct)})` : "";
  let capEffDetailHtml = "";
  if (anchorId === "anchor_7" && state.data.capital_efficiency) {
    const ce = state.data.capital_efficiency;
    const ceRows = [
      [L("ROIC (投入资本回报率)", "ROIC (Return on Invested Capital)"), fmtNum(ce.roic_pct, 2, "", "%")],
      [L("WACC / 折现率", "WACC / Discount Rate"), fmtNum(ce.wacc_pct, 2, "", "%")],
      [L("ROIC − WACC 价值创造价差", "ROIC − WACC Value Spread"), ce.roic_wacc_spread_pp != null ? `${ce.roic_wacc_spread_pp >= 0 ? "+" : ""}${ce.roic_wacc_spread_pp.toFixed(2)} pp` : "N/A"],
      [L("标准 FCF Yield / 真实 FCF Yield (扣SBC)", "Standard FCF Yield / True FCF Yield (ex-SBC)"), `${fmtNum(ce.standard_fcf_yield_pct, 2, "", "%")} / ${fmtNum(ce.owner_earnings_fcf_yield_pct, 2, "", "%")}`],
      [L("维持 CapEx FCF Yield / EV FCF Yield", "Maint-CapEx FCF Yield / EV FCF Yield"), `${fmtNum(ce.maint_fcf_yield_pct, 2, "", "%")} / ${fmtNum(ce.ev_fcf_yield_pct, 2, "", "%")}`],
      [L("股息率 + 回购率 − SBC 稀释", "Dividend + Buyback − SBC Dilution"), `${fmtNum(ce.dividend_yield_pct, 2, "", "%")} + ${fmtNum(ce.buyback_yield_pct, 2, "", "%")} − ${fmtNum(ce.sbc_dilution_drag_pct, 2, "", "%")}`],
      [L("真实净股东回报率", "Net Shareholder Return Yield"), fmtSignedPct(ce.net_shareholder_yield_pct, 2)],
      [L("目标现金回报率反推价带", "Target Cash Yield Implied Band"), `${fmtNum(ce.implied_price_low, 2, "$")} – ${fmtNum(ce.implied_price_mid, 2, "$")} – ${fmtNum(ce.implied_price_high, 2, "$")}`],
    ];
    capEffDetailHtml = `
      <h3 style="margin-top:14px; color:var(--cyan);">${L("资本效率与真实股东回报拆解", "Capital Efficiency &amp; Shareholder Return Breakdown")}</h3>
      ${ceRows.map(([k, v]) => `<div class="kv"><span>${k}</span><span>${v}</span></div>`).join("")}
      ${ce.source_note ? `<div class="muted" style="font-size:12.5px; margin-top:6px;">${esc(ce.source_note)}</div>` : ""}
    `;
  }
  const html = `
    <div class="kv"><span>${L("锚点", "Anchor")}</span><span>${esc(band.anchor_num)} · ${esc(band.name)}</span></div>
    <div class="kv"><span>${L("低 / 中 / 高", "Low / Mid / High")}</span><span>${fmtNum(band.low, 2, "$")} / ${fmtNum(band.mid, 2, "$")} / ${fmtNum(band.high, 2, "$")}${esc(vsStr)}</span></div>
    ${band.headline_metric ? `<div class="kv"><span>${L("核心读数", "Headline Metric")}</span><span>${esc(band.headline_metric)}</span></div>` : ""}
    <div class="kv"><span>${L("适用性评级", "Applicability")}</span><span><span class="badge ${appBadgeCls[band.applicability] || ""}">${esc(appLbl)}</span></span></div>
    ${band.applicability_note ? `<div class="banner ${band.applicability === "caution" ? "banner-warn" : "banner-ok"}" style="margin-top:8px; margin-bottom:8px;"><strong>${L("适用性说明：", "Applicability Note: ")}</strong>${esc(band.applicability_note)}</div>` : ""}
    ${capEffDetailHtml}
    <div class="kv"><span>${L("数据来源", "Source")}</span><span>${esc(p.source)}</span></div>
    <div class="kv"><span>${L("数据截止日", "As-of Date")}</span><span>${esc(p.as_of || "N/A")}</span></div>
    <div class="kv"><span>${L("抓取时间 (UTC)", "Fetched (UTC)")}</span><span>${esc(p.fetched_at || "N/A")}</span></div>
    <div class="kv"><span>${L("缓存层级", "Cache Layer")}</span><span>${esc(mapLbl("CACHE_LAYER", CACHE_LAYER_ZH, p.cache_layer))} (${p.cache_hit ? L("命中缓存", "Cache Hit") : L("实时刷新", "Live")})</span></div>
    ${p.fallback_chain?.length ? `<div class="kv"><span>${L("降级链", "Fallback Chain")}</span><span>${esc(p.fallback_chain.join(" → "))}</span></div>` : ""}
    <h3 style="margin-top:14px; color:var(--cyan);">${L("白盒计算口径", "White-Box Formula")}</h3>
    <div class="banner banner-ok" style="margin-top:6px;">${esc(p.formula || "N/A")}</div>
    <h3 style="margin-top:14px; color:var(--cyan);">${L("原始计算输入 (Raw Inputs JSON)", "Raw Inputs JSON")}</h3>
    <pre class="json-box">${esc(JSON.stringify(p.raw_inputs || {}, null, 2))}</pre>
  `;
  openDrawer(`${L("溯源审计", "Provenance Audit")} · ${band.anchor_num} ${band.name}`, html);
}

async function openFullAudit() {
  if (!state.data) return;
  try {
    const params = getQueryOptions();
    const aud = await apiJson(`/api/stock/${encodeURIComponent(state.data.ticker)}/audit?${params.toString()}`);
    const html = `
      <h3 style="color:var(--cyan);">${L("分层缓存状态", "Tiered Cache Entries")} (${L("参数哈希", "params hash")}: ${esc(aud.active_params_hash || "")})</h3>
      <pre class="json-box">${esc(JSON.stringify(aud.cache_entries, null, 2))}</pre>
      <h3 style="margin-top:14px; color:var(--cyan);">${L("QA 数据质量旗标 (qa_flags)", "QA Flags (qa_flags)")}</h3>
      <pre class="json-box">${esc(JSON.stringify(aud.qa_flags, null, 2))}</pre>
      <h3 style="margin-top:14px; color:var(--cyan);">${L("XBRL 标签血缘 (tag_lineage)", "XBRL Tag Lineage (tag_lineage)")}</h3>
      <pre class="json-box">${esc(JSON.stringify(aud.tag_lineage, null, 2))}</pre>
      <h3 style="margin-top:14px; color:var(--cyan);">${L("近期调用与缓存日志 (audit_runs)", "Recent Audit Runs (audit_runs)")}</h3>
      <pre class="json-box">${esc(JSON.stringify(aud.audit_runs, null, 2))}</pre>
    `;
    openDrawer(`${L("全量零黑盒审计", "Full Audit Trail")} · ${state.data.ticker}`, html);
  } catch (err) {
    showAlert([`${L("加载全量审计失败：", "Failed to load audit trail: ")}${err.message}`], "err");
  }
}

// ---------------------------------------------------------------------------
// Event Wiring
// ---------------------------------------------------------------------------

function bindEvents() {
  $("btnAnalyze").addEventListener("click", () => loadStock($("tickerInput").value, "auto"));
  $("tickerInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadStock($("tickerInput").value, "auto");
  });
  $("btnRefreshSpot").addEventListener("click", () => loadStock($("tickerInput").value, "spot"));
  $("btnRefreshMarket").addEventListener("click", () => loadStock($("tickerInput").value, "market"));
  $("btnRefreshAll").addEventListener("click", () => loadStock($("tickerInput").value, "all"));
  $("btnFullAudit").addEventListener("click", openFullAudit);
  $("btnThemeToggle").addEventListener("click", cycleTheme);
  $("btnLangToggle").addEventListener("click", async () => {
    I18N.setLang(isEn() ? "zh" : "en");
    applyTheme(state.themePref, false);
    loadHealth();
    renderWatchlist();
    if (state.ecosystem) renderEcosystem(state.ecosystem);
    if (state.earningsDraft) renderEarningsDraft(state.earningsDraft);
    if (state.earningsTranscript) {
      renderTranscriptQuarterSelector(state.earningsTranscript);
      renderEarningsTranscriptMeta(state.earningsTranscript);
    }
    if (state.earningsCards.length) renderEarningsCards();
    if (state.aiNotes.length) renderNotes();
    if (state.data) {
      await loadStock(state.data.ticker, "auto");
    }
  });
  $("btnCloseDrawer").addEventListener("click", closeDrawer);
  $("drawerBackdrop").addEventListener("click", closeDrawer);

  // Resize all ECharts instances cleanly on window resize
  window.addEventListener("resize", () => {
    state.charts.football && state.charts.football.resize();
    state.charts.finRev && state.charts.finRev.resize();
    state.charts.finMargin && state.charts.finMargin.resize();
    state.charts.peerGrowth && state.charts.peerGrowth.resize();
    state.charts.recTrend && state.charts.recTrend.resize();
  });

  // Periodic auto-theme check every 5 minutes when in `auto` mode
  setInterval(() => {
    if (state.themePref === "auto") {
      const next = resolveTheme("auto");
      if (next !== state.resolvedTheme) {
        applyTheme("auto", true);
      }
    }
  }, 5 * 60 * 1000);

  // Watchlist click & delete
  $("watchlistBar").addEventListener("click", async (e) => {
    const del = e.target.getAttribute("data-del");
    if (del) {
      e.stopPropagation();
      try {
        await apiJson(`/api/watchlist/${encodeURIComponent(del)}`, { method: "DELETE" });
        loadWatchlist();
      } catch (err) {
        showAlert([`移出观察池失败：${err.message}`], "err");
      }
      return;
    }
    const chip = e.target.closest("[data-tk]");
    if (chip) loadStock(chip.getAttribute("data-tk"), "auto");
  });

  // Main Tabs
  $("mainTabs").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-tab]");
    if (!btn) return;
    const tid = btn.getAttribute("data-tab");
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(tid).classList.add("active");
    if (tid === "tabValuation") {
      setTimeout(() => {
        state.charts.peerGrowth && state.charts.peerGrowth.resize();
        state.charts.recTrend && state.charts.recTrend.resize();
      }, 40);
    }
    if (tid === "tabFinancials") {
      setTimeout(() => {
        state.charts.finRev && state.charts.finRev.resize();
        state.charts.finMargin && state.charts.finMargin.resize();
      }, 40);
    }
    if (tid === "tabPrompt" && state.data && !$("promptOutput").value) {
      buildPrompt();
    }
  });

  // SOTP quick jump from applicability warning banner
  $("appWarnings").addEventListener("click", (e) => {
    const jump = e.target.closest("[data-jump-sotp]");
    if (!jump) return;
    const valBtn = document.querySelector('#mainTabs [data-tab="tabValuation"]');
    if (valBtn && !valBtn.classList.contains("active")) valBtn.click();
    const sotpEl = $("sotpPanel");
    if (sotpEl) sotpEl.scrollIntoView({ behavior: "smooth", block: "center" });
  });

  // Sensitivity switch
  $("btnSensPrimary").addEventListener("click", () => {
    state.sensMode = "primary";
    if (state.data) renderSensitivityAndSbc(state.data);
  });
  $("btnSensExit").addEventListener("click", () => {
    state.sensMode = "exit";
    if (state.data) renderSensitivityAndSbc(state.data);
  });

  // Financials Q / A switch
  $("btnFinQ").addEventListener("click", () => {
    state.finMode = "Q";
    if (state.data) renderFinancials(state.data);
  });
  $("btnFinA").addEventListener("click", () => {
    state.finMode = "A";
    if (state.data) renderFinancials(state.data);
  });

  // Save custom peers
  $("btnSavePeers").addEventListener("click", async () => {
    if (!state.data) return;
    const sym = state.data.ticker;
    const peers = $("peersEditInput")
      .value.split(/[\s,]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    const task = startInlineTask({
      btn: $("btnSavePeers"),
      statusEl: $("peersActionStatus"),
      busyLabel: L("重算中", "Recalculating"),
      statusText: L(
        `正在保存 ${sym} 同行列表并拉取最新同行倍数重算可比估值（约 5–15 秒）…`,
        `Saving ${sym} peer list and refreshing peer multiples (~5–15s)…`
      ),
    });
    try {
      await apiJson(`/api/stock/${encodeURIComponent(sym)}/peers`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ peers }),
      });
      await loadStock(sym, "market");
      task.finishBanner(
        L(
          `✓ 已保存同行列表（${peers.length ? peers.join(", ") : "恢复默认"}）并刷新可比估值（耗时 ${task.elapsedStr()}s）。`,
          `✓ Saved peer list (${peers.length ? peers.join(", ") : "default"}) and refreshed comps (${task.elapsedStr()}s).`
        ),
        "ok"
      );
    } catch (err) {
      const errMsg = `${L("保存同行失败：", "Failed to save peers: ")}${err.message}`;
      task.finishBanner(errMsg, "err");
      showAlert([errMsg], "err");
    } finally {
      task.stop(L("保存同行并重算", "Save Peers & Recalc"));
    }
  });

  // SOTP editor
  $("btnAddSotpRow").addEventListener("click", () => appendSotpRow());
  $("btnSaveSotp").addEventListener("click", async () => {
    if (!state.data) return;
    const sym = state.data.ticker;
    const rows = Array.from($("sotpTable").querySelectorAll("tbody tr"));
    const segments = rows
      .map((tr) => {
        const mtype = tr.querySelector(".s-type").value;
        const isDirect = mtype === "custom_ev";
        return {
          name: tr.querySelector(".s-name").value.trim(),
          metric_type: mtype,
          metric_value_musd: parseFloat(tr.querySelector(".s-val").value),
          multiple_low: isDirect ? 1 : (parseFloat(tr.querySelector(".s-lo").value) || 0),
          multiple_mid: isDirect ? 1 : (parseFloat(tr.querySelector(".s-mid").value) || 0),
          multiple_high: isDirect ? 1 : (parseFloat(tr.querySelector(".s-hi").value) || 0),
        };
      })
      .filter((s) => s.name && !Number.isNaN(s.metric_value_musd));
    const task = startInlineTask({
      btn: $("btnSaveSotp"),
      statusEl: $("sotpActionStatus"),
      busyLabel: L("计算中", "Saving"),
      statusText: L(`正在保存 ${sym} SOTP 分部模型并重绘足球场图…`, `Saving ${sym} SOTP model and updating Football Field…`),
    });
    try {
      await apiJson(`/api/stock/${encodeURIComponent(sym)}/sotp`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ segments, notes: $("sotpNotes").value.trim() }),
      });
      await loadStock(sym, "auto");
      task.finishBanner(
        L(
          `✓ 已保存 ${segments.length} 个 SOTP 分部并叠加至上方足球场图（耗时 ${task.elapsedStr()}s）。`,
          `✓ Saved ${segments.length} SOTP segments and overlaid on the Football Field (${task.elapsedStr()}s).`
        ),
        "ok"
      );
    } catch (err) {
      const errMsg = `${L("保存 SOTP 失败：", "Failed to save SOTP: ")}${err.message}`;
      task.finishBanner(errMsg, "err");
      showAlert([errMsg], "err");
    } finally {
      task.stop(L("保存并叠加", "Save & Overlay"));
    }
  });

  // Phase 2: Earnings Comparison Card events
  $("btnFetchDraft").addEventListener("click", () => fetchEarningsDraft(true));
  $("btnFetchTranscript").addEventListener("click", () => fetchEarningsTranscript(false));
  $("btnForceTranscript").addEventListener("click", () => fetchEarningsTranscript(true));
  $("earningsTranscriptQuarter").addEventListener("change", () => {
    if (!state.data) return;
    const qk = $("earningsTranscriptQuarter").value;
    if (qk) loadCachedEarningsTranscript(state.data.ticker, qk);
  });
  $("btnBuildEarningsPrompt").addEventListener("click", buildEarningsPrompt);
  $("btnGenerateEarningsLLM").addEventListener("click", generateEarningsCardViaLLM);
  $("btnSaveEarningsCard").addEventListener("click", savePastedEarningsCard);
  $("btnCopyEarningsPrompt").addEventListener("click", async () => {
    const btn = $("btnCopyEarningsPrompt");
    const ta = $("earningsPromptOutput");
    const origLabel = L("📋 复制 Prompt", "📋 Copy Prompt");
    const txt = ta.value;
    if (!txt) {
      btn.textContent = L("请先生成 Prompt", "Build Prompt First");
      setTimeout(() => (btn.textContent = origLabel), 1600);
      return;
    }
    const ok = await copyTextToClipboard(txt, ta);
    if (ok) {
      btn.textContent = L("✓ 已复制", "✓ Copied");
      setTimeout(() => (btn.textContent = origLabel), 1600);
    } else {
      showAlert([L("当前浏览器限制自动写入剪贴板，已为你全选 Prompt 文本，请按 Ctrl+C 复制。", "Clipboard write blocked by browser; text selected—press Ctrl+C / Cmd+C to copy.")], "warn");
    }
  });
  $("btnToggleCompare").addEventListener("click", () => {
    state.compareMode = !state.compareMode;
    $("btnToggleCompare").className = `btn btn-sm ${state.compareMode ? "btn-primary" : ""}`;
    renderEarningsCards();
  });
  $("selCompareA").addEventListener("change", () => state.compareMode && renderEarningsCards());
  $("selCompareB").addEventListener("change", () => state.compareMode && renderEarningsCards());

  // Phase 2: Ecosystem Radar events
  $("btnSyncEco").addEventListener("click", () => syncEcosystemCurrent(true));
  $("btnSyncAllEco").addEventListener("click", syncEcosystemAllWatchlist);
  $("btnSaveEcoMap").addEventListener("click", saveEcosystemMap);
  $("ecoFilterRel").addEventListener("change", () => loadEcosystem());
  $("ecoFilterType").addEventListener("change", () => loadEcosystem());
  $("ecoFilterSource").addEventListener("change", () => loadEcosystem());
  $("ecoLimitSelect").addEventListener("change", () => loadEcosystem());
  $("ecoFilterStarred").addEventListener("change", () => loadEcosystem());

  // Prompt builder & copy/download/optional local LLM
  $("btnBuildPrompt").addEventListener("click", buildPrompt);
  $("btnGeneratePromptLLM").addEventListener("click", generatePromptAnalysisViaLLM);
  $("btnCopyPrompt").addEventListener("click", async () => {
    const btn = $("btnCopyPrompt");
    const ta = $("promptOutput");
    const origLabel = L("📋 一键复制", "📋 Copy");
    const txt = ta.value;
    if (!txt) {
      btn.textContent = L("请先生成 Prompt", "Build Prompt First");
      setTimeout(() => (btn.textContent = origLabel), 1600);
      return;
    }
    const ok = await copyTextToClipboard(txt, ta);
    if (ok) {
      btn.textContent = L("✓ 已复制", "✓ Copied");
      setTimeout(() => (btn.textContent = origLabel), 1600);
    } else {
      showAlert([L("当前浏览器限制自动写入剪贴板，已为你全选 Prompt 文本，请按 Ctrl+C 复制。", "Clipboard write blocked by browser; text selected—press Ctrl+C / Cmd+C to copy.")], "warn");
    }
  });
  $("btnDownloadPrompt").addEventListener("click", () => {
    const txt = $("promptOutput").value;
    if (!txt || !state.data) return;
    const blob = new Blob([txt], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.data.ticker}_research_prompt.md`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  // Save manual AI response note
  $("btnSaveNote").addEventListener("click", async () => {
    if (!state.data) return;
    const md = $("noteResponse").value.trim();
    if (!md) return;
    try {
      await apiJson(`/api/stock/${encodeURIComponent(state.data.ticker)}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          template_type: $("promptTemplate").value,
          title: $("noteTitle").value.trim(),
          prompt_snapshot: $("promptOutput").value,
          ai_response_md: md,
        }),
      });
      $("noteTitle").value = "";
      $("noteResponse").value = "";
      loadNotes(state.data.ticker);
    } catch (err) {
      showAlert([`保存 AI 笔记失败：${err.message}`], "err");
    }
  });
}

(async function init() {
  I18N.applyDomI18n();
  applyTheme(state.themePref, false);
  bindEvents();
  await Promise.all([loadHealth(), loadWatchlist()]);
})();
