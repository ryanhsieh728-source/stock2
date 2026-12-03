"""Rule-based scoring layer: turns indicators + chip data into dashboard verdicts.

Every number here is a *rule-based* score, not a probability and not a
profit forecast. Nothing in this module is investment advice.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd


def _f(x: Any, nd: int = 2) -> float | None:
    """Safe float: NaN/inf -> None so JSON stays valid."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return round(v, nd)


def _fl(values: Any, nd: int = 2) -> list:
    """整條數列一次轉成 JSON 安全的 list（NaN/inf -> None）。
    比逐值呼叫 _f 快很多，圖表數列一律用這個。"""
    a = np.asarray(values, dtype=float)
    out = np.round(a, nd).astype(object)
    out[~np.isfinite(a)] = None
    return out.tolist()


def _clip(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


def _scale(value: float, lo: float, hi: float) -> float:
    """Map value in [lo, hi] onto 0..100, clipped."""
    if hi == lo:
        return 50.0
    return _clip((value - lo) / (hi - lo) * 100.0)


# ---------------------------------------------------------------- dimensions

def trend_score(d: pd.DataFrame) -> float:
    last = d.iloc[-1]
    pts = []
    for n in (20, 60):
        ma = last.get(f"ma{n}")
        if pd.notna(ma) and ma:
            pts.append(_scale((last["close"] / ma - 1) * 100, -8, 8))
    ma5, ma10, ma20 = last.get("ma5"), last.get("ma10"), last.get("ma20")
    if all(pd.notna(x) for x in (ma5, ma10, ma20)):
        if ma5 > ma10 > ma20:
            pts.append(85.0)
        elif ma5 < ma10 < ma20:
            pts.append(15.0)
        else:
            pts.append(50.0)
    slope = d["ma20"].diff(5).iloc[-1]
    if pd.notna(slope) and last["close"]:
        pts.append(_scale(slope / last["close"] * 100, -4, 4))
    return float(np.mean(pts)) if pts else 50.0


def momentum_score(d: pd.DataFrame) -> float:
    last = d.iloc[-1]
    pts = []
    if pd.notna(last.get("rsi14")):
        pts.append(_clip(float(last["rsi14"])))
    if pd.notna(last.get("macd_hist")) and last["close"]:
        pts.append(_scale(last["macd_hist"] / last["close"] * 100, -2, 2))
    if len(d) > 5:
        r5 = (d["close"].iloc[-1] / d["close"].iloc[-6] - 1) * 100
        pts.append(_scale(r5, -8, 8))
    if pd.notna(last.get("kd_k")):
        pts.append(_clip(float(last["kd_k"])))
    return float(np.mean(pts)) if pts else 50.0


def volatility_score(d: pd.DataFrame) -> float:
    """High score = calm. ATR% of 1% -> ~90, 6% -> ~10."""
    a = d["atr_pct"].iloc[-1]
    if pd.isna(a):
        return 50.0
    return _clip(100 - _scale(float(a), 0.8, 6.0))


def liquidity_score(d: pd.DataFrame) -> float:
    last = d.iloc[-1]
    if pd.isna(last.get("vol_ma20")) or not last["vol_ma20"]:
        return 50.0
    ratio = last["volume"] / last["vol_ma20"]
    return _scale(ratio, 0.3, 2.2)


def pctile_of(series: pd.Series, value: float) -> float:
    """Where `value` sits inside the stock's own history, as 0..100.

    Scale-free: 用個股自身分布，避免固定張數門檻讓大型股永遠貼在 0 或 100。
    """
    s = pd.Series(series).dropna()
    if len(s) < 10:
        return 50.0
    return float((s <= value).mean() * 100)


def rolling_sum_history(net: pd.Series, win: int) -> pd.Series:
    return net.rolling(win, min_periods=win).sum().dropna()


def institutional_score(inst: pd.DataFrame) -> float:
    """Net institutional buying over 5 and 20 sessions, ranked against own history."""
    if inst is None or inst.empty:
        return 50.0
    net = inst["net"]
    pts = []
    for win in (5, 20):
        hist = rolling_sum_history(net, win)
        if len(hist) >= 10:
            pts.append(pctile_of(hist, float(net.tail(win).sum())))
    return float(np.mean(pts)) if pts else 50.0


def chip_health_score(inst: pd.DataFrame, margin: pd.DataFrame, d: pd.DataFrame) -> float:
    """Institutional support up, retail leverage down, price above VWAP."""
    pts = []
    if inst is not None and not inst.empty:
        for win in (20, 5):
            hist = rolling_sum_history(inst["net"], win)
            if len(hist) >= 10:
                pts.append(pctile_of(hist, float(inst["net"].tail(win).sum())))
    if margin is not None and not margin.empty and "margin_balance" in margin:
        bal = margin["margin_balance"]
        if len(bal) >= 6 and bal.iloc[-6]:
            chg = (bal.iloc[-1] / bal.iloc[-6] - 1) * 100
            # 融資餘額下降視為籌碼健康
            pts.append(_clip(100 - _scale(chg, -10, 10)))
    last = d.iloc[-1]
    if pd.notna(last.get("vwap20")) and last["vwap20"]:
        pts.append(_scale((last["close"] / last["vwap20"] - 1) * 100, -6, 6))
    return float(np.mean(pts)) if pts else 50.0


def tech_structure_score(d: pd.DataFrame) -> float:
    last = d.iloc[-1]
    pts = []
    if pd.notna(last.get("bb_up")) and pd.notna(last.get("bb_low")):
        width = last["bb_up"] - last["bb_low"]
        if width:
            pts.append(_scale((last["close"] - last["bb_low"]) / width * 100, 10, 90))
    if pd.notna(last.get("bias20")):
        # 乖離過大扣分
        pts.append(_clip(100 - abs(float(last["bias20"])) * 6))
    if pd.notna(last.get("obv")) and len(d) > 20:
        o = d["obv"]
        pts.append(_scale(float(np.sign(o.iloc[-1] - o.iloc[-21])) * 40 + 50, 0, 100))
    pts.append(trend_score(d))
    return float(np.mean(pts)) if pts else 50.0


# ------------------------------------------------------------------ verdicts

def grade(score: float) -> str:
    for cut, g in ((80, "A"), (65, "B"), (50, "C"), (35, "D")):
        if score >= cut:
            return g
    return "E"


def trend_label(score: float) -> str:
    for cut, lab in ((70, "偏多"), (58, "中性偏多"), (42, "中性震盪"), (30, "中性偏空")):
        if score >= cut:
            return lab
    return "偏空"


def chip_label(score: float) -> str:
    for cut, lab in ((70, "健康偏強"), (55, "中性偏強"), (45, "中性"), (32, "偏弱回檔")):
        if score >= cut:
            return lab
    return "明顯轉弱"


def short_term_state(d: pd.DataFrame) -> str:
    b = d.iloc[-1].get("bias20")
    if pd.isna(b):
        return "資料不足"
    b = float(b)
    if b > 8:
        return "過熱拉升"
    if b > 3:
        return "多方推進"
    if b < -8:
        return "超跌反彈區"
    if b < -3:
        return "空方壓制"
    return "區間震盪"


def dealer_semantics(d: pd.DataFrame, inst: pd.DataFrame) -> dict[str, Any]:
    """Price position vs 20d VWAP crossed with 5-day institutional net."""
    last = d.iloc[-1]
    vw = last.get("vwap20")
    rel = ((last["close"] / vw - 1) * 100) if (pd.notna(vw) and vw) else 0.0
    net5 = float(inst["net"].tail(5).sum()) if (inst is not None and not inst.empty) else 0.0

    high, low = rel >= 2.0, rel <= -2.0
    buy, sell = net5 >= 5_000, net5 <= -5_000

    if high and sell:
        label, tone = "高檔法人賣超", "bear"
    elif high and buy:
        label, tone = "高檔法人續買", "bull"
    elif low and buy:
        label, tone = "低檔法人承接", "bull"
    elif low and sell:
        label, tone = "低檔法人棄守", "bear"
    elif buy:
        label, tone = "盤整法人偏買", "bull"
    elif sell:
        label, tone = "盤整法人偏賣", "bear"
    else:
        label, tone = "法人動作中性", "neutral"

    rsi_v = _f(last.get("rsi14"), 0)
    rsi_txt = "--" if rsi_v is None else f"{rsi_v:.0f}"
    note = (
        f"近 5 日三大法人合計 {net5:,.0f} 張、收盤相對 20 日 VWAP "
        f"{rel:+.1f}%、RSI {rsi_txt}，規則判讀為「{label}」。"
    )
    return {"label": label, "tone": tone, "rel_vwap_pct": _f(rel), "net5": _f(net5, 0), "note": note}


def short_term_risk(d: pd.DataFrame, inst: pd.DataFrame, margin: pd.DataFrame) -> dict[str, Any]:
    last = d.iloc[-1]
    items: list[dict[str, Any]] = []

    net1 = float(inst["net"].iloc[-1]) if (inst is not None and not inst.empty) else 0.0
    items.append({"name": "主力賣出異常", "value": round(_scale(-net1, -20_000, 20_000))})

    turn = 0.0
    if pd.notna(last.get("vol_ma20")) and last["vol_ma20"]:
        turn = float(last["volume"] / last["vol_ma20"])
    items.append({"name": "籌碼換手率", "value": round(_scale(turn, 0.4, 2.5))})

    ratio = None
    if margin is not None and not margin.empty and {"margin_balance", "short_balance"} <= set(margin.columns):
        mb = float(margin["margin_balance"].iloc[-1])
        sb = float(margin["short_balance"].iloc[-1])
        ratio = (sb / mb * 100) if mb else None
    items.append({"name": "券資比", "value": round(_clip(ratio * 3)) if ratio is not None else None})

    atr_p = float(last["atr_pct"]) if pd.notna(last.get("atr_pct")) else 0.0
    items.append({"name": "隔日回檔風險", "value": round(_scale(atr_p, 1.0, 6.0))})

    intraday = float((last["high"] - last["low"]) / last["close"] * 100) if last["close"] else 0.0
    items.append({"name": "日內波動率", "value": round(_scale(intraday, 0.8, 7.0))})

    for i in items:
        if i["value"] is not None:
            i["value"] = int(i["value"])
    vals = [i["value"] for i in items if i["value"] is not None]
    index = int(round(float(np.mean(vals)))) if vals else 50
    level = "高" if index >= 65 else ("中" if index >= 40 else "低")
    return {"items": items, "index": index, "level": level}


def price_zones(d: pd.DataFrame) -> dict[str, Any]:
    """Support / resistance from recent swing highs-lows and Bollinger band."""
    tail = d.tail(60)
    last = d.iloc[-1]
    return {
        "resistance": _f(max(float(tail["high"].max()), float(last.get("bb_up") or 0))),
        "support": _f(min(float(tail["low"].min()), float(last.get("bb_low") or 1e18))),
        "vwap20": _f(last.get("vwap20")),
        "high60": _f(float(tail["high"].max())),
        "low60": _f(float(tail["low"].min())),
    }


def volume_profile(d: pd.DataFrame, bins: int = 24) -> list[dict[str, Any]]:
    """Traded-volume distribution by price bucket over the visible window."""
    tail = d.tail(120)
    if tail.empty:
        return []
    typical = (tail["high"] + tail["low"] + tail["close"]) / 3
    lo, hi = float(typical.min()), float(typical.max())
    if hi <= lo:
        return []
    edges = np.linspace(lo, hi, bins + 1)
    idx = np.clip(np.digitize(typical, edges) - 1, 0, bins - 1)
    out = []
    for b in range(bins):
        mask = idx == b
        vol = float(tail["volume"][mask].sum())
        out.append({
            "price": _f((edges[b] + edges[b + 1]) / 2),
            "volume": _f(vol, 0),
        })
    return out
