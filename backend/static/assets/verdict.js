/* AI 研判頁最上方的買進評等：結論、理由、失效條件、各面向分數、歷史驗證。 */
window.VERDICT = (() => {
  "use strict";
  const S = window.SR;
  const { $, fmt, int, signed, kv, table, isNum } = S;

  const TONE = { buy: "bull", lean_buy: "bull", wait_pullback: "warn", hold: "neutral",
                 lean_sell: "bear", sell: "bear" };
  const ANSWER = { buy: "可以列入買進考慮", lean_buy: "先等進場訊號", wait_pullback: "先等回檔",
                   hold: "先觀望", lean_sell: "目前不建議買進", sell: "不建議買進" };

  function render(v) {
    if (!v || !v.available) {
      $("#verdict-hero").innerHTML = `<p class="note">${(v && v.error) || "無法給出評等"}</p>`;
      ["#verdict-reasons", "#verdict-levels"].forEach((q) => { $(q).innerHTML = ""; });
      $("#t-verdict-comp").innerHTML = ""; $("#t-verdict-hist").innerHTML = "";
      $("#verdict-hist-note").innerHTML = "";
      return;
    }
    const tone = TONE[v.code] || "neutral";
    const pos = Math.max(0, Math.min(100, (v.score + 100) / 2));
    const t = v.thresholds;
    const mark = (x) => `<i style="left:${(x + 100) / 2}%"></i>`;

    $("#verdict-hero").innerHTML = `
      <div class="vd-head ${tone}">
        <span class="vd-q">依各項指標，這檔股票現在值得買嗎？</span>
        <b>${ANSWER[v.code]}</b>
        <em>${v.title}。${v.summary}</em>
      </div>
      <div class="vd-meter">
        <div class="vd-scale">
          <span>偏空</span><span>觀望</span><span>偏多</span>
        </div>
        <div class="vd-track">${mark(t.sell)}${mark(t.lean_sell)}${mark(t.lean_buy)}${mark(t.buy)}
          <u style="left:${pos}%"></u></div>
        <div class="vd-nums">
          <div><span>總分</span><b class="${v.score > 0 ? "bull" : v.score < 0 ? "bear" : ""}">${signed(v.score, 0)}</b><em>-100 ～ +100</em></div>
          <div><span>指標一致度</span><b>${v.confidence}%</b><em>同方向的面向占比</em></div>
          <div><span>資料涵蓋</span><b>${v.coverage}%</b><em>有資料的權重</em></div>
        </div>
      </div>
      <p class="vd-scope">${v.scope}</p>`;

    const li = (arr, cls, empty) => (arr.length
      ? arr.map((x) => `<li><b class="${cls}">${x.name}　${signed(x.points, 1)} 分</b>${x.text}</li>`).join("")
      : `<li class="muted">${empty}</li>`);
    $("#verdict-reasons").innerHTML = `
      <div class="vd-col"><h5 class="bull">支持買進的理由</h5><ul>${li(v.pros, "bull", "目前沒有明顯偏多的面向")}</ul></div>
      <div class="vd-col"><h5 class="bear">不支持買進的理由</h5><ul>${li(v.cons, "bear", "目前沒有明顯偏空的面向")}</ul></div>
      <div class="vd-col"><h5>這個結論在什麼情況下失效</h5>
        <ul>${v.invalidation.map((x) => `<li>${x}</li>`).join("")}</ul></div>`;

    const L = v.levels;
    $("#verdict-levels").innerHTML =
      kv("收盤價", fmt(L.close)) +
      kv("月線 MA20 / 季線 MA60", `${fmt(L.ma20)} / ${fmt(L.ma60)}`) +
      kv("近期壓力 / 支撐", `${fmt(L.resistance)} / ${fmt(L.support)}`) +
      kv("停損參考（收盤 − 2 倍 ATR）", `${fmt(L.stop_2atr)}（${signed(L.stop_pct)}%）`) +
      `<p class="note">停損參考只是依波動幅度換算的距離，不是建議價位。ATR 目前為 ${fmt(L.atr)}。</p>`;

    table($("#t-verdict-comp"),
      [{ key: "name", label: "面向" }, { key: "weight", label: "權重" },
       { key: "value", label: "方向" }, { key: "points", label: "貢獻分數" }, { key: "text", label: "依據" }],
      v.components,
      (r, c) => {
        if (c.key === "name") return `<td>${r.name}</td>`;
        if (c.key === "weight") return `<td>${r.weight}%</td>`;
        if (c.key === "value") {
          const word = r.value === null ? "無資料" : r.tone === "bull" ? "偏多" : r.tone === "bear" ? "偏空" : "中性";
          return `<td class="${r.tone === "bull" ? "pos" : r.tone === "bear" ? "neg" : ""}">${word}</td>`;
        }
        if (c.key === "points") return `<td class="${r.points > 0 ? "pos" : r.points < 0 ? "neg" : ""}">${isNum(r.points) ? signed(r.points, 1) : "--"}</td>`;
        return `<td class="wrap">${r.text}</td>`;
      });

    const h = v.history;
    const cell = (r, n) => (r["n" + n]
      ? `${signed(r["avg" + n])}%<small>　上漲 ${int(r["up" + n])}%</small>` : "--");
    table($("#t-verdict-hist"),
      [{ key: "name", label: "當時的評等" }, { key: "days", label: "天數" },
       { key: 10, label: "10 日後平均" }, { key: 20, label: "20 日後平均" }],
      [...h.buckets, h.baseline],
      (r, c) => {
        if (c.key === "name") return `<td class="${r.name === "全部交易日" ? "self" : ""}">${r.name}</td>`;
        if (c.key === "days") return `<td>${r.days}</td>`;
        const a = r["avg" + c.key];
        return `<td class="${a > 0 ? "pos" : a < 0 ? "neg" : ""}">${cell(r, c.key)}</td>`;
      });
    const cls = h.reliable === true ? "ok" : "warn";
    $("#verdict-hist-note").innerHTML =
      `<div class="caution ${cls}" style="font-weight:600;line-height:1.7">${h.conclusion}</div>
       <p class="note">${h.note}</p>`;
  }

  /** 進 AI 研判頁才向後端要評等；同一檔股票只抓一次 */
  async function load() {
    if (!(S.state.verdict && S.state.verdictFor === S.state.stock)) {
      $("#verdict-hero").innerHTML = `<p class="note">評等計算中…</p>`;
      S.state.verdict = await S.api(`/api/verdict/${S.state.stock}`);
      S.state.verdictFor = S.state.stock;
    }
    render(S.state.verdict);
  }

  return { render, load };
})();
