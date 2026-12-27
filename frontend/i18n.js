/* Equity Anchor Workbench — Lightweight Zero-Dependency EN/ZH i18n Layer */

(function () {
  const LANG_STORAGE_KEY = "eaw_lang";

  function detectLang() {
    const saved = localStorage.getItem(LANG_STORAGE_KEY);
    if (saved === "en" || saved === "zh") return saved;
    const nav = String(navigator.language || navigator.userLanguage || "en").toLowerCase();
    return nav.startsWith("zh") ? "zh" : "en";
  }

  let currentLang = detectLang();

  function getLang() {
    return currentLang;
  }

  function isEn() {
    return currentLang === "en";
  }

  function L(zh, en) {
    return currentLang === "en" ? en : zh;
  }

  function setLang(lang) {
    currentLang = lang === "en" ? "en" : "zh";
    localStorage.setItem(LANG_STORAGE_KEY, currentLang);
    applyDomI18n();
    return currentLang;
  }

  function applyDomI18n() {
    const en = currentLang === "en";
    document.documentElement.setAttribute("lang", en ? "en" : "zh-CN");
    document.title = en
      ? "Equity Anchor Workbench — AI Fundamental Research Copilot"
      : "Equity Anchor Workbench — AI 投研副驾驶";

    document.querySelectorAll("[data-en]").forEach((el) => {
      if (el.dataset.zhOrig === undefined) {
        el.dataset.zhOrig = el.textContent;
      }
      el.textContent = en ? el.dataset.en : el.dataset.zhOrig;
    });

    document.querySelectorAll("[data-en-ph]").forEach((el) => {
      if (el.dataset.zhPh === undefined) {
        el.dataset.zhPh = el.getAttribute("placeholder") || "";
      }
      el.setAttribute("placeholder", en ? el.dataset.enPh : el.dataset.zhPh);
    });

    document.querySelectorAll("[data-en-title]").forEach((el) => {
      if (el.dataset.zhTitle === undefined) {
        el.dataset.zhTitle = el.getAttribute("title") || "";
      }
      el.setAttribute("title", en ? el.dataset.enTitle : el.dataset.zhTitle);
    });

    const langBtn = document.getElementById("btnLangToggle");
    if (langBtn) {
      langBtn.textContent = en ? "🌐 中文" : "🌐 EN";
      langBtn.title = en ? "Switch UI to Chinese (中文)" : "切换界面为英文 (English)";
    }
  }

  const MAPS_EN = {
    SEVERITY: {
      CRITICAL: "CRITICAL",
      HIGH: "HIGH",
      WARNING: "WARNING",
      INFO: "INFO",
    },
    DIM_LABEL: {
      profitability_moat: "Profitability & Moat",
      cash_generation: "Cash Generation",
      financial_safety: "Financial Safety",
      shareholder_friendliness: "Shareholder Friendliness",
      growth_quality: "Growth Quality",
    },
    PEER_BENCH: {
      roic_pct: "Return on Invested Capital (ROIC)",
      gross_margin_pct: "Gross Margin",
      operating_margin_pct: "Operating Margin",
      fcf_margin_pct: "Free Cash Flow Margin",
    },
    PIOTROSKI: {
      F_ROA: "Positive ROA",
      F_CFO: "Positive CFO",
      F_DELTA_ROA: "ROA Improving",
      F_ACCRUAL: "CFO > Net Income",
      F_DELTA_LEVER: "Lower Leverage",
      F_DELTA_LIQUID: "Higher Liquidity",
      F_EQ_OFFER: "No Equity Dilution",
      F_DELTA_MARGIN: "Gross Margin Up",
      F_DELTA_TURN: "Asset Turnover Up",
    },
    RESTATEMENT: {
      NONE: "No Restatement",
      COMPARATIVE_RECLASSIFICATION: "Comparative Reclassification (Little r)",
      AMENDED_FILING_REVISION: "Amended Filing Revision (10-K/A · 10-Q/A)",
      BIG_R_RESTATEMENT: "Major Restatement (8-K 4.02)",
    },
    RISK: {
      LOW_RISK: "Low Risk",
      CAUTION: "Caution",
      HIGH_RISK: "High Risk",
      SAFE: "Safe Zone",
      GREY: "Grey Zone",
      DISTRESS: "Distress Zone",
      NOT_APPLICABLE: "N/A",
      INSUFFICIENT_DATA: "Insufficient Data",
    },
    REGIME: {
      PRICED_BELOW_FLOOR: "Priced Below Floor",
      CONSERVATIVE_EXPECTATIONS: "Conservative Expectations",
      FAIR_VALUE_RANGE: "Fair Value Range",
      GROWTH_PREMIUM_PRICED_IN: "Growth Premium Priced In",
      ROE_PREMIUM_PRICED_IN: "High ROE Premium Priced In",
      EXTREME_EXPECTATIONS_DIVERGENCE: "Extreme Expectations Divergence",
      INCOMPLETE_ANCHORS: "Incomplete Anchors",
    },
    PROFILE: {
      profitable_compounder: "Profitable Compounder",
      cyclical_or_volatile: "Cyclical / Volatile",
      growth_pre_profit: "Pre-Profit Growth",
      distressed_negative_equity: "Distressed / Neg Equity",
      financial_bank_insurer: "Bank / Insurer",
      utility: "Regulated Utility",
      reit: "REITs",
      reit_phase2: "REITs",
      foreign_20f_phase2: "Foreign 20-F",
      unknown: "Unclassified",
    },
    METHOD: {
      dcf: "Free Cash Flow DCF",
      revenue_dcf: "Revenue DCF",
      residual_income: "Residual Income (RI)",
      ffo_dcf: "FFO DCF",
      diagnostic_only: "Asset Floor Diagnostic",
      skipped: "Not Modeled",
    },
    APPLICABILITY: {
      primary: "Primary",
      secondary: "Secondary",
      caution: "Caution",
      not_applicable: "N/A",
    },
    REC_KEY: {
      strong_buy: "Strong Buy",
      buy: "Buy",
      hold: "Hold",
      underperform: "Underperform",
      sell: "Sell",
    },
    CACHE_LAYER: {
      L1_FUNDAMENTAL: "L1 SEC Fundamentals",
      L2_MARKET_DAILY: "L2 Daily Market/Peers",
      L2_SPOT: "L2 Live Spot",
      DEMO_SNAPSHOT: "Offline Demo Snapshot",
      USER_MANUAL: "User Manual Model",
      DERIVED: "Local Derived",
    },
  };

  window.EAW_I18N = {
    getLang,
    setLang,
    isEn,
    L,
    applyDomI18n,
    MAPS_EN,
  };
})();
