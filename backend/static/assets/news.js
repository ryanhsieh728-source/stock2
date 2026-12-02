/* 新聞情緒分頁：關鍵字情緒、情緒對股價、事後驗證、事件分類、新聞列表。
   新聞標題是外部內容，一律跳脫後才放進頁面。 */
window.NEWS = (() => {
  "use strict";
  const S = window.SR;
  const { $, css, UP, DOWN, fmt, int, signed, kv, table, baseOpt, axisCat, axisVal,
          line, setChart, clearChart, api, isNum } = S;

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "");
  const tone = (label) => (label === "偏多" ? "bull" : label === "偏空" ? "bear" : "neutral");
  let filter = "全部";

  function summary(n) {
    const t = n.today, c = n.coverage;
    $("#news-summary").innerHTML = `
      <div class="chu-hero ${tone(t.label)}">
        <span class="chu-trend">${t.score > 0 ? "+" : ""}${t.score}</span>
        <div><b>${t.date} 新聞情緒：${t.label}</b>
          <em>當日 ${t.count} 則（事件類 ${t.events} 則）　偏多 ${t.pos}・中性 ${t.neu}・偏空 ${t.neg}</em></div>
      </div>
      ${kv("近 5 個交易日事件情緒平均", isNum(t.avg5) ? signed(t.avg5, 0) : "--",
           t.avg5 >= 15 ? "bull" : t.avg5 <= -15 ? "bear" : "")}
      ${kv("統計期間", `${c.from} ～ ${c.to}（${c.trading_days} 個交易日）`)}
      ${kv("新聞則數", `${int(c.unique)} 則（去重前 ${int(c.raw)} 則）`)}
      ${kv("資料來源", esc(n.source))}
      ${(n.warnings || []).map((w) => `<p class="warn-text chu-caution">⚠ ${esc(w)}</p>`).join("")}
      <p class="note">${esc(n.method)}</p>`;
  }

  function chart(n) {
    const d = n.daily;
    setChart("c-news", baseOpt({
      legend: { top: 0, textStyle: { color: css("--muted") }, icon: "roundRect" },
      grid: [{ left: 52, right: 62, top: 30, height: "56%" },
             { left: 52, right: 62, top: "74%", height: "16%" }],
      xAxis: [axisCat(d.dates, { axisLabel: { show: false } }), axisCat(d.dates, { gridIndex: 1 })],
      yAxis: [axisVal({ name: "情緒", min: -100, max: 100, scale: false }),
              axisVal({ name: "收盤", position: "right", splitLine: { show: false } }),
              axisVal({ gridIndex: 1, splitNumber: 2, name: "則數" })],
      series: [
        { name: "事件情緒", type: "bar", data: d.event_score,
          itemStyle: { color: (p) => (p.data >= 0 ? UP() : DOWN()), opacity: .8 } },
        line("全部新聞情緒", d.all_score, "#9aa2d0", 1, "dashed"),
        line("收盤價", d.close, "#ffc24b", 1.8, "solid", { yAxisIndex: 1 }),
        { name: "新聞則數", type: "bar", xAxisIndex: 1, yAxisIndex: 2, data: d.count,
          itemStyle: { color: css("--accent"), opacity: .55 } },
      ],
    }));
  }

  function validation(n) {
    const v = n.validation, c = v.corr;
    $("#news-verdict").innerHTML =
      `<div class="caution ${v.valid_days < 15 ? "warn" : "ok"}" style="font-weight:600;line-height:1.7">${esc(v.conclusion)}</div>`;

    const cell = (avg, up, cnt) => (cnt ? `${signed(avg)}%<small>　上漲 ${int(up)}%・${cnt} 次</small>` : "--");
    table($("#t-news-val"),
      [{ key: "name", label: "事件情緒" }, { key: "days", label: "天數" },
       { key: 1, label: "隔日" }, { key: 5, label: "5 日後" }, { key: 10, label: "10 日後" }],
      v.buckets,
      (r, col) => {
        if (col.key === "name") return `<td class="${r.name.includes("多") ? "pos" : r.name.includes("空") ? "neg" : ""}">${r.name}</td>`;
        if (col.key === "days") return `<td>${r.days}</td>`;
        const avg = r["avg" + col.key];
        return `<td class="${avg > 0 ? "pos" : avg < 0 ? "neg" : ""}">${cell(avg, r["up" + col.key], r["n" + col.key])}</td>`;
      });

    const cv = (x) => (isNum(x) ? signed(x) : "--");
    $("#news-corr").innerHTML =
      kv("全部新聞情緒 × 當天漲跌", cv(c.all_same)) +
      kv("全部新聞情緒 × 隔日漲跌", cv(c.all_next1)) +
      kv("事件情緒 × 當天漲跌", cv(c.event_same)) +
      kv("事件情緒 × 隔日漲跌", cv(c.event_next1)) +
      kv("事件情緒 × 5 日後漲跌", cv(c.event_next5)) +
      kv("新聞則數 × 隔日波動幅度", cv(c.volume_absret)) +
      `<p class="note">相關係數介於 -1～+1，絕對值低於 0.15 可視為沒有關聯。
        「當天」相關高代表新聞是在描述已發生的漲跌；有預測價值要看「隔日」與「5 日後」。
        事件情緒以 ${v.cuts[1]} 分以上為偏多、${v.cuts[0]} 分以下為偏空。樣本只有 ${v.valid_days} 個交易日，僅供參考。</p>`;
  }

  function categories(n) {
    const cats = [...n.categories].reverse();
    setChart("c-news-cat", baseOpt({
      grid: { left: 86, right: 46, top: 10, bottom: 24 },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" },
        backgroundColor: css("--panel-2"), borderColor: css("--line"),
        textStyle: { color: css("--txt"), fontSize: 11 },
        formatter: (p) => `${p[0].name}<br>${p[0].value} 則，平均情緒 ${signed(cats[p[0].dataIndex].avg, 0)}` },
      xAxis: axisVal({ name: "則" }),
      yAxis: { type: "category", data: cats.map((c) => c.name),
        axisLine: { lineStyle: { color: css("--line") } },
        axisLabel: { color: css("--muted") }, splitLine: { show: false } },
      series: [{ type: "bar", data: cats.map((c) => c.count),
        label: { show: true, position: "right", color: css("--muted"), fontSize: 10,
          formatter: (p) => signed(cats[p.dataIndex].avg, 0) },
        itemStyle: { color: (p) => {
          const a = cats[p.dataIndex].avg;
          return a >= 15 ? UP() : a <= -15 ? DOWN() : css("--accent");
        }, opacity: .8 } }],
    }));
    const words = (arr, cls) => arr.map((k) =>
      `<span class="chu-chip ${cls}"><b>${esc(k.word)}</b>${k.count}</span>`).join("") || "<span class='note'>無</span>";
    $("#news-words").innerHTML =
      `<p class="note" style="margin-top:0">長條右側數字為該類平均情緒。最常命中的關鍵字：</p>
       <div class="chu-aux">${words(n.keywords.positive, "bull")}</div>
       <div class="chu-aux">${words(n.keywords.negative, "bear")}</div>`;
  }

  function list(n) {
    const cats = ["全部", ...n.categories.map((c) => c.name)];
    $("#news-filter").innerHTML = cats.map((c) =>
      `<button class="tab ${c === filter ? "active" : ""}" data-cat="${esc(c)}">${esc(c)}</button>`).join("");
    $("#news-filter").querySelectorAll("button").forEach((b) =>
      b.addEventListener("click", () => { filter = b.dataset.cat; list(n); }));

    const rows = n.items.filter((i) => filter === "全部" || i.category === filter);
    $("#news-list").innerHTML = rows.length ? rows.map((i) => {
      const url = safeUrl(i.link);
      const title = url
        ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(i.title)}</a>`
        : esc(i.title);
      return `<li>
        <span class="news-score ${tone(i.label)}">${i.score > 0 ? "+" : ""}${i.score}</span>
        <div><div class="news-title">${title}</div>
          <div class="news-meta">${esc(i.time)}・${esc(i.source)}・${esc(i.category)}${i.dup > 1 ? `・${i.dup} 家轉載` : ""}${
            i.hits.length ? "・命中：" + i.hits.map(esc).join("、") : ""}</div></div>
      </li>`;
    }).join("") : "<li class='note'>這個分類沒有新聞</li>";
  }

  function render(n) {
    if (!n.available) {
      $("#news-summary").innerHTML =
        `<p class="note">${esc(n.error || "無法取得新聞")}</p>` +
        (n.warnings || []).map((w) => `<p class="warn-text">⚠ ${esc(w)}</p>`).join("");
      ["#news-verdict", "#news-corr", "#news-words", "#news-list", "#news-filter"].forEach((q) => { $(q).innerHTML = ""; });
      $("#t-news-val").innerHTML = "";
      clearChart("c-news"); clearChart("c-news-cat");
      return;
    }
    summary(n); chart(n); validation(n); categories(n); list(n);
  }

  async function load(force) {
    const days = $("#news-days").value || 30;
    const key = `${S.state.stock}:${days}`;
    if (force || S.state.newsFor !== key || !S.state.news) {
      S.state.news = await api(`/api/news/${S.state.stock}?days=${days}`);
      S.state.newsFor = key;
      filter = "全部";
    }
    render(S.state.news);
  }

  return { load, render };
})();
