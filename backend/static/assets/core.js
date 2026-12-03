/* 台股 AI 儀表板 — 共用核心：狀態、格式化、圖表工廠。
   所有分數為規則式指標，資料為日線，不構成投資建議。 */
window.SR = (() => {
  "use strict";

  const charts = {};
  const state = {
    stock: "2330",
    data: null,        // /api/stock
    kline: null,       // /api/kline
    industry: null,    // /api/industry
    fundamentals: null,// /api/fundamentals
    backtest: null,
    page: "overview",
  };

  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];

  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const UP = () => css("--up");
  const DOWN = () => css("--down");
  const PALETTE = () => ["#7f8ff4", "#ffc24b", "#46d39a", "#ff8f7a", "#9aa2d0", "#6fd3e8", "#c79bf0"];

  const isNum = (v) => v !== null && v !== undefined && !Number.isNaN(Number(v));
  const fmt = (v, nd = 2) => (!isNum(v) ? "--"
    : Number(v).toLocaleString("zh-TW", { minimumFractionDigits: nd, maximumFractionDigits: nd }));
  const int = (v) => (!isNum(v) ? "--" : Math.round(v).toLocaleString("zh-TW"));
  const signed = (v, nd = 2) => (!isNum(v) ? "--" : (v > 0 ? "+" : "") + fmt(v, nd));
  const pct = (v, nd = 1) => (!isNum(v) ? "--" : fmt(v, nd) + "%");
  const dirCls = (v) => (!isNum(v) ? "" : v > 0 ? "bull" : v < 0 ? "bear" : "");

  // ---------------------------------------------------------- chart factory
  // 每個圖表自己盯住容器尺寸：換分頁、開合抽屜、轉向都會觸發，
  // 光靠 window.resize 在這些情況下不會發生。
  const ro = typeof ResizeObserver !== "undefined"
    ? new ResizeObserver((entries) => {
        entries.forEach((e) => {
          const c = charts[e.target.id];
          if (c && !c.isDisposed() && e.contentRect.width > 0) c.resize();
        });
      })
    : null;

  function chart(id) {
    const el = document.getElementById(id);
    if (!el) return null;
    if (!charts[id] || charts[id].isDisposed()) {
      charts[id] = echarts.init(el, null, { renderer: "canvas" });
      if (ro) ro.observe(el);
    }
    return charts[id];
  }

  const isMobile = () => window.matchMedia("(max-width: 760px)").matches;
  function setChart(id, option, clearFirst = true) {
    const c = chart(id);
    if (!c) return null;
    // 手機寬度下圖例改成可捲動，否則長圖例會吃掉大半個圖
    if (isMobile() && option.legend) {
      const legends = Array.isArray(option.legend) ? option.legend : [option.legend];
      legends.forEach((l) => {
        l.type = "scroll";
        l.itemWidth = 11; l.itemHeight = 7;
        l.textStyle = Object.assign({ fontSize: 10 }, l.textStyle);
      });
    }
    c.setOption(option, clearFirst);
    return c;
  }
  function clearChart(id) {
    const c = charts[id];
    if (c && !c.isDisposed()) c.clear();
  }
  function resizeAll() {
    Object.values(charts).forEach((c) => { if (!c.isDisposed()) c.resize(); });
  }

  const baseOpt = (extra = {}) => Object.assign({
    backgroundColor: "transparent",
    textStyle: { color: css("--muted"), fontFamily: "inherit", fontSize: isMobile() ? 10 : 11 },
    grid: isMobile() ? { left: 44, right: 16, top: 30, bottom: 26 }
                     : { left: 52, right: 52, top: 28, bottom: 28 },
    tooltip: {
      trigger: "axis", axisPointer: { type: "cross" },
      backgroundColor: css("--panel-2"), borderColor: css("--line"),
      textStyle: { color: css("--txt"), fontSize: 11 },
    },
    animationDuration: 380,
  }, extra);

  const axisCat = (dates, extra = {}) => Object.assign({
    type: "category", data: dates, boundaryGap: true,
    axisLine: { lineStyle: { color: css("--line") } },
    axisLabel: { color: css("--muted"), hideOverlap: true },
    splitLine: { show: false },
  }, extra);

  const axisVal = (extra = {}) => Object.assign({
    type: "value", scale: true,
    axisLine: { show: false }, axisTick: { show: false },
    axisLabel: { color: css("--muted") },
    splitLine: { lineStyle: { color: css("--line"), opacity: 0.45 } },
    nameTextStyle: { color: css("--muted"), fontSize: 10 },
  }, extra);

  // 刻意用 slider 而非 inside：inside 會攔截滾輪，讓整頁捲不動
  const sliderZoom = (xAxisIndex, start = 55) => ({
    type: "slider", xAxisIndex, start: isMobile() ? Math.max(start, 75) : start, end: 100,
    height: 16, bottom: 6, borderColor: "transparent",
    backgroundColor: css("--panel-2"),
    fillerColor: "rgba(139,140,240,.18)",
    dataBackground: { lineStyle: { color: css("--line") }, areaStyle: { color: css("--line"), opacity: .5 } },
    selectedDataBackground: { lineStyle: { color: css("--accent") }, areaStyle: { color: css("--accent"), opacity: .3 } },
    handleStyle: { color: css("--accent"), borderColor: "transparent" },
    moveHandleStyle: { color: css("--accent"), opacity: .6 },
    textStyle: { color: css("--muted"), fontSize: 10 },
    brushSelect: false,
  });

  const line = (name, data, color, width = 1.3, type = "solid", extra = {}) => Object.assign({
    name, type: "line", data, symbol: "none", smooth: false,
    lineStyle: { width, color, type }, itemStyle: { color },
  }, extra);

  /** 多個環形圖排成 cols 欄的網格。
   *  半徑以「實際格子像素」計算 —— 用百分比半徑時 ECharts 取容器短邊，
   *  在寬而矮的卡片裡會讓圓環互相重疊。 */
  function multiDonut(id, items, colors, cols = 2) {
    const el = document.getElementById(id);
    if (!el) return null;
    const rows = Math.ceil(items.length / cols);
    const cw = el.clientWidth / cols;
    const ch = el.clientHeight / rows;
    const outer = Math.max(18, Math.min(cw, ch) * 0.34);
    const inner = outer * 0.68;
    const cx = (i) => ((i % cols) + 0.5) * cw;
    const cy = (i) => (Math.floor(i / cols) + 0.5) * ch;

    return setChart(id, baseOpt({
      tooltip: { show: false },
      series: items.map((item, i) => ({
        type: "pie", radius: [inner, outer], center: [cx(i), cy(i)],
        silent: true, label: { show: false },
        data: [
          { value: item.value, itemStyle: { color: colors[i % colors.length] } },
          { value: Math.max(0, 100 - item.value), itemStyle: { color: css("--panel-2") } },
        ],
      })),
      graphic: items.flatMap((item, i) => [
        { type: "text", left: cx(i), top: cy(i) - 9, style: {
          text: item.value + "%", fill: css("--txt"),
          font: `700 ${Math.max(12, outer * 0.38)}px inherit`, textAlign: "center" } },
        { type: "text", left: cx(i), top: cy(i) + outer + 6, style: {
          text: item.name, fill: css("--muted"), font: "11px inherit", textAlign: "center" } },
      ]),
    }));
  }

  /** 共用的環形圖（單一百分比） */
  function donut(id, value, label, color) {
    return setChart(id, baseOpt({
      tooltip: { show: false },
      series: [{
        type: "pie", radius: ["62%", "80%"], center: ["50%", "46%"],
        silent: true, label: { show: false },
        data: [
          { value, itemStyle: { color } },
          { value: Math.max(0, 100 - value), itemStyle: { color: css("--panel-2") } },
        ],
      }],
      graphic: [
        { type: "text", left: "center", top: "38%", style: { text: value + "%", fill: css("--txt"), font: "700 18px inherit" } },
        { type: "text", left: "center", top: "72%", style: { text: label, fill: css("--muted"), font: "11px inherit" } },
      ],
    }));
  }

  // ------------------------------------------------------------------ misc
  let toastTimer = null;
  function toast(msg, ms = 2600) {
    const el = $("#toast");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, ms);
  }

  // 只有第一次進站（畫面還是空的）才用整頁遮罩；之後換股票、換分頁、匯出
  // 都只在頂端跑一條細進度條，不擋住正在看的內容。
  function loading(on) {
    const first = !state.data;
    $("#loading").hidden = !(on && first);
    const bar = $("#progress");
    if (bar) bar.hidden = !on;
    document.body.classList.toggle("is-busy", !!on);
  }

  /** 呼叫後端。伺服器層級的暫時性失敗（閘道回 5xx 的非 JSON 頁面、斷線）會自動重試；
   *  後端自己回的錯誤（有 detail，例如查無代號、FinMind 額度用完）重試也沒用，直接丟出。 */
  async function api(path, tries = 3) {
    let lastErr = new Error("載入失敗");
    for (let i = 0; i < tries; i++) {
      if (i) await new Promise((r) => setTimeout(r, 400 + 600 * i));
      let res;
      try { res = await fetch(path); }
      catch (_) { lastErr = new Error("連線失敗，請檢查網路後重試"); continue; }
      const text = await res.text();
      let body = null;
      try { body = JSON.parse(text); } catch (_) { /* 非 JSON：多半是閘道的錯誤頁 */ }
      if (res.ok && body !== null) return body;
      if (body && (body.detail || body.error)) {
        const d = body.detail || body.error;
        throw new Error(typeof d === "string" ? d : JSON.stringify(d));
      }
      lastErr = new Error(res.status >= 500
        ? `伺服器暫時忙不過來（${res.status}），已自動重試 ${tries - 1} 次仍失敗`
        : `HTTP ${res.status}`);
      if (res.status < 500) break;
    }
    throw lastErr;
  }

  const store = {
    get(key, fallback) {
      try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); }
      catch (_) { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* private mode */ }
    },
  };

  function download(filename, blobOrUrl) {
    const a = document.createElement("a");
    a.href = typeof blobOrUrl === "string" ? blobOrUrl : URL.createObjectURL(blobOrUrl);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    if (typeof blobOrUrl !== "string") setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  const kv = (k, v, cls = "") => `<div class="kv"><span>${k}</span><b class="${cls}">${v}</b></div>`;

  function table(el, cols, rows, cellFn) {
    if (!rows || !rows.length) { el.innerHTML = `<tbody><tr><td>無資料</td></tr></tbody>`; return; }
    el.innerHTML =
      "<thead><tr>" + cols.map((c) => `<th>${c.label}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map((r) => "<tr>" + cols.map((c) => cellFn(r, c)).join("") + "</tr>").join("") +
      "</tbody>";
  }

  return {
    state, charts, $, $$, css, UP, DOWN, PALETTE,
    isNum, fmt, int, signed, pct, dirCls,
    chart, setChart, clearChart, resizeAll, isMobile,
    baseOpt, axisCat, axisVal, sliderZoom, line, donut, multiDonut,
    toast, loading, api, store, download, kv, table,
  };
})();
