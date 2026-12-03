"""新聞情緒：抓新聞、去重、關鍵字情緒、事件分類、事後驗證。

來源以 FinMind TaiwanStockNews 為主（一次只能取一天，所以逐日抓並快取），
全部失敗時改用 Google 新聞 RSS。情緒是**關鍵字規則**，只看標題，判讀粗糙，
頁面上附事後驗證，讓使用者自己看這個指標對該檔股票準不準。
不構成投資建議。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any
from xml.etree import ElementTree

import numpy as np
import pandas as pd

from . import finmind as fm
from .analysis import _f

GOOGLE_RSS = "https://news.google.com/rss/search"
CACHE_DIR = os.getenv("NEWS_CACHE_DIR", "/srv/data/news")
CONCURRENCY = int(os.getenv("NEWS_CONCURRENCY", "6"))
MAX_DAYS_WORKERS = 15            # Workers 每個請求的對外連線數有限
BULL_CUT, BEAR_CUT = 15, -15     # 每日情緒分數的偏多／偏空門檻

# 過去日期的新聞不會再變，記在記憶體（Docker 另存磁碟），避免重複消耗 FinMind 額度
_mem: dict[str, dict[str, list[dict]]] = {}

# ------------------------------------------------------------------ 關鍵字
# 先比對長詞並遮蔽，避免「利空出盡」被算成利空、「跌幅收斂」被算成跌
PHRASES: list[tuple[str, int]] = [
    ("利空出盡", 2), ("利多出盡", -2), ("不跌反漲", 2), ("不漲反跌", -2),
    ("跌幅收斂", 1), ("漲幅收斂", -1), ("由黑翻紅", 1), ("由紅翻黑", -1),
    ("跌不下去", 1), ("漲不動", -1), ("未見起色", -1), ("止跌", 1),
    ("優於預期", 3), ("超乎預期", 3), ("不如預期", -3), ("低於預期", -3), ("遜於預期", -3),
    ("創新高", 3), ("創新低", -3), ("歷史新高", 3), ("歷史新低", -3),
    ("目標價上調", 2), ("目標價調升", 2), ("目標價下調", -2), ("目標價調降", -2),
]
POSITIVE: dict[str, int] = {
    "漲停": 3, "大漲": 2, "飆漲": 2, "強彈": 2, "勁揚": 2, "噴出": 2, "暢旺": 2, "亮眼": 2,
    "利多": 2, "調升": 2, "上修": 2, "升評": 2, "看好": 2, "看多": 2, "喊買": 2, "新高": 2,
    "上漲": 1, "走高": 1, "翻紅": 1, "反彈": 1, "攻上": 1, "站上": 1, "突破": 1, "買超": 1,
    "加碼": 1, "年增": 1, "成長": 1, "受惠": 1, "接單": 1, "擴產": 1, "回升": 1, "轉強": 1,
    "回神": 1, "填息": 1, "買進": 1, "報喜": 2, "大單": 1,
}
NEGATIVE: dict[str, int] = {
    "跌停": 3, "重挫": 3, "暴跌": 3, "血洗": 3, "大跌": 2, "崩跌": 2, "重摔": 2, "摜破": 2,
    "利空": 2, "調降": 2, "下修": 2, "降評": 2, "看壞": 2, "看空": 2, "衰退": 2, "虧損": 2,
    "砍單": 2, "裁員": 2, "制裁": 2, "賣光": 2, "新低": 2,
    "下跌": 1, "走低": 1, "翻黑": 1, "跌破": 1, "失守": 1, "賣超": 1, "減碼": 1, "提款": 1,
    "年減": 1, "疑慮": 1, "示警": 1, "警訊": 1, "拖累": 1, "賣壓": 1, "套牢": 1, "貼息": 1,
    "轉弱": 1, "禁令": 1, "關稅": 1, "出脫": 1, "倒貨": 2,
}
_ALL = sorted(PHRASES + [(k, v) for k, v in POSITIVE.items()] + [(k, -v) for k, v in NEGATIVE.items()],
              key=lambda kv: -len(kv[0]))

CATEGORIES: list[tuple[str, str]] = [
    ("財報營收", r"財報|營收|EPS|獲利|毛利|季報|年報|盈餘"),
    ("法說展望", r"法說|展望|財測|指引"),
    ("評等目標價", r"目標價|評等|升評|降評|喊買|調升|調降"),
    ("股利", r"股利|配息|除息|填息|殖利率"),
    ("法人籌碼", r"外資|投信|自營商|買超|賣超|融資|融券|借券|申報轉讓|持股"),
    ("產業訂單", r"訂單|接單|擴產|產能|製程|客戶|供應鏈|晶片|關稅|禁令|AI"),
    ("行情描述", r"開盤|收盤|盤中|早盤|尾盤|零股|排行|漲停|跌停|台股|大盤|加權|指數"),
]
PRICE_TALK = "行情描述"


def score_title(title: str, stock_name: str = "") -> tuple[int, list[str]]:
    """回傳 (-100..100 的分數, 命中的關鍵字)。"""
    text, raw, hits = title, 0, []
    for word, weight in _ALL:
        if word in text:
            raw += weight * text.count(word)
            hits.append(word)
            text = text.replace(word, "＿" * len(word))
    # 「台積電跌 5 元、台股翻紅」這類標題：以緊跟在股名後面的漲跌為準
    if stock_name and len(stock_name) >= 2:
        if re.search(re.escape(stock_name) + r"[^，。、\s｜|]{0,4}?[漲揚升]", title):
            raw += 2
        if re.search(re.escape(stock_name) + r"[^，。、\s｜|]{0,4}?[跌挫黑]", title):
            raw -= 2
    return int(round(max(-3, min(3, raw)) / 3 * 100)), hits


def categorize(title: str) -> str:
    for name, pattern in CATEGORIES:
        if re.search(pattern, title, re.I):
            return name
    return "其他"


def _norm(title: str) -> str:
    t = re.sub(r"\s[-–—|｜]\s[^-–—|｜]{1,24}$", "", title)       # 去掉結尾的「 - 媒體名」
    return re.sub(r"[\s\W_]+", "", t)


def _label(score: float | None) -> str:
    if score is None:
        return "無資料"
    return "偏多" if score >= BULL_CUT else "偏空" if score <= BEAR_CUT else "中性"


# ------------------------------------------------------------------ 快取
def _disk_path(stock_id: str) -> str:
    return os.path.join(CACHE_DIR, f"{re.sub(r'[^0-9A-Za-z]', '', stock_id)}.json")


def _load_disk(stock_id: str) -> dict[str, list[dict]]:
    if fm.IS_PYODIDE:
        return {}
    try:
        with open(_disk_path(stock_id), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_disk(stock_id: str, data: dict[str, list[dict]]) -> None:
    if fm.IS_PYODIDE:
        return
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = _disk_path(stock_id) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, _disk_path(stock_id))
    except OSError:
        pass                      # 沒有可寫的磁碟就只用記憶體


# ------------------------------------------------------------------ 抓取
async def _finmind_day(stock_id: str, day: str) -> tuple[str, list[dict] | None, str | None]:
    # 今天的新聞還在增加，最多快取 15 分鐘；過去日期由本模組自己永久保存
    df, err = await fm.try_fetch("TaiwanStockNews", data_id=stock_id, start_date=day, max_age=900)
    if err:
        return day, None, err
    rows = []
    for _, r in df.iterrows():
        ts = r.get("date")
        rows.append({
            "time": pd.Timestamp(ts).strftime("%Y-%m-%d %H:%M") if pd.notna(ts) else day,
            "title": str(r.get("title") or "").strip(),
            "source": str(r.get("source") or "").strip(),
            "link": str(r.get("link") or "").strip(),
        })
    return day, [x for x in rows if x["title"]], None


async def _http_text(url: str, params: dict[str, str], timeout: float = 25.0) -> str:
    if fm.IS_PYODIDE:
        import js
        from urllib.parse import urlencode
        resp = await js.fetch(url + "?" + urlencode(params),
                              signal=js.AbortSignal.timeout(int(timeout * 1000)))
        return str(await resp.text())
    import httpx
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        return (await client.get(url, params=params)).text


async def _google_rss(stock_id: str, stock_name: str) -> list[dict]:
    """備援來源：只有近期約 100 則，日期分布不均。"""
    try:
        text = await _http_text(GOOGLE_RSS, {"q": f"{stock_name} {stock_id}", "hl": "zh-TW",
                                             "gl": "TW", "ceid": "TW:zh-Hant"})
        root = ElementTree.fromstring(text)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        ts = pd.to_datetime(item.findtext("pubDate"), errors="coerce", utc=True)
        if not title or pd.isna(ts):
            continue
        # 直接加 8 小時換成台灣時間；Workers（Pyodide）沒有時區資料庫，不能用 tz_convert
        local = ts + pd.Timedelta(hours=8)
        out.append({"time": local.strftime("%Y-%m-%d %H:%M"), "title": title,
                    "source": (item.findtext("source") or "Google 新聞").strip(),
                    "link": (item.findtext("link") or "").strip()})
    return out


async def collect(stock_id: str, stock_name: str, first_day: date) -> tuple[list[dict], str, list[str]]:
    """回傳 (新聞列, 來源名稱, 警告)。"""
    warnings: list[str] = []
    # 一律以台灣日期為準：Workers 上的系統時間是 UTC，早上會比台灣慢一天
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    days = [(first_day + timedelta(days=i)).isoformat()
            for i in range((today - first_day).days + 1)]

    store = _mem.setdefault(stock_id, _load_disk(stock_id))
    todo = [d for d in days if d not in store or d == today.isoformat()]
    dirty, failed = False, 0
    for i in range(0, len(todo), CONCURRENCY):
        results = await asyncio.gather(*[_finmind_day(stock_id, d) for d in todo[i:i + CONCURRENCY]])
        stop = False
        for day, rows, err in results:
            if err:
                failed += 1
                if "402" in err or "401" in err:
                    warnings.append(err)
                    stop = True
                continue
            store[day] = rows or []
            dirty = dirty or day != today.isoformat()
        if stop:
            break
    if dirty:
        _save_disk(stock_id, {k: v for k, v in store.items() if k != today.isoformat()})
    if failed and not warnings:
        warnings.append(f"有 {failed} 天的新聞取得失敗")

    rows = [dict(r) for d in days for r in store.get(d, [])]
    if rows:
        return rows, "FinMind TaiwanStockNews", warnings
    rows = await _google_rss(stock_id, stock_name)
    if rows:
        warnings.append("FinMind 新聞取得失敗，改用 Google 新聞 RSS（僅近期約 100 則）")
        return rows, "Google 新聞 RSS", warnings
    return [], "無", warnings + ["所有新聞來源都沒有回傳資料"]


# ------------------------------------------------------------------ 分析
def _dedupe(rows: list[dict], stock_name: str) -> list[dict]:
    seen: dict[tuple[str, str], dict] = {}
    for r in sorted(rows, key=lambda x: x["time"]):
        key = (r["time"][:10], _norm(r["title"]))
        if key in seen:
            seen[key]["dup"] += 1
            continue
        score, hits = score_title(r["title"], stock_name)
        seen[key] = dict(r, dup=1, score=score, hits=hits[:6],
                         category=categorize(r["title"]), label=_label(score), day=r["time"][:10])
    return list(seen.values())


def _corr(a: pd.Series, b: pd.Series) -> float | None:
    j = pd.concat([a, b], axis=1).dropna()
    if len(j) < 8 or j.iloc[:, 0].std() == 0 or j.iloc[:, 1].std() == 0:
        return None
    return float(j.iloc[:, 0].corr(j.iloc[:, 1]))


async def analyze(stock_id: str, stock_name: str, prices: pd.DataFrame, days: int) -> dict[str, Any]:
    if fm.IS_PYODIDE:
        days = min(days, MAX_DAYS_WORKERS)
    px = prices[["date", "close"]].dropna().reset_index(drop=True)
    if len(px) < days + 2:
        days = max(5, len(px) - 2)
    window = px.tail(days).reset_index(drop=True)
    tdates = [pd.Timestamp(x).date() for x in window["date"]]

    t0 = time.time()
    rows, source, warnings = await collect(stock_id, stock_name, tdates[0])
    items = _dedupe(rows, stock_name)
    if not items:
        return {"available": False, "error": "沒有取得任何新聞", "warnings": warnings}

    # 把每則新聞歸到「當天或之後的第一個交易日」：收盤前已知，往後算報酬才沒有偷看
    tset = [d.isoformat() for d in tdates]
    def trading_day(day: str) -> str | None:
        for t in tset:
            if t >= day:
                return t
        return None
    for it in items:
        it["tday"] = trading_day(it["day"])

    df = pd.DataFrame(items)
    close = pd.Series(window["close"].values, index=tset, dtype=float)
    full_close = px.set_index(px["date"].dt.strftime("%Y-%m-%d"))["close"].astype(float)
    ret_same = full_close.pct_change().reindex(tset) * 100
    fwd = {n: (full_close.shift(-n) / full_close - 1).reindex(tset) * 100 for n in (1, 5, 10)}

    placed = df.dropna(subset=["tday"])
    all_score = placed.groupby("tday")["score"].mean().reindex(tset)
    event = placed[placed["category"] != PRICE_TALK]
    event_score = event.groupby("tday")["score"].mean().reindex(tset)
    count = placed.groupby("tday")["score"].size().reindex(tset).fillna(0)

    # ---- 事後驗證（以排除行情描述的事件情緒分組）
    buckets = []
    for name, mask in (("偏多日", event_score >= BULL_CUT), ("中性日", (event_score > BEAR_CUT) & (event_score < BULL_CUT)),
                       ("偏空日", event_score <= BEAR_CUT)):
        row: dict[str, Any] = {"name": name, "days": int(mask.sum())}
        for n in (1, 5, 10):
            vals = fwd[n][mask].dropna()
            row[f"n{n}"] = int(len(vals))
            row[f"avg{n}"] = _f(float(vals.mean())) if len(vals) else None
            row[f"up{n}"] = _f(float((vals > 0).mean() * 100), 0) if len(vals) else None
        buckets.append(row)

    corr = {
        "all_same": _f(_corr(all_score, ret_same)), "all_next1": _f(_corr(all_score, fwd[1])),
        "all_next5": _f(_corr(all_score, fwd[5])),
        "event_same": _f(_corr(event_score, ret_same)), "event_next1": _f(_corr(event_score, fwd[1])),
        "event_next5": _f(_corr(event_score, fwd[5])),
        "volume_absret": _f(_corr(count, fwd[1].abs())),
    }
    valid_days = int(event_score.notna().sum())
    c_same, c_next = corr["all_same"], corr["event_next1"]
    if valid_days < 15:
        conclusion = f"有事件新聞的交易日只有 {valid_days} 天，樣本太少，下面的統計還不能下結論。"
    elif c_next is None:
        conclusion = "情緒分數變化太小，無法計算與後續漲跌的關聯。"
    elif abs(c_next) < 0.15:
        conclusion = "事件情緒與隔日漲跌幾乎沒有關聯，這段期間新聞情緒對這檔股票沒有預測力。"
    elif c_next > 0:
        conclusion = "事件情緒與隔日漲跌呈正向關聯，這段期間有一點參考價值，但樣本仍少。"
    else:
        conclusion = "事件情緒與隔日漲跌呈反向關聯（新聞偏多後反而偏弱），可能是利多出盡。"
    if c_same is not None and c_same >= 0.3:
        conclusion += f" 全部新聞的情緒與「當天」漲跌相關達 {c_same:.2f}，代表標題多半在描述已經發生的行情。"

    # ---- 分類統計
    cats = (df.groupby("category").agg(count=("score", "size"), avg=("score", "mean"))
            .sort_values("count", ascending=False).reset_index())
    hit_count: dict[str, int] = {}
    for hs in df["hits"]:
        for h in hs:
            hit_count[h] = hit_count.get(h, 0) + 1
    word_sign = {w: v for w, v in _ALL}
    top = sorted(hit_count.items(), key=lambda kv: -kv[1])
    top_pos = [{"word": w, "count": c} for w, c in top if word_sign.get(w, 0) > 0][:8]
    top_neg = [{"word": w, "count": c} for w, c in top if word_sign.get(w, 0) < 0][:8]

    # ---- 最新一個有新聞的日子
    latest_day = max(df["day"])
    latest = df[df["day"] == latest_day]
    latest_event = latest[latest["category"] != PRICE_TALK]
    base = latest_event if len(latest_event) else latest
    today_score = float(base["score"].mean())
    recent5 = event_score.dropna().tail(5)

    newest = sorted(items, key=lambda x: x["time"], reverse=True)[:60]
    return {
        "available": True,
        "source": source,
        "warnings": warnings,
        "coverage": {"from": tset[0], "to": tset[-1], "trading_days": len(tset),
                     "days_with_news": int((count > 0).sum()),
                     "raw": int(len(rows)), "unique": int(len(items)),
                     "elapsed": _f(time.time() - t0, 1)},
        "today": {"date": latest_day, "score": int(round(today_score)), "label": _label(today_score),
                  "count": int(len(latest)), "events": int(len(latest_event)),
                  "pos": int((latest["score"] >= BULL_CUT).sum()),
                  "neg": int((latest["score"] <= BEAR_CUT).sum()),
                  "neu": int(((latest["score"] > BEAR_CUT) & (latest["score"] < BULL_CUT)).sum()),
                  "avg5": _f(float(recent5.mean()), 0) if len(recent5) else None},
        "daily": {"dates": tset, "close": [_f(v) for v in close],
                  "event_score": [_f(v, 0) for v in event_score],
                  "all_score": [_f(v, 0) for v in all_score],
                  "count": [int(v) for v in count]},
        "categories": [{"name": r["category"], "count": int(r["count"]), "avg": _f(r["avg"], 0)}
                       for _, r in cats.iterrows()],
        "keywords": {"positive": top_pos, "negative": top_neg},
        "validation": {"buckets": buckets, "corr": corr, "valid_days": valid_days,
                       "conclusion": conclusion, "cuts": [BEAR_CUT, BULL_CUT]},
        "items": [{k: it[k] for k in ("time", "title", "source", "link", "score", "label",
                                      "category", "dup", "hits")} for it in newest],
        "method": "情緒為關鍵字規則，只看標題：命中正向詞加分、負向詞扣分，緊跟在股名後的漲跌另外加權，"
                  "單則分數介於 -100～+100。同一天標題相同的轉載只算一則。"
                  "「事件情緒」排除了單純描述盤勢的標題。判讀粗糙，反諷或複雜句會判錯。",
    }
