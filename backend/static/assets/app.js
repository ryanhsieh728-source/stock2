/* 應用主程式：分頁切換、資料載入、匯出。 */
(() => {
  "use strict";
  const S = window.SR, P = window.PANELS, T = window.TOOLS;
  const { $, $$, fmt, int, signed, api, store, download, toast, loading } = S;

  let healthInfo = { status: "?", finmind_token: false, cache_ttl: 0, time: "" };

  // 每頁需要的額外資料（主資料 /api/stock 一律先載）
  const PAGE_LOADERS = {
    kline: () => T.loadKline(),
    chu: () => window.CHU.load(),
    ai: () => window.VERDICT.load(),
    news: () => window.NEWS.load(),
    chain: () => T.loadIndustry(),
    compare: () => T.loadIndustry(),
    basic: () => T.loadFundamentals(),
    finance: () => T.loadFundamentals(),
    backtest: async () => { await T.loadStrategies(); if (!S.state.backtest) await T.runBacktest(); },
    positions: () => T.renderPositions(),
  };

  // ------------------------------------------------------------- 主資料渲染
  function renderCore(d) {
    P.stats(d);
    P.mainChart(d); P.mainNote(d); P.decision(d); P.radar(d); P.heatZones(d); P.riskRadar(d);
    P.forecast(d); P.volumeProfile(d); P.institutional(d); P.risk(d);
    P.energy(d); P.health(d); P.lights(d); P.sentiment(d); P.confidence(d);
    P.chipFlow(d); P.buySellPower(d); P.strength(d); P.dealer(d);
    P.marginChart(d); P.shareholding(d); P.instTable(d); P.instCumulative(d);
    P.revenue(d); P.river(d);
    T.fairValue(d); T.aiVerdict(d); T.report(d);
    T.settings(d, healthInfo);
  }

  // ------------------------------------------------------------- 錯誤畫面
  let retryAction = null;
  function showError(message, retry) {
    $("#load-error-msg").textContent = message;
    $("#load-error").hidden = false;
    retryAction = retry;
  }
  function hideError() { $("#load-error").hidden = true; retryAction = null; }
  $("#load-error-retry").addEventListener("click", () => {
    const fn = retryAction;
    hideError();
    if (fn) fn();
  });

  // --------------------------------------------------- 網址路由（#/分頁/代號）
  // 讓重新整理、上一頁、分享連結都能回到同一個畫面
  const PAGES = () => $$("#nav a").map((a) => a.dataset.page);
  function parseHash() {
    const m = /^#\/([a-z]+)(?:\/([0-9A-Za-z]{2,8}))?/.exec(location.hash);
    if (!m || !PAGES().includes(m[1])) return null;
    return { page: m[1], stock: m[2] || null };
  }
  function syncHash() {
    const want = `#/${S.state.page}/${S.state.stock}`;
    if (location.hash !== want) location.hash = want;
  }

  // ------------------------------------------------------------- 最近查看
  const RECENT_MAX = 8;
  function pushRecent(id, name) {
    const list = store.get("recent", []).filter((x) => x.id !== id);
    list.unshift({ id, name });
    store.set("recent", list.slice(0, RECENT_MAX));
  }
  function renderRecent() {
    const el = $("#recent");
    const list = store.get("recent", []).filter((x) => x.id !== S.state.stock).slice(0, 5);
    if (!list.length) { el.hidden = true; return; }
    el.replaceChildren();
    const label = document.createElement("span");
    label.className = "recent-label";
    label.textContent = "最近";
    el.appendChild(label);
    list.forEach((x) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "recent-chip";
      b.dataset.id = x.id;
      b.title = `${x.id} ${x.name}`;
      b.textContent = x.name || x.id;      // textContent：名稱來自外部資料，不當 HTML 解讀
      el.appendChild(b);
    });
    el.hidden = false;
  }
  $("#recent").addEventListener("click", (e) => {
    const b = e.target.closest(".recent-chip");
    if (!b) return;
    $("#stock-input").value = b.dataset.id;
    load(b.dataset.id);
  });

  async function load(stockId) {
    loading(true);
    hideError();
    try {
      const d = await api(`/api/stock/${encodeURIComponent(stockId)}`);
      S.state.stock = stockId;
      S.state.data = d;
      S.state.kline = null;
      S.state.industry = null;
      S.state.fundamentals = null;
      S.state.backtest = null;
      S.state.chu = null;
      S.state.verdict = null;
      S.state.news = null;
      renderCore(d);
      document.title = `${d.meta.stock_name} ${stockId} — 台股 AI 儀表板`;
      $("#stock-input").value = stockId;
      store.set("last_stock", stockId);
      pushRecent(stockId, d.meta.stock_name);
      renderRecent();
      syncHash();
      await runPageLoader(S.state.page);
      S.resizeAll();
    } catch (e) {
      // 留著上一檔的畫面，只在上方說明原因並提供重試
      showError(`${stockId}：${e.message}`, () => load(stockId));
      if (S.state.stock) $("#stock-input").value = S.state.stock;
    } finally {
      loading(false);
    }
  }

  async function runPageLoader(page) {
    const fn = PAGE_LOADERS[page];
    if (!fn) return;
    try {
      loading(true);
      await fn();
    } catch (e) {
      const a = $(`#nav a[data-page="${page}"]`);
      const name = a ? a.textContent.trim() : page;
      showError(`「${name}」這一頁的資料載入失敗：${e.message}`, () => runPageLoader(page));
    } finally {
      loading(false);
      S.resizeAll();
    }
  }

  // ----------------------------------------------------------------- 分頁
  function setTitle(page) {
    const a = $(`#nav a[data-page="${page}"]`);
    $("#page-title").textContent = a ? a.textContent.trim() : "台股 AI 儀表板";
  }

  function showPage(page) {
    S.state.page = page;
    setTitle(page);
    $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
    $$(".page").forEach((s) => { s.hidden = s.dataset.page !== page; });
    window.scrollTo({ top: 0, behavior: "instant" });
    // 分頁切換時容器才剛有寬度，等一幀再讓像素版面的圖重算
    requestAnimationFrame(() => {
      S.resizeAll();
      if (S.state.data) { P.health(S.state.data); P.buySellPower(S.state.data); P.strength(S.state.data); }
    });
    store.set("last_page", page);
    hideError();
    if (S.state.data) { syncHash(); runPageLoader(page); }
  }

  // 上一頁／下一頁，或直接改網址
  window.addEventListener("hashchange", () => {
    const h = parseHash();
    if (!h) return;
    if (h.stock && h.stock !== S.state.stock) {
      if (h.page !== S.state.page) {
        S.state.page = h.page;
        setTitle(h.page);
        $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === h.page));
        $$(".page").forEach((s) => { s.hidden = s.dataset.page !== h.page; });
      }
      load(h.stock);
    } else if (h.page !== S.state.page) {
      showPage(h.page);
    }
  });

  // 按 / 直接跳到搜尋框（正在輸入文字時不攔截）
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
    e.preventDefault();
    $("#stock-input").focus();
  });

  // --------------------------------------------------------- 手機版抽屜
  const setNav = (open) => {
    document.body.classList.toggle("nav-open", open);
    $("#nav-toggle").setAttribute("aria-expanded", String(open));
  };
  $("#nav-toggle").addEventListener("click", () => setNav(!document.body.classList.contains("nav-open")));
  $("#nav-backdrop").addEventListener("click", () => setNav(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setNav(false); });

  $$("#nav a").forEach((a) =>
    a.addEventListener("click", (e) => {
      e.preventDefault();
      setNav(false);
      showPage(a.dataset.page);
    }));

  // ----------------------------------------------------------------- 搜尋
  // 搜尋框（代號或中文名稱、下拉建議）由 search.js 處理，選定後呼叫 load
  window.SEARCH.init(load);

  $("#btn-refresh").addEventListener("click", async () => {
    await fetch("/api/cache/clear", { method: "POST" });
    toast("已清除後端快取");
    load(S.state.stock);
  });

  $("#btn-theme").addEventListener("click", () => {
    const light = document.documentElement.getAttribute("data-theme") === "light";
    document.documentElement.setAttribute("data-theme", light ? "dark" : "light");
    store.set("theme", light ? "dark" : "light");
    if (S.state.data) {
      renderCore(S.state.data);
      if (S.state.kline) T.klineChart();
      if (S.state.industry) { T.chainChart(S.state.industry); T.compareCharts(S.state.industry); }
      if (S.state.fundamentals) T.financeCharts(S.state.fundamentals);
    }
  });

  // --------------------------------------------------------- K線工作台控制
  $$("[data-period]").forEach((b) => b.addEventListener("click", async () => {
    $$("[data-period]").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    T.kl.period = b.dataset.period;
    await runPageLoader("kline");
  }));

  $("#kl-bars").addEventListener("change", async (e) => {
    T.kl.bars = Number(e.target.value);
    await runPageLoader("kline");
  });

  $$("[data-overlay]").forEach((b) => b.addEventListener("click", () => {
    const key = b.dataset.overlay;
    T.kl.overlays[key] = !T.kl.overlays[key];
    b.classList.toggle("active", T.kl.overlays[key]);
    T.klineChart();
  }));

  $$("[data-sub]").forEach((b) => b.addEventListener("click", () => {
    $$("[data-sub]").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    T.kl.sub = b.dataset.sub;
    T.klineSub();
  }));

  $$("[data-draw]").forEach((b) => b.addEventListener("click", () => {
    const mode = b.dataset.draw;
    const on = T.kl.drawMode !== mode;
    $$("[data-draw]").forEach((x) => x.classList.remove("active"));
    T.kl.drawMode = on ? mode : null;
    T.kl.pending = null;
    if (on) b.classList.add("active");
    toast(on ? `畫線模式：${b.textContent.trim()}（在圖上點擊）` : "已結束畫線模式");
  }));

  $("#draw-undo").addEventListener("click", () => {
    const arr = T.getDrawings();
    arr.pop();
    T.setDrawings(arr);
    T.klineChart();
    toast("已復原");
  });

  $("#draw-clear").addEventListener("click", () => {
    T.setDrawings([]);
    T.klineChart();
    toast("已清除全部畫線");
  });

  $("#news-days").addEventListener("change", () => runPageLoader("news"));

  // ------------------------------------------------------------- 回測控制
  $("#bt-run").addEventListener("click", async () => {
    loading(true);
    try { await T.runBacktest(); }
    catch (e) { toast("回測失敗：" + e.message, 5000); }
    finally { loading(false); }
  });

  // ================================================================= 匯出
  const stamp = () => new Date().toISOString().slice(0, 10);
  const prefix = () => {
    const d = S.state.data;
    return d ? `${d.meta.stock_id}_${d.meta.stock_name}` : "stock";
  };

  function visibleCharts() {
    const page = $(`.page[data-page="${S.state.page}"]`);
    if (!page) return [];
    return Object.entries(S.charts)
      .filter(([id, c]) => !c.isDisposed() && page.querySelector(`#${id}`))
      .map(([id, c]) => ({ id, c }));
  }

  function chartPNG(c) {
    return c.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: S.css("--panel") });
  }

  /** 把目前分頁的所有圖表拼成一張 PNG（自行排版，不需外部套件） */
  async function dashboardPNG() {
    const items = visibleCharts();
    if (!items.length) { toast("這一頁沒有圖表可匯出"); return; }
    const imgs = await Promise.all(items.map(({ c }) => new Promise((res) => {
      const im = new Image();
      im.onload = () => res(im);
      im.onerror = () => res(null);
      im.src = chartPNG(c);
    })));
    const good = imgs.filter(Boolean);
    if (!good.length) { toast("圖表尚未繪製完成"); return; }

    const pad = 24, head = 90;
    const width = Math.max(...good.map((i) => i.width)) + pad * 2;
    const height = good.reduce((s, i) => s + i.height + pad, pad) + head;
    const cv = document.createElement("canvas");
    cv.width = width; cv.height = height;
    const ctx = cv.getContext("2d");
    ctx.fillStyle = S.css("--bg"); ctx.fillRect(0, 0, width, height);
    ctx.fillStyle = S.css("--txt");
    ctx.font = "700 26px 'Microsoft JhengHei', sans-serif";
    const d = S.state.data;
    ctx.fillText(`${d.meta.stock_name}（${d.meta.stock_id}）台股 AI 儀表板`, pad, 44);
    ctx.fillStyle = S.css("--muted");
    ctx.font = "14px 'Microsoft JhengHei', sans-serif";
    ctx.fillText(`${d.quote.first_date} ～ ${d.quote.last_date}｜${d.meta.source}｜僅供參考，不構成投資建議`, pad, 70);

    let y = head;
    good.forEach((im) => { ctx.drawImage(im, pad, y); y += im.height + pad; });
    cv.toBlob((b) => download(`${prefix()}_${S.state.page}_${stamp()}.png`, b));
    toast("已匯出本頁 PNG");
  }

  async function allChartsPNG() {
    const items = visibleCharts();
    if (!items.length) { toast("這一頁沒有圖表可匯出"); return; }
    items.forEach(({ id, c }, i) => {
      setTimeout(() => download(`${prefix()}_${id}_${stamp()}.png`, chartPNG(c)), i * 320);
    });
    toast(`正在下載 ${items.length} 張圖表`);
  }

  function csvExport() {
    const d = S.state.data;
    if (!d) return;
    const s = d.series;
    const cols = ["date", "open", "high", "low", "close", "volume", "ma5", "ma10", "ma20", "ma60",
      "bb_up", "bb_low", "rsi14", "atr_pct", "macd_dif", "macd_dea", "macd_hist",
      "kd_k", "kd_d", "obv", "vwap20", "bias20"];
    const head = ["日期", "開盤", "最高", "最低", "收盤", "成交量(張)", "MA5", "MA10", "MA20", "MA60",
      "布林上", "布林下", "RSI14", "ATR%", "MACD_DIF", "MACD_DEA", "MACD柱",
      "K", "D", "OBV", "VWAP20", "20日乖離"];
    const lines = [head.join(",")];
    s.dates.forEach((dt, i) => {
      const o = s.ohlc[i] || [];
      const row = [dt, o[0], o[3], o[2], o[1], s.volume[i]];
      cols.slice(6).forEach((c) => row.push(s[c] ? s[c][i] : ""));
      lines.push(row.map((v) => (v === null || v === undefined ? "" : v)).join(","));
    });
    // BOM 讓 Excel 正確辨識 UTF-8
    download(`${prefix()}_日線資料_${stamp()}.csv`,
      new Blob(["﻿" + lines.join("\n")], { type: "text/csv;charset=utf-8" }));
    toast("已匯出 CSV");
  }

  async function offlineHTML() {
    const d = S.state.data;
    if (!d) return;
    const items = visibleCharts();
    const figures = items.map(({ id, c }) => {
      const title = (document.querySelector(`#${id}`)?.closest(".card")?.querySelector("header")?.innerText || id).trim();
      return `<figure><figcaption>${title}</figcaption><img src="${chartPNG(c)}" alt="${title}"></figure>`;
    }).join("");

    const reportHTML = $("#report").innerHTML;
    const html = `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<title>${d.meta.stock_name} ${d.meta.stock_id} 離線報告</title>
<style>
 body{background:#0e1024;color:#e9ecff;font-family:"Microsoft JhengHei",system-ui,sans-serif;
      margin:0;padding:28px;line-height:1.8}
 h1{font-size:24px;margin:0 0 4px} h3{margin:22px 0 8px} h4{margin:16px 0 4px;color:#9aa2d0}
 .meta{color:#9aa2d0;font-size:12px;margin-bottom:20px}
 figure{margin:0 0 22px;background:#1b1f44;border:1px solid #2e3566;border-radius:14px;padding:12px}
 figcaption{color:#9aa2d0;font-size:12px;margin-bottom:8px}
 img{max-width:100%;display:block;border-radius:8px}
 ul{margin:4px 0 0;padding-left:20px} li{font-size:13px}
 .warn-text{color:#ffc24b;font-size:12px}
 .note{color:#9aa2d0;font-size:12px}
 footer{margin-top:28px;border-top:1px solid #2e3566;padding-top:14px;color:#9aa2d0;font-size:11px}
</style></head><body>
<h1>${d.meta.stock_name}（${d.meta.stock_id}）台股 AI 儀表板離線報告</h1>
<div class="meta">產出時間 ${new Date().toLocaleString("zh-TW")}｜資料區間 ${d.quote.first_date} ～ ${d.quote.last_date}｜${d.meta.source}</div>
${reportHTML}
<h3>圖表（${S.state.page} 分頁）</h3>
${figures}
<footer>${d.meta.disclaimer} 本檔案為靜態快照，數值不會更新。</footer>
</body></html>`;
    download(`${prefix()}_離線報告_${stamp()}.html`,
      new Blob([html], { type: "text/html;charset=utf-8" }));
    toast("已匯出離線報告");
  }

  // 匯出選單：點按鈕開合，點外面或按 Esc 關閉
  const setMenu = (open) => {
    $("#export-list").hidden = !open;
    $("#export-toggle").setAttribute("aria-expanded", String(open));
  };
  $("#export-toggle").addEventListener("click", (e) => {
    e.stopPropagation();
    setMenu($("#export-list").hidden);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#export-menu")) setMenu(false);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setMenu(false); });

  $$("[data-export]").forEach((b) => b.addEventListener("click", async () => {
    setMenu(false);
    const kind = b.dataset.export;
    if (!S.state.data) { toast("尚未載入資料"); return; }
    try {
      loading(kind !== "print");
      if (kind === "dashboard") await dashboardPNG();
      else if (kind === "charts") await allChartsPNG();
      else if (kind === "csv") csvExport();
      else if (kind === "html") await offlineHTML();
      else if (kind === "print") window.print();
    } catch (e) {
      toast("匯出失敗：" + e.message, 5000);
    } finally {
      loading(false);
    }
  }));

  // --------------------------------------------------------------- 啟動
  // 有些圖的版面是用容器像素算出來的（星鏈的半徑、環形圖的圓心），
  // 單純 resize() 不會重算，寬度變了要整張重畫。
  let relayoutTimer = null;
  function relayout() {
    const d = S.state.data;
    if (!d) return;
    P.health(d); P.buySellPower(d); P.strength(d);
    if (S.state.industry && S.state.industry.available) {
      T.chainChart(S.state.industry);
      T.compareCharts(S.state.industry);
    }
    if (S.state.kline) T.klineChart();
    if (S.state.chu && S.state.page === "chu") window.CHU.render(S.state.chu);
    S.resizeAll();
  }
  window.addEventListener("resize", () => {
    S.resizeAll();
    clearTimeout(relayoutTimer);
    relayoutTimer = setTimeout(relayout, 220);
  });
  window.addEventListener("orientationchange", () => setTimeout(relayout, 300));

  (async function boot() {
    const t = store.get("theme", null);
    if (t) document.documentElement.setAttribute("data-theme", t);
    // 網址裡有指定就以網址為準（分享連結、重新整理），否則回到上次離開的地方
    const fromUrl = parseHash();
    const last = (fromUrl && fromUrl.stock) || store.get("last_stock", null);
    if (last) $("#stock-input").value = last;
    const stored = store.get("last_page", "overview");
    const page = fromUrl ? fromUrl.page : (PAGES().includes(stored) ? stored : "overview");

    T.bindPositionForm();
    try { healthInfo = await api("/api/health"); } catch (_) { /* 後端未就緒 */ }

    $$(".page").forEach((s) => { s.hidden = s.dataset.page !== page; });
    $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
    S.state.page = page;
    setTitle(page);

    await load($("#stock-input").value.trim() || "2330");
  })();
})();
