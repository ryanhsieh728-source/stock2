/* 朱家泓分析分頁：四大金剛、進場檢查表、轉折波圖、操作計畫、歷史訊號。
   為依公開著作方法整理的規則式檢查，非其本人意見。 */
window.CHU = (() => {
  "use strict";
  const S = window.SR;
  const { $, css, UP, DOWN, fmt, int, signed, kv, table, baseOpt, axisCat, axisVal,
          sliderZoom, line, setChart, clearChart, api, isNum } = S;

  const TONE = { bull: "偏多", bear: "偏空", neutral: "中性" };

  function verdict(c) {
    const v = c.verdict;
    const cls = v.side.startsWith("long") ? "bull" : v.side.startsWith("short") ? "bear" : "neutral";
    $("#chu-verdict").innerHTML = `
      <div class="chu-hero ${cls}">
        <span class="chu-trend">${c.trend}</span>
        <div><b>${v.label}</b>
          <em>多方條件 ${v.long_score}/${v.total}　空方條件 ${v.short_score}/${v.total}</em></div>
      </div>
      ${v.cautions.map((t) => `<p class="warn-text chu-caution">⚠ ${t}</p>`).join("")}
      <div class="chu-aux">${c.aux.map((a) =>
        `<span class="chu-chip ${a.tone}"><b>${a.name}</b>${a.text}</span>`).join("")}</div>
      <p class="note">${c.disclaimer}</p>`;
  }

  function pillars(c) {
    $("#chu-pillars").innerHTML = c.pillars.map((p) => `
      <div class="chu-pillar ${p.tone}">
        <div class="chu-pillar-head"><span>${p.name}</span><i>${TONE[p.tone]}</i></div>
        <b>${p.title}</b>
        <ul>${p.points.map((t) => `<li>${t}</li>`).join("")}</ul>
      </div>`).join("");
  }

  function checks(c) {
    const list = (rows) => rows.map((r) =>
      `<li class="${r.ok ? "ok" : "no"}"><i>${r.ok ? "✔" : "✕"}</i>${r.text}</li>`).join("");
    $("#chu-checks").innerHTML = `
      <div class="chu-check"><h5 class="bull">做多條件　${c.verdict.long_score}/${c.verdict.total}</h5>
        <ul>${list(c.long_checks)}</ul></div>
      <div class="chu-check"><h5 class="bear">做空條件　${c.verdict.short_score}/${c.verdict.total}</h5>
        <ul>${list(c.short_checks)}</ul></div>`;
  }

  function chart(c) {
    const s = c.series;
    const pivots = s.pivots.map((p) => ({
      coord: [p.i, p.price], value: p.type === "H" ? "頭" : "底",
      symbol: "circle", symbolSize: 15,
      symbolOffset: [0, p.type === "H" ? -14 : 14],
      itemStyle: { color: p.type === "H" ? UP() : DOWN() },
      label: { show: true, color: "#fff", fontSize: 9, fontWeight: 700, formatter: "{c}" },
    }));
    const sigs = s.signals.map((g) => ({
      coord: [g.i, g.side === "long" ? s.ohlc[g.i][2] : s.ohlc[g.i][3]],
      value: g.type, symbol: "triangle", symbolSize: 13,
      symbolRotate: g.side === "long" ? 0 : 180,
      symbolOffset: [0, g.side === "long" ? 30 : -30],
      itemStyle: { color: g.side === "long" ? "#ffc24b" : "#6fd3e8" },
      label: { show: false },
    }));

    setChart("c-chu", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect",
        data: ["日K", "MA5", "MA10", "MA20", "轉折波"] },
      grid: [{ left: 58, right: 62, top: 30, height: "58%" },
             { left: 58, right: 62, top: "74%", height: "14%" }],
      xAxis: [axisCat(s.dates, { axisLabel: { show: false } }), axisCat(s.dates, { gridIndex: 1 })],
      yAxis: [axisVal({ position: "right" }),
              axisVal({ gridIndex: 1, splitNumber: 2, axisLabel: { show: false } })],
      dataZoom: [sliderZoom([0, 1], 0)],
      series: [
        { name: "日K", type: "candlestick", data: s.ohlc, z: 3,
          itemStyle: { color: UP(), color0: DOWN(), borderColor: UP(), borderColor0: DOWN() },
          markPoint: { silent: true, data: [...pivots, ...sigs] } },
        line("MA5", s.ma5, "#7f8ff4", 1.2), line("MA10", s.ma10, "#46d39a", 1.2),
        line("MA20", s.ma20, "#ff8f7a", 1.6),
        { name: "轉折波", type: "line", data: s.zigzag, connectNulls: true, symbol: "none", z: 2,
          lineStyle: { color: css("--txt"), width: 1.1, type: "dashed", opacity: .55 },
          itemStyle: { color: css("--txt") } },
        { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: s.volume,
          itemStyle: { color: (p) => ((s.ret[p.dataIndex] || 0) >= 0 ? UP() : DOWN()), opacity: .6 } },
      ],
    }));
    $("#chu-chart-note").innerHTML =
      `<div class="legend">
         <span class="legend-chip"><i style="background:${UP()};height:9px;width:9px;border-radius:50%"></i>頭</span>
         <span class="legend-chip"><i style="background:${DOWN()};height:9px;width:9px;border-radius:50%"></i>底</span>
         <span class="legend-chip"><i style="background:#ffc24b"></i>▲ 多方進場訊號</span>
         <span class="legend-chip"><i style="background:#6fd3e8"></i>▼ 空方進場訊號</span>
       </div>
       轉折波以 5 日均線切分：收盤跌破 MA5 確認前一段的「頭」，站回 MA5 確認「底」。
       頭頭高＋底底高＝多頭，頭頭低＋底底低＝空頭，其餘為盤整。`;
  }

  function plan(c) {
    const p = c.plan;
    $("#chu-plan").innerHTML =
      kv("收盤價", fmt(p.close)) +
      kv("MA5 / MA10 / MA20", `${fmt(p.ma5)} / ${fmt(p.ma10)} / ${fmt(p.ma20)}`) +
      kv("與月線乖離", signed(p.bias20) + "%", Math.abs(p.bias20) >= 15 ? "bear" : "") +
      kv("若今日做多 → 停損", `${fmt(p.long_stop)}（${signed(p.long_stop_pct)}%）`) +
      kv("若今日做空 → 停損", `${fmt(p.short_stop)}（${signed(p.short_stop_pct)}%）`) +
      kv("近 20 日區間", `${fmt(p.box_low)} ～ ${fmt(p.box_high)}`) +
      kv("前一個底 / 頭", `${fmt(p.last_low_pivot)} / ${fmt(p.last_high_pivot)}`) +
      `<ol class="chu-rules">${p.rules.map((r) => `<li>${r}</li>`).join("")}</ol>`;
  }

  function signals(c) {
    const st = c.stats;
    const stat = (name, x, cls) => x.count
      ? `<div class="stat"><span>${name}（${x.count} 次）</span>
           <b class="sm ${cls}">5 日方向正確 ${int(x.hit5)}%</b>
           <span style="margin:4px 0 0">平均 ${signed(x.avg5)}%｜10 日 ${isNum(x.hit10) ? int(x.hit10) + "%" : "--"}、${signed(x.avg10)}%</span></div>`
      : `<div class="stat"><span>${name}</span><b class="sm">無樣本</b></div>`;
    $("#chu-stats").innerHTML = stat("多方訊號", st.long, "up") + stat("空方訊號", st.short, "down");

    table($("#t-chu"),
      [{ key: "date", label: "日期" }, { key: "type", label: "訊號" }, { key: "price", label: "收盤" },
       { key: "stop", label: "停損" }, { key: "ret5", label: "後5日" }, { key: "ret10", label: "後10日" }],
      c.signals,
      (r, col) => {
        if (col.key === "date") return `<td>${r.date}</td>`;
        if (col.key === "type") return `<td class="${r.side === "long" ? "pos" : "neg"}">${r.type}${r.attack_volume ? "・量" : ""}</td>`;
        if (col.key === "price" || col.key === "stop") return `<td>${fmt(r[col.key])}</td>`;
        const v = r[col.key];
        return `<td class="${v > 0 ? "pos" : v < 0 ? "neg" : ""}">${isNum(v) ? signed(v) + "%" : "未滿"}</td>`;
      });
    $("#chu-sig-note").textContent =
      `統計範圍為近 ${st.span_bars} 個交易日。「後 5 日／10 日」是訊號日收盤之後的股價漲跌；` +
      `方向正確率對空方訊號是指股價下跌的比例。樣本數少時統計沒有代表性，且未計交易成本。`;
  }

  function render(c) {
    if (!c.available) {
      $("#chu-verdict").innerHTML = `<p class="note">${c.error || "無法分析"}</p>`;
      ["#chu-pillars", "#chu-checks", "#chu-plan", "#chu-stats"].forEach((q) => { $(q).innerHTML = ""; });
      clearChart("c-chu");
      return;
    }
    verdict(c); pillars(c); checks(c); chart(c); plan(c); signals(c);
  }

  async function load() {
    if (!(S.state.chu && S.state.chuFor === S.state.stock)) {
      S.state.chu = await api(`/api/chu/${S.state.stock}`);
      S.state.chuFor = S.state.stock;
    }
    render(S.state.chu);
  }

  return { load, render };
})();
