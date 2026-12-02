/* K線工作台（含畫線工具）、產業星鏈／比較、財報、回測、持倉、報告、匯出。 */
window.TOOLS = (() => {
  "use strict";
  const S = window.SR;
  const { $, $$, css, UP, DOWN, PALETTE, fmt, int, signed, pct, dirCls, kv, table,
          baseOpt, axisCat, axisVal, sliderZoom, line, setChart, clearChart, chart,
          api, store, download, toast, isNum } = S;

  // ======================================================= K 線工作台
  const kl = {
    period: "D", bars: 120,
    overlays: { ma: true, bb: true, pattern: true },
    sub: "atr",
    drawMode: null,
    pending: null,
  };

  const drawKey = () => `draw:${S.state.stock}`;
  const getDrawings = () => store.get(drawKey(), []);
  const setDrawings = (arr) => store.set(drawKey(), arr);

  function klineChart() {
    const k = S.state.kline;
    if (!k) return;
    const s = k.series;
    const series = [{
      name: k.period_label, type: "candlestick", data: s.ohlc, z: 3,
      itemStyle: { color: UP(), color0: DOWN(), borderColor: UP(), borderColor0: DOWN() },
    }];
    if (kl.overlays.ma) {
      series.push(line("MA5", s.ma5, "#7f8ff4"), line("MA10", s.ma10, "#46d39a"),
                  line("MA20", s.ma20, "#ff8f7a"), line("MA60", s.ma60, "#9aa2d0", 1, "dotted"));
    }
    if (kl.overlays.bb) {
      series.push(line("布林上", s.bb_up, "#e0b25c", 1, "dashed"),
                  line("布林中", s.bb_mid || s.ma20, "#e0b25c", 1, "dotted"),
                  line("布林下", s.bb_low, "#e0b25c", 1, "dashed"));
    }

    // 型態標記：K 線型態用散點、結構用頸線
    const markPoints = [];
    const markLines = [];
    if (kl.overlays.pattern) {
      const idx = (date) => s.dates.indexOf(date);
      (k.patterns || []).forEach((p) => {
        const i = idx(p.date);
        if (i < 0) return;
        markPoints.push({
          coord: [i, p.price], value: p.label,
          symbol: p.side === "bull" ? "triangle" : p.side === "bear" ? "triangle" : "diamond",
          symbolRotate: p.side === "bear" ? 180 : 0, symbolSize: 9,
          itemStyle: { color: p.side === "bull" ? UP() : p.side === "bear" ? DOWN() : "#ffc24b" },
          label: { show: false },
        });
      });
      (k.structures || []).forEach((st) => {
        markLines.push({
          yAxis: st.neckline,
          name: `${st.label}・${st.state}`,
          lineStyle: { color: st.side === "bull" ? UP() : DOWN(), type: "solid", width: 1.2 },
        });
      });
    }
    series[0].markPoint = { data: markPoints, silent: true };
    series[0].markLine = {
      symbol: "none", silent: true, data: markLines,
      label: { position: "insideEndTop", fontSize: 10, color: css("--txt"), formatter: (p) => p.name },
    };

    series.push({
      name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: s.volume,
      itemStyle: { color: (p) => ((s.ret[p.dataIndex] || 0) >= 0 ? UP() : DOWN()), opacity: .6 },
    });

    const c = setChart("c-kline", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: [{ left: 58, right: 62, top: 30, height: "58%" },
             { left: 58, right: 62, top: "74%", height: "14%" }],
      xAxis: [axisCat(s.dates, { axisLabel: { show: false } }), axisCat(s.dates, { gridIndex: 1 })],
      yAxis: [axisVal({ position: "right" }), axisVal({ gridIndex: 1, splitNumber: 2, axisLabel: { show: false } })],
      dataZoom: [sliderZoom([0, 1], 0)],
      series,
    }));

    renderDrawings();
    $("#kl-note").innerHTML =
      `${k.period_label} ${k.bars} 根（${k.range[0]} ～ ${k.range[1]}）｜` +
      `ATR(14) <b>${fmt(k.atr_latest)}</b>，佔股價 ${fmt(k.atr_pct_latest)}%（真實波動幅度，可作停損距離參考）`;

    const pats = (k.patterns || []).slice(0, 10).map((p) => {
      const cls = p.side === "bull" ? "pos" : p.side === "bear" ? "neg" : "";
      return `<span class="${cls}">${p.date.slice(5)} ${p.label}</span>`;
    }).join("　");
    const structs = (k.structures || []).map((st) =>
      `<span class="${st.side === "bull" ? "pos" : "neg"}">${st.label}・${st.state}（頸線 ${fmt(st.neckline)}）</span>`
    ).join("　");
    $("#kl-patterns").innerHTML =
      (structs ? `結構型態：${structs}<br>` : "") +
      (pats ? `近期K線型態：${pats}<br>` : "") +
      `型態為規則式辨識（紅＝偏多、綠＝偏空），僅供參考；畫線依股票代號存在本機瀏覽器。`;

    if (c) {
      c.off("click");
      c.getZr().off("click");
      c.getZr().on("click", (e) => onChartClick(c, e));
    }
    klineSub();
  }

  function klineSub() {
    const k = S.state.kline;
    if (!k) return;
    const s = k.series;
    const conf = {
      atr: { series: [line("ATR%", s.atr_pct, "#e0b25c", 1.4, "solid", { areaStyle: { opacity: .14 } })], y: axisVal() },
      obv: { series: [line("OBV", s.obv, "#46d39a", 1.4, "solid", { areaStyle: { opacity: .12 } })], y: axisVal() },
      dmi: { series: [line("+DI", k.dmi.plus_di, UP(), 1.3), line("-DI", k.dmi.minus_di, DOWN(), 1.3),
                      line("ADX", k.dmi.adx, "#ffc24b", 1.5)], y: axisVal() },
      bias: { series: [line("10日乖離", k.bias.bias10, "#7f8ff4", 1.2),
                       line("20日乖離", k.bias.bias20, "#ffc24b", 1.3),
                       line("60日乖離", k.bias.bias60, "#9aa2d0", 1, "dashed")], y: axisVal({ name: "%" }) },
      rsi: { series: [{ ...line("RSI14", s.rsi14, "#7f8ff4", 1.4),
              markLine: { silent: true, symbol: "none", label: { color: css("--muted"), fontSize: 10 },
                lineStyle: { color: css("--line"), type: "dashed" },
                data: [{ yAxis: 70, name: "70" }, { yAxis: 30, name: "30" }] } }], y: axisVal({ min: 0, max: 100 }) },
      macd: { series: [line("DIF", s.macd_dif, "#7f8ff4", 1.2), line("DEA", s.macd_dea, "#ffc24b", 1.2),
              { name: "MACD", type: "bar", data: s.macd_hist,
                itemStyle: { color: (p) => (p.data >= 0 ? UP() : DOWN()) } }], y: axisVal() },
      kd: { series: [line("K", s.kd_k, "#7f8ff4", 1.3), line("D", s.kd_d, "#ff8f7a", 1.3)],
            y: axisVal({ min: 0, max: 100 }) },
    }[kl.sub];

    setChart("c-klsub", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 58, right: 62, top: 26, bottom: 24 },
      xAxis: axisCat(s.dates), yAxis: conf.y, series: conf.series,
    }));
  }

  // ------------------------------------------------------------- 畫線工具
  function onChartClick(c, e) {
    if (!kl.drawMode) return;
    const pt = c.convertFromPixel({ gridIndex: 0 }, [e.offsetX, e.offsetY]);
    if (!pt) return;
    const [xi, y] = pt;
    const drawings = getDrawings();

    if (kl.drawMode === "erase") {
      if (!drawings.length) return;
      // 刪掉價格最接近點擊位置的那一條
      let best = 0, bestD = Infinity;
      drawings.forEach((dr, i) => {
        const ys = dr.type === "hline" ? [dr.y] : dr.type === "fib" ? [dr.y1, dr.y2] : [dr.y1, dr.y2];
        const dist = Math.min(...ys.map((v) => Math.abs(v - y)));
        if (dist < bestD) { bestD = dist; best = i; }
      });
      drawings.splice(best, 1);
      setDrawings(drawings);
      renderDrawings();
      toast("已刪除一條線");
      return;
    }

    if (kl.drawMode === "hline") {
      drawings.push({ type: "hline", y });
      setDrawings(drawings);
      renderDrawings();
      return;
    }

    if (!kl.pending) {
      kl.pending = { x1: xi, y1: y };
      toast("已標記起點，再點一次設定終點");
      return;
    }
    drawings.push({ type: kl.drawMode, x1: kl.pending.x1, y1: kl.pending.y1, x2: xi, y2: y });
    kl.pending = null;
    setDrawings(drawings);
    renderDrawings();
  }

  const FIB = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];

  function renderDrawings() {
    const c = chart("c-kline");
    if (!c) return;
    const drawings = getDrawings();
    const marks = [];
    const lines = [];

    drawings.forEach((dr) => {
      if (dr.type === "hline") {
        lines.push({ yAxis: dr.y, name: fmt(dr.y), lineStyle: { color: "#6fd3e8", width: 1.1, type: "solid" } });
      } else if (dr.type === "trend") {
        marks.push([{ coord: [dr.x1, dr.y1] }, { coord: [dr.x2, dr.y2] }]);
      } else if (dr.type === "fib") {
        const lo = Math.min(dr.y1, dr.y2), hi = Math.max(dr.y1, dr.y2);
        FIB.forEach((f) => {
          lines.push({ yAxis: hi - (hi - lo) * f, name: (f * 100).toFixed(1) + "%",
            lineStyle: { color: "#c79bf0", width: 1, type: "dashed" } });
        });
      }
    });

    c.setOption({
      series: [{
        name: S.state.kline ? S.state.kline.period_label : "日K",
        markLine: {
          symbol: "none", silent: true,
          label: { position: "insideEndTop", fontSize: 10, color: css("--txt"), formatter: (p) => p.name },
          data: [...(c.getOption().series[0].markLine?.data || []).filter((x) => !x.__draw), ...lines.map((l) => ({ ...l, __draw: true }))],
        },
        markArea: undefined,
      }],
    });

    // 趨勢線用 graphic 畫（markLine 無法處理任意兩點斜線的像素定位）
    const gfx = marks.map((pair, i) => {
      const p1 = c.convertToPixel({ gridIndex: 0 }, [pair[0].coord[0], pair[0].coord[1]]);
      const p2 = c.convertToPixel({ gridIndex: 0 }, [pair[1].coord[0], pair[1].coord[1]]);
      if (!p1 || !p2) return null;
      return { type: "line", id: "trend" + i, silent: true,
        shape: { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1] },
        style: { stroke: "#6fd3e8", lineWidth: 1.4 } };
    }).filter(Boolean);
    c.setOption({ graphic: gfx });
  }

  async function loadKline() {
    const k = await api(`/api/kline/${S.state.stock}?period=${kl.period}&bars=${kl.bars}`);
    S.state.kline = k;
    klineChart();
  }

  // ======================================================= 產業星鏈
  function chainChart(ind) {
    if (!ind.available) {
      clearChart("c-chain");
      $("#chain-note").textContent = ind.error || "未取得產業資料。";
      $("#chain-stats").innerHTML = "";
      return;
    }
    const self = ind.self;
    const maxVol = Math.max(...ind.nodes.map((n) => n.avg_volume20 || 1));
    const small = window.innerWidth < 900;

    // 相關性高的排在一起，整圈才有梯度，不會像亂插的輻條
    const peers = ind.nodes.filter((n) => !n.is_self)
      .sort((a, b) => (b.corr ?? -1) - (a.corr ?? -1));

    // 半徑必須跟著容器算，ECharts 的 graph(layout:none) 直接把座標當像素用，
    // 寫死常數在小容器裡會把節點與標籤推到畫布外面被裁掉。
    const box = document.getElementById("c-chain");
    // 分頁隱藏時容器寬高是 0，照這個算會把所有節點疊在圓心。
    // 這時不畫，標記成待重畫，等分頁顯示時再由 loadIndustry 補畫。
    if (!box || box.clientWidth < 80 || box.clientHeight < 80) {
      S.state.chainStale = true;
      return;
    }
    S.state.chainStale = false;
    const side = Math.min(box.clientWidth, box.clientHeight);
    const RING = side * 0.22;         // 最同步的半徑
    const SPAN = side * 0.14;         // 最不同步往外再推多遠
    const LABEL_ROOM = small ? 34 : 46;

    const nodes = [];
    const links = [];

    // --- 背景星點：讓中央區域看起來像星圖，不是空白
    const stars = [];
    for (let i = 0; i < 90; i++) {
      const a = Math.random() * Math.PI * 2;
      const r = RING * 0.3 + Math.random() * (RING + SPAN + LABEL_ROOM);
      stars.push({
        name: "star" + i, x: Math.cos(a) * r, y: Math.sin(a) * r,
        symbolSize: Math.random() * 2.4 + 0.6, silent: true,
        itemStyle: { color: "#aab3e8", opacity: 0.1 + Math.random() * 0.3 },
        label: { show: false },
      });
    }

    // --- 中心光暈（放在節點之前，才會被主節點蓋在上面）
    nodes.push({
      name: "__halo", x: 0, y: 0, symbolSize: small ? 64 : 78, silent: true,
      itemStyle: { color: "#e0b25c", opacity: 0.14,
        shadowBlur: 46, shadowColor: "rgba(224,178,92,.75)" },
      label: { show: false },
    });

    const centerIdx = nodes.length;
    nodes.push({
      name: `${self.stock_id} ${self.name}`,
      x: 0, y: 0, symbolSize: small ? 34 : 42,
      itemStyle: {
        color: { type: "radial", x: 0.4, y: 0.35, r: 0.75,
          colorStops: [{ offset: 0, color: "#ffe6ad" }, { offset: 1, color: "#d59c3e" }] },
        borderColor: "rgba(255,243,207,.9)", borderWidth: 2,
        shadowBlur: 24, shadowColor: "rgba(224,178,92,.8)",
      },
      label: {
        show: true, position: "bottom", distance: 12,
        color: "#ffe6ad", fontSize: small ? 11 : 13, fontWeight: 700,
        backgroundColor: "rgba(14,16,36,.82)", borderRadius: 7, padding: [4, 9],
        formatter: `${self.stock_id} ${self.name}\n${signed(self.d20)}%`,
        lineHeight: 16, align: "center",
      },
      z: 10,
    });

    peers.forEach((p, i) => {
      // 從正上方順時針排，避開正右方給中心標籤留白
      const angle = (i / peers.length) * Math.PI * 2 - Math.PI / 2;
      const corr = isNum(p.corr) ? p.corr : 0;
      const radius = RING + (1 - Math.min(Math.abs(corr), 1)) * SPAN;
      const dx = Math.cos(angle), dy = Math.sin(angle);
      const size = (small ? 9 : 12) + Math.sqrt((p.avg_volume20 || 1) / maxVol) * (small ? 16 : 24);
      const up = (p.d20 || 0) >= 0;
      const base = up ? UP() : DOWN();

      // 標籤往外放，避免壓到連線與鄰居
      const pos = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left")
                                              : (dy > 0 ? "bottom" : "top");

      nodes.push({
        name: `${p.stock_id} ${p.name}`,
        x: dx * radius, y: dy * radius,
        symbolSize: size,
        itemStyle: {
          color: { type: "radial", x: 0.38, y: 0.33, r: 0.78,
            colorStops: [{ offset: 0, color: up ? "#ff9aa6" : "#8ae9c4" },
                         { offset: 1, color: base }] },
          borderColor: "rgba(255,255,255,.22)", borderWidth: 1,
          shadowBlur: 14, shadowColor: up ? "rgba(255,107,122,.5)" : "rgba(70,211,154,.5)",
        },
        label: {
          show: true, position: pos, distance: 7,
          color: css("--txt"), fontSize: small ? 9 : 11, lineHeight: 14, align: "center",
          formatter: `${p.name}\n{v|${signed(p.d20)}%}`,
          rich: { v: { fontSize: small ? 9 : 10.5, color: up ? UP() : DOWN(), fontWeight: 700 } },
        },
        z: 6,
      });

      links.push({
        source: centerIdx, target: nodes.length - 1,
        lineStyle: {
          color: corr >= 0.75 ? "#c79bf0" : corr >= 0.5 ? "#8b8cf0"
               : corr >= 0 ? "#5f6bb0" : "#ff8f7a",
          width: 0.5 + Math.abs(corr) * 2.4,
          type: corr < 0 ? "dashed" : "solid",
          opacity: 0.22 + Math.abs(corr) * 0.45,
          curveness: 0.12,
        },
      });
    });

    setChart("c-chain", baseOpt({
      tooltip: {
        trigger: "item", confine: true,
        backgroundColor: css("--panel-2"), borderColor: css("--line"),
        textStyle: { color: css("--txt"), fontSize: 11 },
        formatter: (p) => {
          if (p.dataType === "edge" || !p.name || p.name.startsWith("__") || p.name.startsWith("star")) return "";
          const n = ind.nodes.find((x) => `${x.stock_id} ${x.name}` === p.name);
          if (!n) return p.name;
          const row = (k, v) => `<div style="display:flex;gap:14px;justify-content:space-between"><span style="opacity:.7">${k}</span><b>${v}</b></div>`;
          return `<b style="font-size:12px">${n.stock_id} ${n.name}</b><div style="margin-top:5px">` +
            row("今日", signed(n.d1) + "%") + row("20 日", signed(n.d20) + "%") +
            row("60 日", signed(n.d60) + "%") +
            row("相關係數", isNum(n.corr) ? fmt(n.corr) : "--") +
            row("20 日均量", int(n.avg_volume20) + " 張") + "</div>";
        },
      },
      series: [
        { type: "graph", layout: "none", data: stars, silent: true, z: 1,
          center: [0, 0], zoom: 1 },
        { type: "graph", layout: "none", data: nodes, links, roam: true,
          center: [0, 0], zoom: 1, z: 5, edgeSymbol: ["none", "none"],
          emphasis: { focus: "adjacency", scale: 1.08,
            lineStyle: { opacity: .9, width: 2.4 },
            label: { fontSize: small ? 10 : 12 } },
          blur: { itemStyle: { opacity: .25 }, label: { opacity: .25 }, lineStyle: { opacity: .05 } },
        },
      ],
    }));

    const chip = (color, text, dashed) =>
      `<span class="legend-chip"><i style="background:${color};${dashed ? "height:0;border-top:2px dashed " + color : ""}"></i>${text}</span>`;
    $("#chain-note").innerHTML =
      `<div class="legend">
         ${chip("#e0b25c", "本檔")}${chip(UP(), "20 日上漲")}${chip(DOWN(), "20 日下跌")}
         ${chip("#c79bf0", "相關 ≥0.75")}${chip("#8b8cf0", "正相關")}${chip("#ff8f7a", "負相關", true)}
       </div>
       <b>${ind.industry}</b>｜同業共 ${ind.total_peers} 檔，依成交值取 ${ind.picked} 檔。
       點大小＝近 20 日均成交量；離中心越近＝與本檔日報酬越同步；線越粗越亮＝相關性越強。
       可拖曳與滾輪縮放。${ind.note}` +
      (ind.warnings && ind.warnings.length ? `<br><span class="warn-text">${ind.warnings.join("；")}</span>` : "");

    $("#chain-stats").innerHTML =
      kv("產業別", ind.industry) +
      kv("20 日漲跌", signed(self.d20) + "%" + (ind.rank ? `（排名 ${ind.rank}/${ind.rank_of}）` : ""), dirCls(self.d20)) +
      kv("產業中位數", signed(ind.median20) + "%", dirCls(ind.median20)) +
      kv("相對強弱", `<span class="tagline">${ind.relative_label}</span> ${signed(ind.relative)} 個百分點`, dirCls(ind.relative)) +
      kv("與同業平均相關", `${fmt(ind.avg_corr)}（${ind.corr_label || "--"}）`) +
      kv("最同步個股", (ind.most_synced || []).map((m) => `${m.name}(${fmt(m.corr)})`).join("、") || "--");

    table($("#t-chain"),
      [{ key: "name", label: "個股" }, { key: "d1", label: "今日" },
       { key: "d20", label: "20日" }, { key: "d60", label: "60日" }, { key: "corr", label: "相關" }],
      ind.nodes,
      (r, c) => {
        if (c.key === "name") return `<td${r.is_self ? ' class="self"' : ""}>${r.stock_id} ${r.name}</td>`;
        const v = r[c.key];
        if (c.key === "corr") return `<td>${isNum(v) ? fmt(v) : "--"}</td>`;
        return `<td class="${v > 0 ? "pos" : v < 0 ? "neg" : ""}">${isNum(v) ? signed(v, 1) + "%" : "--"}</td>`;
      });
  }

  function compareCharts(ind) {
    if (!ind.available) { clearChart("c-cmp"); clearChart("c-corr"); return; }
    const nodes = [...ind.nodes].sort((a, b) => (b.d20 || -999) - (a.d20 || -999));
    const names = nodes.map((n) => `${n.stock_id} ${n.name}`);

    setChart("c-cmp", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 110, right: 30, top: 30, bottom: 26 },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" },
        backgroundColor: css("--panel-2"), borderColor: css("--line"),
        textStyle: { color: css("--txt"), fontSize: 11 } },
      xAxis: axisVal({ name: "%" }),
      yAxis: { type: "category", data: names, inverse: true,
        axisLine: { lineStyle: { color: css("--line") } },
        axisLabel: { color: (v) => v, fontSize: 10,
          formatter: (v) => v, rich: {} }, splitLine: { show: false } },
      series: [
        { name: "今日", type: "bar", data: nodes.map((n) => n.d1), itemStyle: { color: "#7f8ff4" } },
        { name: "20日", type: "bar", data: nodes.map((n) => n.d20), itemStyle: { color: "#ffc24b" } },
        { name: "60日", type: "bar", data: nodes.map((n) => n.d60), itemStyle: { color: "#46d39a" } },
      ],
    }));

    const pts = ind.nodes.filter((n) => isNum(n.corr) && isNum(n.d20));
    setChart("c-corr", baseOpt({
      grid: { left: 58, right: 30, top: 30, bottom: 44 },
      tooltip: {
        trigger: "item", backgroundColor: css("--panel-2"), borderColor: css("--line"),
        textStyle: { color: css("--txt"), fontSize: 11 },
        formatter: (p) => `${p.data[2]}<br>相關 ${fmt(p.data[0])}｜20日 ${signed(p.data[1])}%`,
      },
      xAxis: axisVal({ name: "日報酬相關係數" }),
      yAxis: axisVal({ name: "20 日漲跌 %" }),
      series: [{
        type: "scatter",
        symbolSize: (d) => 10 + Math.sqrt(d[3] || 1) / 12,
        data: pts.map((n) => [n.corr, n.d20, `${n.stock_id} ${n.name}`, n.avg_volume20 || 1, n.is_self]),
        itemStyle: { color: (p) => (p.data[4] ? "#e0b25c" : p.data[1] >= 0 ? UP() : DOWN()), opacity: .85 },
        label: { show: true, position: "top", fontSize: 9, color: css("--muted"),
          formatter: (p) => p.data[2].split(" ")[1] },
      }],
    }));
    $("#cmp-note").textContent =
      "右上＝與本檔高度同步且同期走強；左側＝走勢獨立。金色為本檔，點大小代表成交量。";
  }

  async function loadIndustry() {
    if (S.state.industry && S.state.industryFor === S.state.stock) {
      // 資料有快取也要重畫：上次畫的時候這一頁可能是隱藏的，或視窗大小已經變了
      chainChart(S.state.industry);
      compareCharts(S.state.industry);
      return;
    }
    $("#chain-note").textContent = "產業資料載入中（需逐檔抓取同業歷史，約需數秒）…";
    const ind = await api(`/api/industry/${S.state.stock}`);
    S.state.industry = ind;
    S.state.industryFor = S.state.stock;
    chainChart(ind);
    compareCharts(ind);
  }

  // ======================================================= 財報估值
  function financeCharts(f) {
    const fs = f.financials;
    if (!fs || !fs.available) {
      clearChart("c-is"); clearChart("c-margin");
      $("#t-fin").innerHTML = "<tbody><tr><td>未取得財報資料（ETF 無此資料）</td></tr></tbody>";
      return;
    }
    const names = Object.keys(fs.items);
    const pal = PALETTE();
    setChart("c-is", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 64, right: 24, top: 30, bottom: 40 },
      xAxis: axisCat(fs.labels, { axisLabel: { color: css("--muted"), rotate: 35, fontSize: 10 } }),
      yAxis: axisVal({ name: "億元" }),
      series: names.map((n, i) => ({
        name: n, type: n === "營業收入" ? "bar" : "line",
        data: fs.items[n], symbol: "none",
        itemStyle: { color: pal[i % pal.length], opacity: .85 },
        lineStyle: { color: pal[i % pal.length], width: 1.5 },
      })),
    }));

    const mn = Object.keys(fs.margins);
    setChart("c-margin", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 54, right: 54, top: 30, bottom: 40 },
      xAxis: axisCat(fs.labels, { axisLabel: { color: css("--muted"), rotate: 35, fontSize: 10 } }),
      yAxis: [axisVal({ name: "%" }), axisVal({ name: "EPS 元", position: "right" })],
      series: [
        ...mn.map((n, i) => line(n, fs.margins[n], pal[i % pal.length], 1.6, "solid",
          { symbol: "circle", symbolSize: 3 })),
        { name: "EPS", type: "bar", yAxisIndex: 1, data: fs.eps,
          itemStyle: { color: css("--accent"), opacity: .35 } },
      ],
    }));

    const cols = [{ key: "label", label: "季別" },
      ...names.map((n) => ({ key: n, label: n })), { key: "EPS", label: "EPS" }];
    const rows = fs.labels.map((lb, i) => {
      const r = { label: lb, EPS: fs.eps[i] };
      names.forEach((n) => { r[n] = fs.items[n][i]; });
      return r;
    }).reverse();
    table($("#t-fin"), cols, rows, (r, c) =>
      c.key === "label" ? `<td>${r[c.key]}</td>` : `<td>${fmt(r[c.key])}</td>`);
  }

  function fairValue(d) {
    const fv = d.panels.fair_value;
    if (!fv || !fv.available) { $("#fairvalue").innerHTML = "<p class='note'>未取得評價資料。</p>"; return; }
    const close = d.quote.close;
    const gap = (close / fv.fair - 1) * 100;
    $("#fairvalue").innerHTML =
      kv("目前股價", fmt(close)) +
      kv("合理價推估", fmt(fv.fair)) +
      kv("偏離合理價", signed(gap) + "%", gap > 0 ? "bear" : "bull") +
      kv("推估每股盈餘", fmt(fv.eps_ttm)) +
      kv("目前本益比", fmt(fv.per_now) + " 倍") +
      kv("近 5 年本益比中位數", fmt(fv.per_median) + " 倍") +
      `<p class="note">${fv.note}　偏離為正代表目前價格高於中位本益比推估的參考價位。
        此法只適用於獲利穩定的公司，虧損或獲利劇烈波動者不適用。</p>`;
  }

  async function loadFundamentals() {
    if (S.state.fundamentals && S.state.fundamentalsFor === S.state.stock) return;
    const f = await api(`/api/fundamentals/${S.state.stock}`);
    S.state.fundamentals = f;
    S.state.fundamentalsFor = S.state.stock;
    window.PANELS.dividends(S.state.data, f);
    financeCharts(f);
  }

  // ======================================================= 策略回測
  async function loadStrategies() {
    const sel = $("#bt-strategy");
    if (sel.options.length) return;
    const r = await api("/api/strategies");
    sel.innerHTML = r.strategies.map((s) => `<option value="${s.id}">${s.label}</option>`).join("");
  }

  async function runBacktest() {
    const strat = $("#bt-strategy").value || "ma_cross";
    const days = $("#bt-days").value || 1200;
    $("#bt-note").textContent = "回測執行中…";
    const b = await api(`/api/backtest/${S.state.stock}?strategy=${strat}&days=${days}`);
    S.state.backtest = b;
    if (!b.available) { $("#bt-note").textContent = b.error || "資料不足"; return; }

    const st = b.stats;
    const cells = [
      ["總報酬率", signed(st.總報酬率) + "%", st.總報酬率 > 0 ? "up" : "down"],
      ["買進持有", signed(st.買進持有) + "%", st.買進持有 > 0 ? "up" : "down"],
      ["年化報酬", signed(st.年化報酬) + "%", st.年化報酬 > 0 ? "up" : "down"],
      ["最大回檔", fmt(st.最大回檔) + "%", "down"],
      ["年化波動", fmt(st.年化波動) + "%", ""],
      ["夏普值", fmt(st.夏普值), ""],
      ["勝率", st.勝率 === null ? "--" : fmt(st.勝率) + "%", ""],
      ["交易次數", int(st.交易次數), ""],
      ["持倉占比", fmt(st.持倉時間占比) + "%", ""],
    ];
    $("#bt-stats").innerHTML = cells
      .map(([k, v, c]) => `<div class="stat"><span>${k}</span><b class="${c} sm">${v}</b></div>`).join("");

    setChart("c-bt", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: { left: 62, right: 24, top: 30, bottom: 40 },
      xAxis: axisCat(b.dates), yAxis: axisVal({ name: "淨值 (起始=100)" }),
      dataZoom: [sliderZoom(0, 0)],
      series: [
        line("策略淨值", b.equity, css("--accent"), 1.8, "solid", { areaStyle: { opacity: .12 } }),
        line("買進持有", b.benchmark, "#9aa2d0", 1.2, "dashed"),
      ],
    }));
    setChart("c-btdd", baseOpt({
      grid: { left: 62, right: 24, top: 16, bottom: 24 },
      xAxis: axisCat(b.dates, { axisLabel: { show: false } }),
      yAxis: axisVal({ name: "回檔 %" }),
      series: [line("回檔", b.drawdown, DOWN(), 1, "solid", { areaStyle: { opacity: .2 } })],
    }));

    table($("#t-bt"),
      [{ key: "entry", label: "進場" }, { key: "exit", label: "出場" },
       { key: "entry_price", label: "進場價" }, { key: "exit_price", label: "出場價" },
       { key: "days", label: "持有日" }, { key: "pnl_pct", label: "報酬%" }],
      b.trades,
      (r, c) => {
        if (c.key === "pnl_pct") return `<td class="${r[c.key] > 0 ? "pos" : "neg"}">${signed(r[c.key])}</td>`;
        if (c.key.includes("price")) return `<td>${fmt(r[c.key])}</td>`;
        return `<td>${r[c.key]}</td>`;
      });
    $("#bt-note").textContent = b.note;
    $("#bt-label").textContent = b.strategy_label;
  }

  // ======================================================= 持倉警示
  const POS_KEY = "positions";
  const getPositions = () => store.get(POS_KEY, []);

  async function renderPositions() {
    const pos = getPositions();
    const el = $("#t-pos");
    if (!pos.length) { el.innerHTML = "<tbody><tr><td>尚無持倉，請由左側加入</td></tr></tbody>"; return; }

    const rows = [];
    for (const p of pos) {
      let close = null, name = p.stock_id;
      try {
        const d = await api(`/api/stock/${p.stock_id}?days=120&bars=60`);
        close = d.quote.close; name = d.meta.stock_name;
      } catch (_) { /* 個別標的失敗不影響其他列 */ }
      const pnl = close ? (close / p.cost - 1) * 100 : null;
      const value = close ? close * p.lots * 1000 : null;
      let alert = "—";
      if (close && p.stop && close <= p.stop) alert = "⚠ 已觸及停損";
      else if (close && p.take && close >= p.take) alert = "✔ 已觸及停利";
      else if (close && p.stop) {
        const room = (close / p.stop - 1) * 100;
        if (room < 3) alert = `接近停損（還有 ${fmt(room, 1)}%）`;
      }
      rows.push({ ...p, name, close, pnl, value, alert });
    }

    table(el,
      [{ key: "name", label: "個股" }, { key: "cost", label: "成本" }, { key: "close", label: "現價" },
       { key: "lots", label: "張數" }, { key: "pnl", label: "報酬%" }, { key: "value", label: "市值" },
       { key: "alert", label: "警示" }, { key: "del", label: "" }],
      rows,
      (r, c) => {
        if (c.key === "name") return `<td>${r.stock_id} ${r.name}</td>`;
        if (c.key === "pnl") return `<td class="${r.pnl > 0 ? "pos" : r.pnl < 0 ? "neg" : ""}">${r.pnl === null ? "--" : signed(r.pnl)}</td>`;
        if (c.key === "value") return `<td>${r.value === null ? "--" : int(r.value)}</td>`;
        if (c.key === "alert") return `<td class="${r.alert.includes("停損") ? "neg" : r.alert.includes("停利") ? "pos" : ""}">${r.alert}</td>`;
        if (c.key === "del") return `<td><button class="linkbtn" data-del="${r.id}">刪除</button></td>`;
        return `<td>${fmt(r[c.key])}</td>`;
      });

    el.querySelectorAll("[data-del]").forEach((b) =>
      b.addEventListener("click", () => {
        store.set(POS_KEY, getPositions().filter((x) => x.id !== b.dataset.del));
        renderPositions();
      }));
  }

  function bindPositionForm() {
    $("#pos-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const rec = {
        id: String(Date.now()),
        stock_id: String(fd.get("stock_id")).trim(),
        cost: Number(fd.get("cost")),
        lots: Number(fd.get("lots")),
        stop: fd.get("stop") ? Number(fd.get("stop")) : null,
        take: fd.get("take") ? Number(fd.get("take")) : null,
      };
      if (!rec.stock_id || !rec.cost || !rec.lots) return;
      store.set(POS_KEY, [...getPositions(), rec]);
      e.target.reset();
      toast("已加入持倉");
      renderPositions();
    });
  }

  // ======================================================= AI 研判 / 報告
  function aiVerdict(d) {
    const dec = d.decision, p = d.panels, f = p.forecast;
    const paras = [
      `<b>${d.meta.stock_name}（${d.meta.stock_id}）</b>最新收盤 ${fmt(d.quote.close)}，
       ${signed(d.quote.change)}（${signed(d.quote.change_pct)}%），成交量 ${int(d.quote.volume)} 張。
       綜合評分 <b>${dec.overall} / 100</b>，等級 <b>${dec.grade}</b>。`,
      `趨勢面：${dec.trend_label}，短線處於${dec.short_term_state}。
       技術結構度 ${dec.tech_structure} 分，壓力區在 ${fmt(d.zones.resistance)}、
       支撐區在 ${fmt(d.zones.support)}，20 日成交均價 ${fmt(d.zones.vwap20)}。`,
      `籌碼面：${dec.chip_label}（${dec.chip_health} 分）。${dec.dealer.note}
       ${d.shareholding && d.shareholding.available
         ? `外資持股 ${fmt(d.shareholding.latest)}%，近一年 ${signed(d.shareholding.chg1y)} 個百分點。` : ""}`,
      `情緒面：法人 ${p.sentiment.法人情緒}%、主力 ${p.sentiment.主力情緒}%、散戶 ${p.sentiment.散戶情緒}%
       （皆為個股自身歷史分位）。多空能量 ${p.energy.bull}% / ${p.energy.bear}%，多空比 ${p.energy.label}。`,
      `風險面：短線風險指數 ${d.risk.index}%（${d.risk.level}），主力風險指數 ${p.risk_radar.index}%（${p.risk_radar.level}），
       隔日沖風險 ${dec.overnight_risk}%。`,
      f.available
        ? `情境模擬：以近 120 日報酬的常態假設，10 日後上漲機率 ${f.prob_up}%、震盪 ${f.prob_flat}%、
           下跌 ${f.prob_down}%，方向估計偏${f.direction}（${f.direction_pct}%），年化漂移 ${signed(f.annual_drift, 1)}%。
           這是模型情境而非預測。` : "",
      `<span class="warn-text">以上皆由規則式指標組合而成，不是獲利機率、不是預測，也不構成投資建議。
       本系統無分點進出資料，無法辨認實際主力。</span>`,
    ].filter(Boolean);
    $("#ai-verdict").innerHTML = paras.map((t) => `<p>${t}</p>`).join("");

    const sigs = [];
    const add = (name, state, tone) => sigs.push({ name, state, tone });
    const s = d.series, n = s.close ? s.close.length - 1 : s.ma20.length - 1;
    add("均線排列", s.ma5[n] > s.ma20[n] ? "MA5 在 MA20 之上" : "MA5 在 MA20 之下", s.ma5[n] > s.ma20[n] ? "bull" : "bear");
    add("RSI(14)", fmt(s.rsi14[n], 1), s.rsi14[n] > 70 ? "bear" : s.rsi14[n] < 30 ? "bull" : "");
    add("MACD 柱", signed(s.macd_hist[n], 2), s.macd_hist[n] >= 0 ? "bull" : "bear");
    add("20 日乖離", signed(s.bias20[n], 2) + "%", Math.abs(s.bias20[n]) > 8 ? "bear" : "");
    add("ATR 佔股價", fmt(s.atr_pct[n], 2) + "%", s.atr_pct[n] > 4 ? "bear" : "");
    add("法人 5 日", int(d.institutional.net5) + " 張", d.institutional.net5 >= 0 ? "bull" : "bear");
    add("法人 20 日", int(d.institutional.net20) + " 張", d.institutional.net20 >= 0 ? "bull" : "bear");
    (p.structures || []).forEach((st) => add("結構型態", `${st.label}・${st.state}`, st.side));
    p.lights.forEach((l) => add(l.name + "燈號", l.label, l.color === "green" ? "bull" : l.color === "red" ? "bear" : ""));

    table($("#t-signals"), [{ key: "name", label: "項目" }, { key: "state", label: "目前狀態" }],
      sigs, (r, c) => c.key === "name" ? `<td>${r.name}</td>`
        : `<td class="${r.tone === "bull" ? "pos" : r.tone === "bear" ? "neg" : ""}">${r.state}</td>`);
  }

  function report(d) {
    const p = d.panels;
    const sec = (title, body) => `<h4>${title}</h4>${body}`;
    const list = (items) => `<ul>${items.filter(Boolean).map((i) => `<li>${i}</li>`).join("")}</ul>`;
    $("#report").innerHTML =
      `<h3>${d.meta.stock_name}（${d.meta.stock_id}）分析報告</h3>` +
      `<p class="note">產出時間 ${d.meta.generated_at.replace("T", " ")}｜資料區間 ${d.quote.first_date} ～ ${d.quote.last_date}｜${d.meta.source}</p>` +
      sec("行情摘要", list([
        `收盤 ${fmt(d.quote.close)}，${signed(d.quote.change)}（${signed(d.quote.change_pct)}%）`,
        `開 ${fmt(d.quote.open)}／高 ${fmt(d.quote.high)}／低 ${fmt(d.quote.low)}`,
        `成交量 ${int(d.quote.volume)} 張，成交筆數 ${int(d.quote.deal_count)}`,
      ])) +
      sec("綜合判讀", list([
        `綜合評分 ${d.decision.overall}／100，等級 ${d.decision.grade}`,
        `趨勢 ${d.decision.trend_label}，短線 ${d.decision.short_term_state}`,
        `主力語意 ${d.decision.dealer.label}`,
        `籌碼結構 ${d.decision.chip_label}（${d.decision.chip_health} 分）`,
        `技術結構度 ${d.decision.tech_structure} 分`,
      ])) +
      sec("六維評分", list(d.radar.map((r) => `${r.name}：${r.value}`))) +
      sec("關鍵價位", list([
        `壓力區 ${fmt(d.zones.resistance)}`,
        `支撐區 ${fmt(d.zones.support)}`,
        `20 日成交均價 ${fmt(d.zones.vwap20)}`,
        p.fair_value.available ? `合理價參考 ${fmt(p.fair_value.fair)}（本益比中位數法）` : null,
      ])) +
      sec("籌碼", list([
        `法人近 5 日 ${int(d.institutional.net5)} 張、近 20 日 ${int(d.institutional.net20)} 張`,
        d.margin.available ? `融資餘額 ${int(d.margin.margin_latest)} 張、融券 ${int(d.margin.short_latest)} 張` : null,
        d.shareholding.available ? `外資持股 ${fmt(d.shareholding.latest)}%，近一年 ${signed(d.shareholding.chg1y)} 個百分點` : null,
        `多空能量 ${p.energy.bull}%／${p.energy.bear}%（${p.energy.label}）`,
      ])) +
      sec("風險", list([
        `短線風險指數 ${d.risk.index}%（${d.risk.level}）`,
        `主力風險指數 ${p.risk_radar.index}%（${p.risk_radar.level}）`,
        `隔日沖風險 ${d.decision.overnight_risk}%`,
        ...d.risk.items.map((i) => `${i.name}：${i.value === null ? "--" : i.value + "%"}`),
      ])) +
      (p.forecast.available ? sec("情境模擬（非預測）", list([
        `10 日：上漲 ${p.forecast.prob_up}%、震盪 ${p.forecast.prob_flat}%、下跌 ${p.forecast.prob_down}%`,
        `方向估計 ${p.forecast.direction} ${p.forecast.direction_pct}%`,
        `年化漂移 ${signed(p.forecast.annual_drift, 1)}%，年化波動 ${fmt(p.forecast.annual_vol, 1)}%`,
      ])) : "") +
      (d.meta.warnings.length ? sec("資料缺漏", list(d.meta.warnings)) : "") +
      `<p class="warn-text">${d.meta.disclaimer}</p>`;
  }

  function settings(d, health) {
    $("#settings").innerHTML =
      kv("後端狀態", health.status === "ok" ? "正常" : health.status, health.status === "ok" ? "bull" : "bear") +
      kv("FinMind Token", health.finmind_token ? "已設定" : "未設定（匿名，流量受限）",
         health.finmind_token ? "bull" : "bear") +
      kv("後端快取秒數", int(health.cache_ttl) + " 秒") +
      kv("伺服器時間", health.time.replace("T", " ")) +
      kv("目前標的", `${d.meta.stock_id} ${d.meta.stock_name}`) +
      kv("資料來源", d.meta.source);

    const rows = [
      { name: "日K（TaiwanStockPrice）", ok: true },
      { name: "三大法人買賣超", ok: d.institutional.available },
      { name: "融資融券", ok: d.margin.available },
      { name: "外資持股比率", ok: d.shareholding.available },
      { name: "月營收", ok: !!(d.fundamentals || {}).revenue },
      { name: "本益比／淨值比", ok: !!(d.fundamentals || {}).valuation },
    ];
    table($("#t-datasets"), [{ key: "name", label: "資料集" }, { key: "ok", label: "狀態" }],
      rows, (r, c) => c.key === "name" ? `<td>${r.name}</td>`
        : `<td class="${r.ok ? "pos" : "neg"}">${r.ok ? "已取得" : "未取得"}</td>`);
  }

  function news() {
    $("#news").innerHTML = `
      <h4>尚未設定新聞來源</h4>
      <p>這個面板需要一個台股新聞 API 才能運作。FinMind 不提供新聞與輿情資料，
         公開且穩定的免費中文財經新聞 API 也不存在，所以我沒有在這裡放假資料。</p>
      <p>要啟用的話，有幾個方向：</p>
      <ul>
        <li>付費新聞 API（如 NewsAPI、財經媒體授權 API）</li>
        <li>自建 RSS 收集器，抓取公開新聞標題後做中文情緒分類</li>
        <li>公開資訊觀測站重大訊息（有官方來源，但只有公告不是新聞）</li>
      </ul>
      <p class="note">後端已預留位置：在 <code>backend/app/</code> 新增一個 news adapter，
         回傳標題與情緒分數，再掛一條 <code>/api/news/{stock_id}</code> 路由即可接上本頁。</p>`;
  }

  return {
    kl, loadKline, klineChart, klineSub, renderDrawings, getDrawings, setDrawings,
    loadIndustry, chainChart, compareCharts,
    loadFundamentals, financeCharts, fairValue,
    loadStrategies, runBacktest,
    renderPositions, bindPositionForm,
    aiVerdict, report, settings, news,
  };
})();
