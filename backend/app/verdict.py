"""買進評等：把各項指標合成一個明確結論，並用這檔股票自己的歷史驗證。

只看技術、籌碼、評價等可量化的指標；政策、突發事件、公司個別消息都不在範圍內。
結論是**規則的輸出**，不是對任何人的投資建議，也不保證獲利。
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import chu
from .analysis import _f

# 各面向權重（缺資料的面向會被拿掉，其餘按比例放大）
WEIGHTS = {"趨勢": 0.25, "籌碼": 0.20, "動能": 0.15, "波浪型態": 0.10,
           "評價": 0.10, "外資持股": 0.10, "風險": 0.10}
HIST_KEYS = ("趨勢", "籌碼", "動能", "風險")      # 歷史上每天都算得出來的面向

# 總分門檻（-100～+100）
BUY, LEAN_BUY, LEAN_SELL, SELL = 35, 15, -15, -35
OVERHEAT_BIAS = 15.0


def _c(x: Any, lo: float = -1.0, hi: float = 1.0):
    return np.clip(x, lo, hi)


def component_series(d: pd.DataFrame, inst_daily: pd.DataFrame) -> pd.DataFrame:
    """歷史上每天都能重算的四個面向，各自落在 -1（最空）～ +1（最多）。"""
    c = d["close"]
    out = pd.DataFrame(index=d.index)

    align = np.where((d["ma5"] > d["ma10"]) & (d["ma10"] > d["ma20"]), 1.0,
                     np.where((d["ma5"] < d["ma10"]) & (d["ma10"] < d["ma20"]), -1.0, 0.0))
    slope = d["ma20"].diff(5) / c * 100
    out["趨勢"] = pd.concat([
        _c((c / d["ma20"] - 1) * 100 / 8), _c((c / d["ma60"] - 1) * 100 / 12),
        pd.Series(align, index=d.index), _c(slope / 4),
    ], axis=1).mean(axis=1)

    out["動能"] = pd.concat([
        _c((d["rsi14"] - 50) / 30), _c(d["macd_hist"] / c * 100 / 1.5),
        _c(c.pct_change(5) * 100 / 8),
    ], axis=1).mean(axis=1)

    if inst_daily is not None and not inst_daily.empty:
        net = inst_daily.set_index("date")["net"].reindex(d["date"]).fillna(0)
        net.index = d.index
        parts = []
        for win in (5, 20):
            roll = net.rolling(win).sum()
            rank = roll.rolling(250, min_periods=40).rank(pct=True)   # 相對這檔股票自己的歷史
            parts.append((rank - 0.5) * 2)
        out["籌碼"] = pd.concat(parts, axis=1).mean(axis=1)
    else:
        out["籌碼"] = np.nan

    overheat = _c((d["bias20"] - 8) / 8, 0, 1)
    wild = _c((d["atr_pct"] - 3) / 4, 0, 1)
    out["風險"] = -(overheat + wild) / 2
    return out


def _combine(values: dict[str, float | None]) -> tuple[float, float]:
    """回傳 (總分 -100～100, 有資料的權重合計)。"""
    used = {k: v for k, v in values.items() if v is not None and not np.isnan(v)}
    total_w = sum(WEIGHTS[k] for k in used)
    if not total_w:
        return 0.0, 0.0
    return float(sum(v * WEIGHTS[k] for k, v in used.items()) / total_w * 100), total_w


def _rating(score: float, bias20: float) -> tuple[str, str, str]:
    """回傳 (代碼, 標題, 一句話)。"""
    if score >= BUY and bias20 >= OVERHEAT_BIAS:
        return ("wait_pullback", "偏多但已過熱，不宜現在追高",
                "各項指標偏多，但股價離月線太遠，規則建議等回檔再評估。")
    if score >= BUY:
        return "buy", "偏多，值得列入買進考慮", "多數指標同時偏多，符合本系統的買進條件。"
    if score >= LEAN_BUY:
        return ("lean_buy", "略偏多，建議等進場訊號確認",
                "指標偏多但力道不足，規則建議等回檔不破或帶量突破再進場。")
    if score > LEAN_SELL:
        return "hold", "中性，建議觀望", "多空指標互相抵銷，沒有明確方向。"
    if score > SELL:
        return "lean_sell", "略偏空，目前不建議買進", "偏空的指標多於偏多的指標。"
    return "sell", "偏空，不建議買進", "多數指標同時偏空，不符合買進條件。"


def _bucket(score: float) -> str:
    if score >= BUY:
        return "偏多（≥35）"
    if score >= LEAN_BUY:
        return "略偏多（15～35）"
    if score > LEAN_SELL:
        return "中性（-15～15）"
    if score > SELL:
        return "略偏空（-35～-15）"
    return "偏空（≤-35）"


BUCKET_ORDER = ["偏多（≥35）", "略偏多（15～35）", "中性（-15～15）", "略偏空（-35～-15）", "偏空（≤-35）"]


def history_check(d: pd.DataFrame, comps: pd.DataFrame) -> dict[str, Any]:
    """用同一套門檻回頭看：過去出現各種評等之後，股價實際怎麼走。"""
    w = np.array([WEIGHTS[k] for k in HIST_KEYS])
    vals = comps[list(HIST_KEYS)]
    mask = vals.notna()
    wsum = (mask * w).sum(axis=1)
    hist = (vals.fillna(0) * w).sum(axis=1) / wsum.replace(0, np.nan) * 100
    hist = hist[d["ma60"].notna()]

    close = d["close"]
    rows = []
    frame = pd.DataFrame({"score": hist})
    for n in (10, 20):
        frame[f"f{n}"] = (close.shift(-n) / close - 1) * 100
    frame = frame.dropna(subset=["score"])
    frame["bucket"] = frame["score"].map(_bucket)

    def stat(sub: pd.DataFrame, name: str) -> dict[str, Any]:
        row: dict[str, Any] = {"name": name, "days": int(len(sub))}
        for n in (10, 20):
            v = sub[f"f{n}"].dropna()
            row[f"n{n}"] = int(len(v))
            row[f"avg{n}"] = _f(float(v.mean())) if len(v) else None
            row[f"up{n}"] = _f(float((v > 0).mean() * 100), 0) if len(v) else None
        return row

    for name in BUCKET_ORDER:
        rows.append(stat(frame[frame["bucket"] == name], name))
    base = stat(frame, "全部交易日")

    bull = frame[frame["score"] >= LEAN_BUY]["f20"].dropna()
    bear = frame[frame["score"] <= LEAN_SELL]["f20"].dropna()
    if len(bull) < 15 or len(bear) < 15:
        conclusion = "偏多或偏空的歷史樣本不足 15 天，這檔股票還無法驗證這套評等準不準。"
        reliable = None
    else:
        gap = float(bull.mean() - bear.mean())
        if gap >= 2:
            conclusion = (f"過去評等偏多之後 20 日平均 {bull.mean():+.1f}%，偏空之後 {bear.mean():+.1f}%，"
                          f"方向一致，這套評等在這檔股票上過去有參考價值。")
            reliable = True
        elif gap <= -2:
            conclusion = (f"過去評等偏多之後 20 日平均 {bull.mean():+.1f}%，反而比偏空之後的 {bear.mean():+.1f}% 差，"
                          f"這套評等在這檔股票上過去是反指標，結論請保守看待。")
            reliable = False
        else:
            conclusion = (f"過去評等偏多之後 20 日平均 {bull.mean():+.1f}%，偏空之後 {bear.mean():+.1f}%，"
                          f"兩者差不多，這套評等在這檔股票上過去沒有分辨力。")
            reliable = False
    return {"buckets": rows, "baseline": base, "conclusion": conclusion, "reliable": reliable,
            "days": int(len(frame)),
            "note": "歷史驗證只用每天都能重算的趨勢、動能、籌碼、風險四個面向（不含評價、外資持股、波浪型態），"
                    "相鄰日期的 20 日報酬互相重疊，樣本並不獨立；未計交易成本。過去表現不代表未來。"}


def build(d: pd.DataFrame, inst_daily: pd.DataFrame, shares: pd.DataFrame,
          per_series: pd.Series | None, zones: dict[str, Any]) -> dict[str, Any]:
    if len(d) < 70:
        return {"available": False, "error": "資料不足 70 個交易日，無法給出評等"}

    comps = component_series(d, inst_daily)
    last = d.iloc[-1]
    close = float(last["close"])
    ma20, ma60 = float(last["ma20"]), float(last["ma60"])
    bias20 = float(last["bias20"])
    atr, atr_pct = float(last["atr14"]), float(last["atr_pct"])

    values: dict[str, float | None] = {k: (float(comps[k].iloc[-1]) if pd.notna(comps[k].iloc[-1]) else None)
                                       for k in HIST_KEYS}
    texts: dict[str, str] = {}

    align = ("多頭排列" if last["ma5"] > last["ma10"] > last["ma20"]
             else "空頭排列" if last["ma5"] < last["ma10"] < last["ma20"] else "排列不一")
    texts["趨勢"] = (f"收盤在月線{'之上' if close >= ma20 else '之下'} {(close / ma20 - 1) * 100:+.1f}%、"
                   f"季線{'之上' if close >= ma60 else '之下'} {(close / ma60 - 1) * 100:+.1f}%，均線{align}")
    r5 = float((close / d["close"].iloc[-6] - 1) * 100)
    texts["動能"] = (f"RSI {float(last['rsi14']):.0f}、MACD 柱狀體為{'正' if last['macd_hist'] > 0 else '負'}、"
                   f"近 5 日漲跌 {r5:+.1f}%")
    if inst_daily is not None and not inst_daily.empty:
        n5, n20 = float(inst_daily["net"].tail(5).sum()), float(inst_daily["net"].tail(20).sum())
        texts["籌碼"] = f"三大法人近 5 日 {n5:+,.0f} 張、近 20 日 {n20:+,.0f} 張（與這檔股票自身歷史相比）"
    else:
        texts["籌碼"] = "未取得法人資料"
    texts["風險"] = f"月線乖離 {bias20:+.1f}%、ATR 佔股價 {atr_pct:.1f}%（只扣分不加分）"

    pivots = chu.turning_points(d)
    wave, winfo = chu._trend_at(pivots, len(d) - 1)
    values["波浪型態"] = {"多頭": 1.0, "空頭": -1.0}.get(wave, 0.0)
    texts["波浪型態"] = {"多頭": "轉折波頭頭高、底底高（多頭架構）", "空頭": "轉折波頭頭低、底底低（空頭架構）",
                       "盤整": "轉折波方向不一致（盤整）"}[wave]

    values["評價"] = None
    texts["評價"] = "無本益比資料（ETF 或虧損公司），不列入計算"
    if per_series is not None and len(per_series) > 60 and float(per_series.iloc[-1]) > 0:
        cur = float(per_series.iloc[-1])
        pct = float((per_series <= cur).mean() * 100)
        values["評價"] = float(_c((50 - pct) / 50))
        texts["評價"] = f"本益比 {cur:.1f} 倍，位於近 5 年第 {pct:.0f} 百分位（越低越便宜）"

    values["外資持股"] = None
    texts["外資持股"] = "未取得外資持股資料，不列入計算"
    if shares is not None and not shares.empty and len(shares) > 21:
        chg = float(shares["foreign_ratio"].iloc[-1] - shares["foreign_ratio"].iloc[-21])
        values["外資持股"] = float(_c(chg / 1.5))
        texts["外資持股"] = f"外資持股比率近 20 日 {chg:+.2f} 個百分點"

    score, coverage = _combine(values)
    code, title, summary = _rating(score, bias20)

    used_w = sum(WEIGHTS[k] for k, v in values.items() if v is not None) or 1.0
    components, pros, cons = [], [], []
    for name in WEIGHTS:
        v = values.get(name)
        pts = None if v is None else v * WEIGHTS[name] / used_w * 100
        tone = "neutral" if v is None or abs(v) < 0.15 else "bull" if v > 0 else "bear"
        components.append({"name": name, "weight": int(round(WEIGHTS[name] * 100)),
                           "value": _f(v), "points": _f(pts, 1), "tone": tone, "text": texts[name]})
        if tone == "bull":
            pros.append({"name": name, "text": texts[name], "points": _f(pts, 1)})
        elif tone == "bear":
            cons.append({"name": name, "text": texts[name], "points": _f(pts, 1)})
    pros.sort(key=lambda x: -(x["points"] or 0))
    cons.sort(key=lambda x: (x["points"] or 0))

    # 信心：有多少權重的面向與總分同方向 × 資料涵蓋率
    sign = 1 if score >= 0 else -1
    agree = sum(WEIGHTS[k] for k, v in values.items() if v is not None and v * sign > 0.15) / used_w
    confidence = int(round(agree * coverage * 100))

    support, resistance = zones.get("support"), zones.get("resistance")
    stop = close - 2 * atr
    last_low = winfo.get("l_last") if winfo else None
    if score >= LEAN_BUY:
        invalid = [f"收盤跌破月線 {ma20:,.2f}"]
        if last_low:
            invalid.append(f"跌破前一個轉折低點 {last_low:,.2f}（多頭架構被破壞）")
        invalid.append("三大法人由買轉賣且連續數日")
    elif score <= LEAN_SELL:
        invalid = [f"收盤站回月線 {ma20:,.2f} 之上並守住", "三大法人由賣轉買且連續數日",
                   "轉折波出現底底高"]
    else:
        invalid = [f"帶量突破近期壓力 {resistance:,.2f}" if resistance else "帶量突破近期高點",
                   f"跌破近期支撐 {support:,.2f}" if support else "跌破近期低點"]

    return {
        "available": True,
        "code": code, "title": title, "summary": summary,
        "score": int(round(score)), "confidence": confidence,
        "coverage": int(round(coverage * 100)),
        "thresholds": {"buy": BUY, "lean_buy": LEAN_BUY, "lean_sell": LEAN_SELL, "sell": SELL},
        "components": components, "pros": pros, "cons": cons,
        "invalidation": invalid,
        "levels": {"close": _f(close), "ma20": _f(ma20), "ma60": _f(ma60),
                   "support": _f(support), "resistance": _f(resistance),
                   "stop_2atr": _f(stop), "stop_pct": _f((stop / close - 1) * 100),
                   "atr": _f(atr)},
        "history": history_check(d, comps),
        "scope": "只依技術、籌碼、評價等量化指標計算，不含政策、總體經濟、突發事件與公司個別消息。"
                 "這是規則的輸出結果，不是對任何人的投資建議，也不保證獲利；實際買賣請自行判斷並控制部位。",
    }
