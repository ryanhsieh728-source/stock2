/* 搜尋框：可輸入股票代號或中文名稱，邊打邊出現建議清單。 */
window.SEARCH = (() => {
  "use strict";
  const S = window.SR;
  const { $, api, toast } = S;

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const looksLikeId = (t) => /^[0-9]{4,6}[A-Za-z]?$/.test(t);

  let items = [];
  let active = -1;
  let timer = null;
  let seq = 0;
  let go = () => {};

  const box = () => $("#search-suggest");
  const input = () => $("#stock-input");

  function close() {
    box().hidden = true;
    input().setAttribute("aria-expanded", "false");
    active = -1;
  }

  function paint() {
    const el = box();
    if (!items.length) { close(); return; }
    el.innerHTML = items.map((it, i) => `
      <li role="option" data-i="${i}" class="${i === active ? "active" : ""}" aria-selected="${i === active}">
        <b>${esc(it.stock_id)}</b><span>${esc(it.stock_name)}</span><em>${esc(it.industry || "")}</em>
      </li>`).join("");
    el.hidden = false;
    input().setAttribute("aria-expanded", "true");
  }

  async function query(text) {
    const mine = ++seq;
    try {
      const r = await api(`/api/search?q=${encodeURIComponent(text)}`);
      if (mine !== seq) return;            // 較舊的請求比較晚回來就丟掉
      items = r.results || [];
      active = -1;
      paint();
    } catch (_) { /* 建議清單失敗不影響直接輸入代號 */ }
  }

  function pick(it) {
    close();
    input().value = it.stock_id;
    go(it.stock_id);
  }

  async function submit() {
    const text = input().value.trim();
    if (!text) return;
    if (active >= 0 && items[active]) { pick(items[active]); return; }
    if (looksLikeId(text)) { close(); go(text.toUpperCase()); return; }
    // 輸入的是名稱：取最相符的一筆
    try {
      const r = await api(`/api/search?q=${encodeURIComponent(text)}`);
      if (r.results && r.results.length) pick(r.results[0]);
      else toast(`找不到「${text}」，請改用股票代號或換個關鍵字`, 4000);
    } catch (e) {
      toast("搜尋失敗：" + e.message, 4000);
    }
  }

  function init(loadFn) {
    go = loadFn;
    const el = input();

    $("#search").addEventListener("submit", (e) => { e.preventDefault(); submit(); });

    el.addEventListener("input", () => {
      clearTimeout(timer);
      const text = el.value.trim();
      if (!text) { items = []; close(); return; }
      timer = setTimeout(() => query(text), 180);
    });

    el.addEventListener("keydown", (e) => {
      if (e.isComposing || e.keyCode === 229) return;   // 注音／倉頡選字中，不要搶方向鍵與 Enter
      if (box().hidden || !items.length) return;
      if (e.key === "ArrowDown") { e.preventDefault(); active = (active + 1) % items.length; paint(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); active = (active - 1 + items.length) % items.length; paint(); }
      else if (e.key === "Escape") { close(); }
    });

    el.addEventListener("focus", () => { el.select(); });

    // 用 mousedown 而不是 click：click 之前輸入框會先失焦
    box().addEventListener("mousedown", (e) => {
      const li = e.target.closest("li[data-i]");
      if (!li) return;
      e.preventDefault();
      pick(items[Number(li.dataset.i)]);
    });

    document.addEventListener("click", (e) => { if (!e.target.closest("#search")) close(); });
  }

  return { init };
})();
