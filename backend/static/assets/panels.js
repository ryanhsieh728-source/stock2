/* 總覽、主力動能、籌碼風險、基本面的面板繪製。 */
window.PANELS = (() => {
  "use strict";
  const S = window.SR;
  const { $, css, UP, DOWN, PALETTE, fmt, int, signed, pct, dirCls, kv, table,
          baseOpt, axisCat, axisVal, sliderZoom, line, setChart, clearChart, donut } = S;

  // ------------------------------------------------------------- 頂部數字卡
  function stats(d) {
    const q = d.quote;
    const dir = q.change > 0 ? "up" : q.change < 0 ? "down" : "";
    // 頁首行情列：名稱與價格放大成主角，其餘數字收成一排小指標，
    // 取代原本 10 張等大的卡片（手機上會先佔掉一整個螢幕）。
    const arrow = q.change > 0 ? "▲" : q.change < 0 ? "▼" : "—";
    const amp = q.low ? (q.high - q.low) / q.low * 100 : null;
    const metrics = [
      ["開盤", fmt(q.open)], ["最高", fmt(q.high)], ["最低", fmt(q.low)],
      ["振幅", amp === null ? "--" : fmt(amp) + "%"],
      ["成交量", int(q.volume) + " 張"], ["成交筆數", int(q.deal_count)],
      ["綜合評分", `${d.decision.overall}・${d.decision.grade} 級`],
      ["資料日", q.last_date],
    ];
    $("#stats").innerHTML = `
      <div class="quote-main">
        <div class="quote-id">
          <b>${d.meta.stock_name}</b>
          <span>${d.meta.stock_id}${d.meta.industry ? "・" + d.meta.industry : ""}</span>
        </div>
        <div class="quote-price ${dir}">
          <b>${fmt(q.close)}</b>
          <span>${arrow} ${fmt(Math.abs(q.change))}（${signed(q.change_pct)}%）</span>
        </div>
      </div>
      <div class="quote-metrics">${metrics
        .map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("")}</div>`;

    $("#range-line").textContent =
      `資料區間 ${q.first_date} ～ ${q.last_date}（${q.bars} 個交易日）` +
      `｜更新於 ${d.meta.generated_at.replace("T", " ")}`;
    $("#stock-name").textContent = d.meta.stock_name;
    $("#source-chip").querySelector("span").textContent = "資料來源：" + d.meta.source;
    $("#disclaimer").textContent = d.meta.disclaimer +
      " 分數為規則式指標，非獲利機率；情境圖為歷史報酬常態假設的模型情境，非預測保證。未取得分點持股，無法辨認實際主力。資料不足不繪圖。";

    const warn = $("#warnings");
    if (d.meta.warnings && d.meta.warnings.length) {
      warn.hidden = false;
      warn.innerHTML = "部分資料未取得，相關面板會留空：<ul>" +
        d.meta.warnings.map((w) => `<li>${w}</li>`).join("") + "</ul>";
    } else warn.hidden = true;
  }

  // ------------------------------------------------------------- 01 主K線圖
  function mainChart(d) {
    const s = d.series, z = d.zones, fv = d.panels.fair_value;
    const marks = [];
    if (z.resistance) marks.push({ yAxis: z.resistance, name: "壓力區 " + fmt(z.resistance) });
    if (z.support) marks.push({ yAxis: z.support, name: "支撐區 " + fmt(z.support) });
    if (z.vwap20) marks.push({ yAxis: z.vwap20, name: "成交均價 " + fmt(z.vwap20) });
    if (fv && fv.available) marks.push({ yAxis: fv.fair, name: "合理價 " + fmt(fv.fair) });

    setChart("c-main", baseOpt({
      legend: { data: ["日K", "MA5", "MA10", "MA20", "MA60", "布林上", "布林下"], top: 0,
        textStyle: { color: css("--muted") }, itemGap: 10, icon: "roundRect" },
      grid: [{ left: 56, right: 60, top: 30, height: "52%" },
             { left: 56, right: 60, top: "68%", height: "14%" }],
      xAxis: [axisCat(s.dates, { axisLabel: { show: false } }), axisCat(s.dates, { gridIndex: 1 })],
      yAxis: [axisVal({ position: "right" }),
              axisVal({ gridIndex: 1, splitNumber: 2, axisLabel: { show: false } })],
      dataZoom: [sliderZoom([0, 1])],
      series: [
        { name: "日K", type: "candlestick", data: s.ohlc, z: 2,
          itemStyle: { color: UP(), color0: DOWN(), borderColor: UP(), borderColor0: DOWN() },
          markLine: { symbol: "none", silent: true,
            label: { show: !S.isMobile(), position: "insideEndTop", color: css("--muted"), fontSize: 10, formatter: (p) => p.name },
            lineStyle: { color: css("--accent"), type: "dashed", width: 1 }, data: marks } },
        line("MA5", s.ma5, "#7f8ff4"), line("MA10", s.ma10, "#46d39a"),
        line("MA20", s.ma20, "#ff8f7a"), line("MA60", s.ma60, "#9aa2d0", 1, "dotted"),
        line("布林上", s.bb_up, "#e0b25c", 1, "dashed"), line("布林下", s.bb_low, "#e0b25c", 1, "dashed"),
        { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: s.volume,
          itemStyle: { color: (p) => ((s.ret[p.dataIndex] || 0) >= 0 ? UP() : DOWN()), opacity: 0.65 } },
      ],
    }));
  }

  /** 手機上價位標籤會壓到 K 棒，所以圖上不標字，改列在圖的下方 */
  function mainNote(d) {
    const z = d.zones, fv = d.panels.fair_value;
    const parts = [];
    if (z.resistance) parts.push(`壓力 <b>${fmt(z.resistance)}</b>`);
    if (z.vwap20) parts.push(`均價 <b>${fmt(z.vwap20)}</b>`);
    if (fv && fv.available) parts.push(`合理價 <b>${fmt(fv.fair)}</b>`);
    if (z.support) parts.push(`支撐 <b>${fmt(z.support)}</b>`);
    const el = $("#main-note");
    if (el) el.innerHTML = "圖上虛線由上而下：" + parts.join("｜");
  }

  // --------------------------------------------------------- 02 AI 決策核心
  function decision(d) {
    const dec = d.decision, fv = d.panels.fair_value;
    $("#decision").innerHTML =
      `<div class="caution ${dec.caution ? "warn" : "ok"}">${dec.caution ? "⚠ 留意風險" : "✔ 結構尚穩"}</div>` +
      kv("趨勢判斷", dec.trend_label,
         dec.trend_label.includes("多") ? "bull" : dec.trend_label.includes("空") ? "bear" : "neutral") +
      kv("短線狀態", dec.short_term_state) +
      kv("主力行為", dec.dealer.label, dec.dealer.tone) +
      kv("籌碼結構", `${dec.chip_label}（${dec.chip_health} 分）`) +
      kv("技術結構度", dec.tech_structure + " 分") +
      kv("隔日沖風險", dec.overnight_risk + "%") +
      kv("壓力區 / 支撐區", `${fmt(d.zones.resistance)} / ${fmt(d.zones.support)}`) +
      kv("成交均價（20日）", fmt(d.zones.vwap20)) +
      (fv && fv.available ? kv("合理價參考", fmt(fv.fair)) : "");
  }

  // ------------------------------------------------------------ 03 多維雷達
  function radar(d) {
    setChart("c-radar", baseOpt({
      tooltip: { trigger: "item" },
      radar: {
        indicator: d.radar.map((r) => ({ name: r.name, max: 100 })),
        radius: "64%", center: ["50%", "52%"],
        axisName: { color: css("--muted"), fontSize: 11 },
        splitLine: { lineStyle: { color: css("--line") } },
        splitArea: { areaStyle: { color: ["transparent"] } },
        axisLine: { lineStyle: { color: css("--line") } },
      },
      series: [{ type: "radar", symbolSize: 4, data: [{
        value: d.radar.map((r) => r.value), name: "評分",
        lineStyle: { color: css("--accent") }, itemStyle: { color: css("--accent") },
        areaStyle: { color: css("--accent"), opacity: 0.18 } }] }],
    }));
    $("#grade-line").innerHTML = `綜合評分 <b>${d.decision.overall} / 100</b> ・ 等級 <b>${d.decision.grade}</b>`;
  }

  // --------------------------------------------------------- 04 籌碼熱區圖
  function heatZones(d) {
    const h = d.panels.heat_zones;
    if (!h.available) { $("#heat-zones").innerHTML = "<p class='note'>量價資料不足。</p>"; return; }
    const colors = ["#ff8f7a", "#ffc24b", "#7f8ff4", "#6fd3e8", "#46d39a"];
    $("#heat-zones").innerHTML =
      h.items.map((i, n) => `
        <div class="zone-row">
          <span class="dot" style="background:${colors[n % colors.length]}"></span>
          <span class="zone-name">${i.name}</span>
          <span class="bar"><i style="width:${i.value}%;background:${colors[n % colors.length]}"></i></span>
          <em>${i.value}%</em>
        </div>`).join("") +
      `<p class="note">${h.note}${h.dense_range ? `<br>密集區價格帶：${fmt(h.dense_range[0])} ～ ${fmt(h.dense_range[1])}` : ""}</p>`;
  }

  // ----------------------------------------------------------- 05 風險雷達
  function riskRadar(d) {
    const r = d.panels.risk_radar;
    setChart("c-riskradar", baseOpt({
      tooltip: { trigger: "item" },
      radar: {
        indicator: r.axes.map((a) => ({ name: a.name, max: 100 })),
        radius: "60%", center: ["50%", "52%"],
        axisName: { color: css("--muted"), fontSize: 11 },
        splitLine: { lineStyle: { color: css("--line") } },
        splitArea: { areaStyle: { color: ["transparent"] } },
        axisLine: { lineStyle: { color: css("--line") } },
      },
      series: [{ type: "radar", symbolSize: 4, data: [{
        value: r.axes.map((a) => a.value), name: "風險",
        lineStyle: { color: UP() }, itemStyle: { color: UP() },
        areaStyle: { color: UP(), opacity: 0.16 } }] }],
    }));
    $("#risk-index").innerHTML = `主力風險指數 <b>${r.index}%</b>（${r.level}）`;
  }

  // ------------------------------------------------------ 06 情境路徑圖
  function forecast(d) {
    const f = d.panels.forecast;
    if (!f.available) { clearChart("c-forecast"); $("#forecast-note").textContent = "資料不足。"; return; }
    const band = (name, data, color, opacity) => ({
      name, type: "line", data, symbol: "none", smooth: true,
      lineStyle: { width: name === "中位情境" ? 2 : 1, color, type: name === "中位情境" ? "solid" : "dashed" },
      itemStyle: { color }, areaStyle: undefined, opacity,
    });
    setChart("c-forecast", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 60, right: 24, top: 30, bottom: 26 },
      xAxis: axisCat(f.horizons),
      yAxis: axisVal({ name: "價格" }),
      series: [
        band("樂觀 90%", f.bands.p90, "#46d39a"),
        band("偏多 75%", f.bands.p75, "#6fd3e8"),
        band("中位情境", f.bands.p50, css("--accent")),
        band("偏空 25%", f.bands.p25, "#ffc24b"),
        band("保守 10%", f.bands.p10, UP()),
      ],
    }));
    $("#forecast-note").innerHTML =
      `10 日情境分布：上漲 <b>${f.prob_up}%</b>、震盪 <b>${f.prob_flat}%</b>、下跌 <b>${f.prob_down}%</b>` +
      `｜方向估計 <b>${f.direction} ${f.direction_pct}%</b>｜年化漂移 ${signed(f.annual_drift, 1)}%` +
      `｜年化波動 ${fmt(f.annual_vol, 1)}%<br>${f.note}`;
  }

  // -------------------------------------------------- 07 成交價格結構分布
  function volumeProfile(d) {
    const vp = d.volume_profile || [];
    if (!vp.length) { clearChart("c-vp"); return; }
    const close = d.quote.close;
    setChart("c-vp", baseOpt({
      grid: { left: 70, right: 24, top: 16, bottom: 26 },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" },
        backgroundColor: css("--panel-2"), borderColor: css("--line"),
        textStyle: { color: css("--txt"), fontSize: 11 } },
      xAxis: axisVal({ name: "張" }),
      yAxis: { type: "category", data: vp.map((v) => fmt(v.price, 1)),
        axisLine: { lineStyle: { color: css("--line") } },
        axisLabel: { color: css("--muted") }, splitLine: { show: false } },
      series: [{
        name: "成交量", type: "bar", data: vp.map((v) => v.volume),
        itemStyle: { color: (p) => (vp[p.dataIndex].price > close ? UP() : DOWN()), opacity: 0.75 },
      }],
    }));
    $("#vp-note").textContent =
      `紅色為目前股價上方（潛在套牢賣壓），綠色為下方（潛在支撐）。目前收盤 ${fmt(close)}。`;
  }

  // ------------------------------------------------------- 08 法人行為計量
  function institutional(d) {
    const c = d.institutional.chart;
    if (!c.dates.length) {
      clearChart("c-inst"); $("#inst-note").textContent = "未取得法人買賣超資料。"; return;
    }
    const pal = PALETTE();
    setChart("c-inst", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 64, right: 20, top: 30, bottom: 40 },
      xAxis: axisCat(c.dates),
      yAxis: axisVal({ name: "張" }),
      dataZoom: [sliderZoom(0, 0)],
      series: c.series.map((s, i) => ({
        name: s.name, type: "bar", stack: "inst", data: s.data,
        itemStyle: { color: pal[i % pal.length] },
      })),
    }));
    $("#inst-note").textContent =
      `近 5 日合計 ${int(d.institutional.net5)} 張，近 20 日合計 ${int(d.institutional.net20)} 張（正數為買超）。`;
  }

  function instTable(d) {
    const rows = d.institutional.table;
    const el = $("#t-inst");
    if (!rows || !rows.length) { el.innerHTML = "<tbody><tr><td>無資料</td></tr></tbody>"; return; }
    const cols = Object.keys(rows[0]).map((k) => ({ key: k, label: k === "date" ? "日期" : k }));
    table(el, cols, rows, (r, c) => {
      if (c.key === "date") return `<td>${r[c.key]}</td>`;
      const v = r[c.key];
      return `<td class="${v > 0 ? "pos" : v < 0 ? "neg" : ""}">${int(v)}</td>`;
    });
  }

  function instCumulative(d) {
    const c = d.institutional.chart;
    if (!c.dates.length) { clearChart("c-instcum"); return; }
    const pal = PALETTE();
    const series = c.series.map((s, i) => {
      let acc = 0;
      return line(s.name, s.data.map((v) => (acc += v || 0)), pal[i % pal.length], 1.5, "solid");
    });
    setChart("c-instcum", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 70, right: 20, top: 30, bottom: 26 },
      xAxis: axisCat(c.dates), yAxis: axisVal({ name: "累積張數" }),
      series,
    }));
  }

  // ------------------------------------------------------- 09 短線風險評分
  function risk(d) {
    const r = d.risk;
    $("#risk").innerHTML =
      r.items.map((i) => {
        const w = i.value === null ? 0 : i.value;
        return `<div class="risk-row"><span>${i.name}</span>` +
          `<span class="bar"><i class="${w >= 60 ? "hot" : ""}" style="width:${w}%"></i></span>` +
          `<em>${i.value === null ? "--" : i.value + "%"}</em></div>`;
      }).join("") +
      `<div class="risk-total"><span>風險指數</span><span>${r.index}%（${r.level}）</span></div>`;
  }

  // =============================================== 主力動能頁
  function energy(d) {
    const e = d.panels.energy;
    $("#energy").innerHTML = `
      <div class="energy-bar">
        <i class="up" style="width:${e.bull}%"></i><i class="down" style="width:${e.bear}%"></i>
      </div>
      <div class="energy-legend">
        <span class="bull">多方能量 ${e.bull}%</span><span class="bear">空方能量 ${e.bear}%</span>
      </div>
      ${kv("多空比", e.label, e.bull >= 50 ? "bull" : "bear")}
      <p class="note">以近 ${e.window} 日紅K（收盤≥開盤）與黑K的成交量比較。</p>`;
  }

  function health(d) {
    S.multiDonut("c-health", d.panels.health, ["#46d39a", "#ffc24b", "#7f8ff4", "#ff8f7a"], 2);
  }

  // 信號燈已併入最上方的結論卡（dealer），這裡保留空函式讓既有呼叫不出錯
  function lights() {}

  function sentiment(d) {
    const s = d.panels.sentiment;
    const row = (name, v) => {
      const cls = v >= 55 ? "bull" : v <= 45 ? "bear" : "";
      const word = v >= 70 ? "明顯偏熱" : v >= 55 ? "偏熱" : v <= 30 ? "明顯偏冷" : v <= 45 ? "偏冷" : "與平時相當";
      return `<div class="senti-row">
        <div class="senti-head"><span>${name}</span><b class="${cls}">${v}%<small>${word}</small></b></div>
        <div class="bar mid"><i class="${cls}" style="width:${v}%"></i></div></div>`;
    };
    $("#sentiment").innerHTML =
      row("法人情緒", s.法人情緒) + row("主力情緒", s.主力情緒) + row("散戶情緒", s.散戶情緒) +
      `<p class="note">中間的刻度是 50%，代表與這檔股票平時相當。${s.note}</p>`;
  }

  function confidence(d) {
    const c = d.panels.confidence;
    $("#confidence").innerHTML =
      `<div class="risk-total" style="border:0;padding:0 0 6px"><span>AI CONFIDENCE</span><span>${c.confidence}%</span></div>` +
      c.items.map((i) => {
        const w = i.value === null ? 0 : i.value;
        return `<div class="risk-row"><span>${i.name}</span>` +
          `<span class="bar"><i style="width:${w}%"></i></span>` +
          `<em>${i.value === null ? "--" : i.value + "%"}</em></div>`;
      }).join("") +
      `<p class="note">資料完整度＝成功取得的資料集比例；訊號穩定度看近 10 日均線關係翻轉次數；
        策略適用度以 ADX 判斷是否處於趨勢盤。</p>`;
  }

  function chipFlow(d) {
    const f = d.panels.chip_flow;
    const tile = (name, main, sub, cls) =>
      `<div class="flow-tile"><span>${name}</span><b class="${cls}">${main}</b>${sub ? `<em>${sub}</em>` : ""}</div>`;
    const rows =
      f.institutional.map((i) => tile(i.name, signed(i.value, 0) + " 張", "", dirCls(i.value))).join("") +
      f.margin.map((m) => tile(m.name, int(m.value) + " 張", "較前日 " + signed(m.change, 0), dirCls(m.change))).join("");
    $("#chipflow").innerHTML = rows || "<p class='note'>未取得籌碼資料。</p>";
    if (f.spark && f.spark.length) {
      setChart("c-spark", baseOpt({
        grid: { left: 4, right: 4, top: 6, bottom: 4 },
        tooltip: { show: false },
        xAxis: { type: "category", show: false, data: f.spark.map((_, i) => i) },
        yAxis: { type: "value", show: true, scale: true, axisLabel: { show: false },
          axisLine: { show: false }, axisTick: { show: false },
          splitLine: { lineStyle: { color: css("--line"), opacity: .3 } } },
        series: [{ type: "line", data: f.spark, symbol: "none", smooth: true,
          lineStyle: { color: css("--accent"), width: 1.6 },
          areaStyle: { color: css("--accent"), opacity: .14 } }],
      }));
    } else clearChart("c-spark");
  }

  function buySellPower(d) {
    const p = d.panels.buy_sell_power;
    if (!p.available) { clearChart("c-power"); $("#power-note").textContent = "未取得法人資料。"; return; }
    S.multiDonut("c-power", p.items, [UP(), "#ffc24b", DOWN(), "#7f8ff4"], 2);
    $("#power-note").textContent = p.note;
  }

  function strength(d) {
    const s = d.panels.strength;
    S.multiDonut("c-strength", s.items, [UP(), DOWN(), "#7f8ff4"], 3);
    $("#strength-note").textContent = `信號等級：${s.level} 級區　（${s.note}）`;
  }

  function dealer(d) {
    // 整頁的結論卡：主力語意放最大，旁邊是支撐這個結論的四個數字，再來是四個燈號
    const dec = d.decision, p = d.panels;
    const rsi = (d.series.rsi14 || []).slice(-1)[0];
    const toneWord = { bull: "偏多", bear: "偏空", neutral: "中性" }[dec.dealer.tone] || "中性";
    const tile = (name, main, sub, cls) =>
      `<div class="flow-tile"><span>${name}</span><b class="${cls}">${main}</b><em>${sub}</em></div>`;
    $("#dealer").innerHTML = `
      <div class="flow-verdict ${dec.dealer.tone}">
        <span class="flow-tag">主力語意・${toneWord}</span>
        <b>${dec.dealer.label}</b>
        <em>綜合評分 ${dec.overall} 分・${dec.grade} 級　籌碼${dec.chip_label}</em>
      </div>
      <div class="flow-tiles">
        ${tile("近 5 日三大法人", signed(d.institutional.net5, 0) + " 張", "正數為買超", dirCls(d.institutional.net5))}
        ${tile("近 20 日三大法人", signed(d.institutional.net20, 0) + " 張", "正數為買超", dirCls(d.institutional.net20))}
        ${tile("收盤相對 20 日均價", signed(dec.dealer.rel_vwap_pct) + "%", "高於均價為正", dirCls(dec.dealer.rel_vwap_pct))}
        ${tile("多空比", p.energy.label, `RSI ${S.isNum(rsi) ? fmt(rsi, 0) : "--"}`, p.energy.bull >= 50 ? "bull" : "bear")}
      </div>
      <div class="flow-lights">${p.lights.map((l) => `
        <div class="light-row"><span class="light ${l.color}"></span>
          <div><b>${l.name}</b><em>${l.label}</em></div></div>`).join("")}</div>
      <p class="flow-note">${dec.dealer.note}
        <span class="warn-text">本系統無分點進出資料，無法辨認實際主力；此處為法人與價量推導的規則式說法。</span></p>`;
  }

  // =============================================== 籌碼風險頁
  function marginChart(d) {
    const m = d.margin;
    if (!m.available) { clearChart("c-margin2"); $("#margin-note").textContent = "未取得融資券資料。"; return; }
    setChart("c-margin2", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 68, right: 60, top: 30, bottom: 26 },
      xAxis: axisCat(m.dates),
      yAxis: [axisVal({ name: "融資(張)" }), axisVal({ name: "融券(張)", position: "right" })],
      series: [
        line("融資餘額", m.margin_balance, "#ff8f7a", 1.5, "solid", { areaStyle: { opacity: .12 } }),
        line("融券餘額", m.short_balance, "#46d39a", 1.5, "solid", { yAxisIndex: 1 }),
      ],
    }));
    $("#margin-note").textContent =
      `最新融資餘額 ${int(m.margin_latest)} 張、融券餘額 ${int(m.short_latest)} 張。融資減少通常代表槓桿退場。`;
  }

  function shareholding(d) {
    const sh = d.shareholding || {};
    if (!sh.available) {
      clearChart("c-share");
      $("#share-note").textContent = "未取得外資持股資料。";
      $("#share-stats").innerHTML = "";
      return;
    }
    setChart("c-share", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 58, right: 62, top: 30, bottom: 26 },
      xAxis: axisCat(sh.dates),
      yAxis: [axisVal({ name: "持股比率 %" }), axisVal({ name: "收盤價", position: "right" })],
      series: [
        line("外資持股比率 %", sh.ratio, "#7f8ff4", 1.8),
        line("收盤價", sh.close, "#ffc24b", 1.2, "solid", { yAxisIndex: 1 }),
      ],
    }));
    $("#share-note").textContent =
      `目前外資持股 ${fmt(sh.latest)}%｜近 20 日 ${signed(sh.chg20)} 個百分點｜` +
      `近一年 ${signed(sh.chg1y)} 個百分點（共 ${sh.span_days} 個交易日）`;
    $("#share-stats").innerHTML =
      kv("外資持股比率", pct(sh.latest, 2)) +
      kv("近 20 日增減", signed(sh.chg20) + " 個百分點", dirCls(sh.chg20)) +
      kv("近一年增減", signed(sh.chg1y) + " 個百分點", dirCls(sh.chg1y)) +
      kv("尚可投資比率", pct(sh.remain, 2)) +
      kv("外資投資上限", pct(sh.limit, 0)) +
      `<p class="note">資料為集保／證交所申報，申報日偶有落後一個交易日。
        持股比率持續下降代表外資在調節，是籌碼面的中期訊號。</p>`;
  }

  // =============================================== 基本面頁
  function revenue(d) {
    const r = (d.fundamentals || {}).revenue;
    if (!r) { clearChart("c-rev"); $("#rev-note").textContent = "未取得月營收資料（ETF 無此資料）。"; return; }
    setChart("c-rev", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 62, right: 54, top: 30, bottom: 56 },
      xAxis: axisCat(r.labels, { axisLabel: { color: css("--muted"), rotate: 45, fontSize: 10 } }),
      yAxis: [axisVal({ name: "億元" }), axisVal({ name: "%", position: "right" })],
      series: [
        { name: "營收(億)", type: "bar", data: r.values,
          itemStyle: { color: (p) => ((r.yoy[p.dataIndex] || 0) >= 0 ? UP() : DOWN()), opacity: .8 } },
        line("年增率%", r.yoy, "#ffc24b", 1.7, "solid", { yAxisIndex: 1, symbol: "circle", symbolSize: 4 }),
        line("月增率%", r.mom, "#9aa2d0", 1, "dashed", { yAxisIndex: 1 }),
      ],
    }));
    $("#rev-note").innerHTML =
      `最新 ${r.latest_label}：<b>${fmt(r.latest_value)} 億</b>｜年增 <b>${signed(r.latest_yoy)}%</b>｜` +
      `月增 <b>${signed(r.latest_mom)}%</b><br>柱色紅＝年增、綠＝年減。`;
  }

  function river(d) {
    const rv = (d.fundamentals || {}).river;
    if (!rv || !rv.available) { clearChart("c-river"); $("#river-note").textContent = "未取得評價資料。"; return; }
    const names = Object.keys(rv.series);
    const grids = names.map((_, i) => ({ left: 58, right: 24, top: 28 + i * 50 + "%", height: "36%" }));
    const bandLine = (bands) => ({
      symbol: "none", silent: true,
      label: { position: "insideEndTop", color: css("--muted"), fontSize: 9, formatter: (p) => p.name },
      lineStyle: { color: css("--line"), type: "dashed", width: 1 },
      data: Object.entries(bands).map(([k, v]) => ({ yAxis: v, name: k.replace("p", "") + "%" })),
    });
    setChart("c-river", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: grids,
      xAxis: names.map((_, i) => axisCat(rv.dates, { gridIndex: i, axisLabel: { show: i === names.length - 1, color: css("--muted") } })),
      yAxis: names.map((n, i) => axisVal({ gridIndex: i, name: n })),
      series: names.map((n, i) => ({
        name: n, type: "line", xAxisIndex: i, yAxisIndex: i, data: rv.series[n],
        symbol: "none", lineStyle: { color: i === 0 ? "#ffc24b" : "#7f8ff4", width: 1.3 },
        itemStyle: { color: i === 0 ? "#ffc24b" : "#7f8ff4" },
        markLine: bandLine(rv.bands[n]),
      })),
    }));
    $("#river-note").innerHTML =
      names.map((n) => {
        const l = rv.latest[n];
        return `${n} <b>${fmt(l.value)}</b> 倍（百分位 ${l.pctile}%，<b>${l.zone}</b>）`;
      }).join("｜") + `<br>${rv.note}`;
  }

  function dividends(d, fundamentals) {
    const dv = (fundamentals || {}).dividends;
    if (!dv || !dv.available) { clearChart("c-div"); $("#div-note").textContent = "未取得股利資料（ETF 或新上市公司可能無此資料）。"; return; }
    setChart("c-div", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 54, right: 54, top: 30, bottom: 30 },
      xAxis: axisCat(dv.years),
      yAxis: [axisVal({ name: "元" }), axisVal({ name: "殖利率 %", position: "right" })],
      series: [
        { name: "現金股利", type: "bar", stack: "d", data: dv.cash, itemStyle: { color: "#e0c15c" } },
        { name: "股票股利", type: "bar", stack: "d", data: dv.stock, itemStyle: { color: "#9b8cf0" } },
        line("平均殖利率 %", dv.yield_pct, UP(), 1.6, "solid",
             { yAxisIndex: 1, symbol: "circle", symbolSize: 4 }),
      ],
    }));
    $("#div-note").innerHTML =
      `最近 ${dv.latest_year} 年度：現金 <b>${fmt(dv.latest_cash)}</b> 元、股票 <b>${fmt(dv.latest_stock)}</b> 元` +
      `｜連續配發現金 <b>${dv.consecutive_years}</b> 年<br>${dv.note}`;
  }

  return {
    stats, mainChart, mainNote, decision, radar, heatZones, riskRadar, forecast, volumeProfile,
    institutional, instTable, instCumulative, risk,
    energy, health, lights, sentiment, confidence, chipFlow, buySellPower, strength, dealer,
    marginChart, shareholding, revenue, river, dividends,
  };
})();
