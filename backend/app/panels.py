"""Per-panel computations for the dashboard.

Everything here is rule-based arithmetic over price / chip data.
No panel below is a prediction, a probability of profit, or advice.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .analysis import _clip, _f, _scale, pctile_of, rolling_sum_history


# --------------------------------------------------------------- 多空能量條

def energy_bar(d: pd.DataFrame, window: int = 20) -> dict[str, Any]:
    """紅K量 vs 黑K量：近 N 日多空成交量分配。"""
    t = d.tail(window)
    bull = float(t.loc[t["close"] >= t["open"], "volume"].sum())
    bear = float(t.loc[t["close"] < t["open"], "volume"].sum())
    total = bull + bear
    if total <= 0:
        return {"bull": 50, "bear": 50, "ratio": 1.0, "label": "1.00 倍多", "window": window}
    bull_pct = bull / total * 100
    ratio = (bull / bear) if bear else float("inf")
    if not math.isfinite(ratio):
        label = "全為紅K量"
    elif ratio >= 1:
        label = f"{ratio:.2f} 倍多"
    else:
        label = f"{ratio:.2f} 倍空"
    return {
        "bull": int(round(bull_pct)),
        "bear": int(round(100 - bull_pct)),
        "ratio": _f(ratio) if math.isfinite(ratio) else None,
        "label": label,
        "window": window,
    }


# ------------------------------------------------------- 健康度綜合評估表

def health_dials(chip: float, tech: float, momentum: float, volatility: float) -> list[dict]:
    return [
        {"name": "籌碼健康度", "value": int(round(chip)), "tone": "chip"},
        {"name": "技術結構度", "value": int(round(tech)), "tone": "tech"},
        {"name": "資金動能強弱", "value": int(round(momentum)), "tone": "momentum"},
        {"name": "波動風險度", "value": int(round(100 - volatility)), "tone": "risk"},
    ]


# ------------------------------------------------------- AI 主力動態信號燈

def _light(score: float, labels: tuple[str, str, str]) -> dict[str, Any]:
    if score >= 60:
        return {"color": "green", "label": labels[0]}
    if score >= 40:
        return {"color": "yellow", "label": labels[1]}
    return {"color": "red", "label": labels[2]}


def signal_lights(dims: dict[str, float], risk_index: float) -> list[dict]:
    return [
        dict(name="趨勢", **_light(dims["趨勢"], ("偏多偏強", "中性整理", "偏空偏弱"))),
        dict(name="籌碼", **_light(dims["籌碼"], ("籌碼穩定", "偏弱回檔", "籌碼鬆動"))),
        dict(name="動能", **_light(dims["動能"], ("動能偏強", "動能平淡", "動能轉弱"))),
        dict(name="風險", **_light(100 - risk_index, ("風險可控", "風險中等", "風險偏高"))),
    ]


# --------------------------------------------------------- 個股情緒評分

def sentiment(d: pd.DataFrame, inst: pd.DataFrame, margin: pd.DataFrame,
              inst_score: float) -> dict[str, Any]:
    """法人 / 主力 / 散戶三種情緒，全部是規則式推導，不是問卷或輿情。"""
    last = d.iloc[-1]

    # 主力情緒：法人近 5 日淨額（以個股自身分布排名）× 價格相對 20 日均價
    rel = 0.0
    if pd.notna(last.get("vwap20")) and last["vwap20"]:
        rel = float((last["close"] / last["vwap20"] - 1) * 100)
    net_pct = 50.0
    if inst is not None and not inst.empty:
        hist = rolling_sum_history(inst["net"], 5)
        if len(hist) >= 10:
            net_pct = pctile_of(hist, float(inst["net"].tail(5).sum()))
    dealer = net_pct * 0.6 + _scale(rel, -6, 6) * 0.4

    # 散戶情緒：融資餘額 5 日變化，同樣以個股自身分布排名
    retail = None
    if margin is not None and not margin.empty and "margin_balance" in margin:
        bal = margin["margin_balance"].replace(0, np.nan)
        chg_hist = (bal / bal.shift(5) - 1).dropna() * 100
        if len(chg_hist) >= 10:
            retail = pctile_of(chg_hist, float(chg_hist.iloc[-1]))
    if retail is None:                       # 沒有融資資料時改用量能與漲跌推估
        volr = 1.0
        if pd.notna(last.get("vol_ma20")) and last["vol_ma20"]:
            volr = float(last["volume"] / last["vol_ma20"])
        ret5 = float((d["close"].iloc[-1] / d["close"].iloc[-6] - 1) * 100) if len(d) > 5 else 0.0
        retail = _scale(volr, 0.5, 2.0) * 0.5 + _scale(ret5, -6, 6) * 0.5

    return {
        "法人情緒": int(round(inst_score)),
        "主力情緒": int(round(_clip(dealer))),
        "散戶情緒": int(round(_clip(retail))),
        "note": "三者皆以個股自身歷史分布排名換算（50% 代表與平時相當）。"
                "法人情緒取自三大法人淨買賣超；主力情緒由法人動向與價格相對均價推導；"
                "散戶情緒以融資餘額變化為代理指標。皆為規則式換算，非輿情調查。",
    }


# ----------------------------------------------------------- AI 信心維度

def confidence(dims: dict[str, float], datasets_ok: int, datasets_total: int,
               d: pd.DataFrame, hit_rate: float | None) -> dict[str, Any]:
    completeness = datasets_ok / datasets_total * 100 if datasets_total else 0.0

    # 訊號穩定度：近 10 日各指標方向是否一致（翻來覆去＝不穩）
    stability = 50.0
    if len(d) > 12:
        sig = np.sign(d["close"].tail(10).values - d["ma20"].tail(10).values)
        flips = int((np.diff(sig) != 0).sum())
        stability = _clip(100 - flips * 18)

    # 策略適用度：ADX 高＝有趨勢，規則式趨勢判斷比較適用
    adx = float(d["adx"].iloc[-1]) if "adx" in d and pd.notna(d["adx"].iloc[-1]) else 20.0
    fitness = _scale(adx, 12, 42)

    parts = [completeness, stability, fitness]
    if hit_rate is not None:
        parts.append(_clip(hit_rate))
    overall = float(np.mean(parts))

    items = [
        {"name": "區間回測命中率", "value": int(round(hit_rate)) if hit_rate is not None else None},
        {"name": "資料完整度", "value": int(round(completeness))},
        {"name": "訊號穩定度", "value": int(round(stability))},
        {"name": "策略適用度", "value": int(round(fitness))},
    ]
    return {"confidence": int(round(overall)), "items": items}


# --------------------------------------------------------- 籌碼異動摘要

def chip_flow(inst_wide: pd.DataFrame, margin: pd.DataFrame,
              labels: dict[str, str]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    spark: list[float] = []
    if inst_wide is not None and not inst_wide.empty:
        last = inst_wide.iloc[-1]
        for col in inst_wide.columns:
            if col == "date":
                continue
            rows.append({"name": labels.get(col, col), "value": _f(last[col], 0)})
        net = inst_wide.drop(columns=["date"]).sum(axis=1)
        spark = [_f(v, 0) for v in net.tail(20).cumsum()]

    margin_rows: list[dict[str, Any]] = []
    if margin is not None and not margin.empty:
        for key, name in (("margin_balance", "融資餘額"), ("short_balance", "融券餘額")):
            if key in margin and len(margin[key]) > 1:
                chg = float(margin[key].iloc[-1] - margin[key].iloc[-2])
                margin_rows.append({"name": name, "value": _f(margin[key].iloc[-1], 0),
                                    "change": _f(chg, 0)})

    return {"institutional": rows, "margin": margin_rows, "spark": spark}


# ----------------------------------------------------------- 買賣力分布圖

def buy_sell_power(d: pd.DataFrame, inst_raw: pd.DataFrame, window: int = 20) -> dict[str, Any]:
    """法人 vs 非法人的買進／賣出占比（以近 N 日成交量為分母）。"""
    vol = float(d["volume"].tail(window).sum())
    if inst_raw is None or inst_raw.empty or vol <= 0:
        return {"available": False}
    tail = inst_raw[inst_raw["date"] >= d["date"].iloc[-window]]
    buy = float(tail["buy"].sum())
    sell = float(tail["sell"].sum())
    inst_buy = _clip(buy / vol * 100)
    inst_sell = _clip(sell / vol * 100)
    return {
        "available": True,
        "window": window,
        "items": [
            {"name": "法人買進占比", "value": int(round(inst_buy))},
            {"name": "非法人買進占比", "value": int(round(100 - inst_buy))},
            {"name": "法人賣出占比", "value": int(round(inst_sell))},
            {"name": "非法人賣出占比", "value": int(round(100 - inst_sell))},
        ],
        "note": f"以近 {window} 日法人買賣張數除以同期總成交量計算。",
    }


# ----------------------------------------------------------- 多空強度分布

def strength_split(dims: dict[str, float], overall: float) -> dict[str, Any]:
    bull = _clip(dims["趨勢"] * 0.5 + dims["動能"] * 0.5)
    level = 1 if overall >= 75 else 2 if overall >= 60 else 3 if overall >= 45 else 4 if overall >= 30 else 5
    return {
        "items": [
            {"name": "多方強度", "value": int(round(bull))},
            {"name": "空方強度", "value": int(round(100 - bull))},
            {"name": "量能強度", "value": int(round(dims["流動性"]))},
        ],
        "level": level,
        "note": f"1 級最強 ～ 5 級最弱，依綜合評分 {int(round(overall))} 分換算。",
    }


# --------------------------------------------------------- AI 籌碼熱區圖

def chip_heat_zones(profile: list[dict], close: float) -> dict[str, Any]:
    """把量價分布切成壓力／支撐／價平／大量／密集幾個區塊，回傳各自的量佔比。"""
    if not profile or not close:
        return {"available": False}
    vols = np.array([p["volume"] or 0 for p in profile], dtype=float)
    prices = np.array([p["price"] or 0 for p in profile], dtype=float)
    total = vols.sum()
    if total <= 0:
        return {"available": False}

    above = vols[prices > close * 1.02].sum() / total * 100
    below = vols[prices < close * 0.98].sum() / total * 100
    atpar = vols[(prices >= close * 0.98) & (prices <= close * 1.02)].sum() / total * 100
    heavy = vols.max() / total * 100
    # 密集成交區：連續 3 格合計量最大的區段
    dense = 0.0
    if len(vols) >= 3:
        windows = np.convolve(vols, np.ones(3), mode="valid")
        dense = windows.max() / total * 100
        dense_idx = int(windows.argmax())
        dense_range = [_f(prices[dense_idx]), _f(prices[dense_idx + 2])]
    else:
        dense_range = None

    return {
        "available": True,
        "items": [
            {"name": "壓力區", "value": int(round(above))},
            {"name": "大量成交區", "value": int(round(heavy))},
            {"name": "密集成交區", "value": int(round(dense))},
            {"name": "價平區", "value": int(round(atpar))},
            {"name": "支撐區", "value": int(round(below))},
        ],
        "dense_range": dense_range,
        "note": "以近 120 日量價分布計算，各項獨立取佔比，合計不為 100%。",
    }


# ------------------------------------------------------------- 風險雷達圖

def risk_radar(dims: dict[str, float], risk_index: float) -> dict[str, Any]:
    chips = _clip(100 - dims["籌碼"])
    vol = _clip(100 - dims["波動"])
    trend = _clip(100 - dims["趨勢"])
    idx = float(np.mean([chips, vol, trend, risk_index]))
    level = "高" if idx >= 65 else "中高" if idx >= 52 else "中" if idx >= 38 else "低"
    return {
        "axes": [
            {"name": "籌碼風險", "value": int(round(chips))},
            {"name": "波動風險", "value": int(round(vol))},
            {"name": "趨勢風險", "value": int(round(trend))},
        ],
        "index": int(round(idx)),
        "level": level,
    }


# ------------------------------------------------- 累積型情境路徑圖（常態模型）

def forecast_paths(d: pd.DataFrame, lookback: int = 120) -> dict[str, Any]:
    """以近 N 日報酬的常態假設推算未來價格區間。

    這是**歷史報酬的常態假設情境**，不是預測，也不保證任何結果。
    """
    close = d["close"]
    rets = np.log(close / close.shift(1)).dropna().tail(lookback)
    if len(rets) < 20:
        return {"available": False}
    mu, sd = float(rets.mean()), float(rets.std(ddof=1))
    if sd <= 0:
        return {"available": False}
    spot = float(close.iloc[-1])

    from statistics import NormalDist
    nd = NormalDist()
    horizons = [1, 3, 5, 10]
    pcts = [10, 25, 50, 75, 90]
    bands: dict[str, list[float]] = {f"p{p}": [] for p in pcts}
    for h in horizons:
        m, s = mu * h, sd * math.sqrt(h)
        for p in pcts:
            z = nd.inv_cdf(p / 100)
            bands[f"p{p}"].append(round(spot * math.exp(m + z * s), 2))

    h = 10
    m, s = mu * h, sd * math.sqrt(h)
    thr = math.log(1.02)
    p_up = 1 - nd.cdf((thr - m) / s)
    p_down = nd.cdf((-thr - m) / s)
    p_flat = max(0.0, 1 - p_up - p_down)
    p_below = nd.cdf((0 - m) / s)

    return {
        "available": True,
        "horizons": ["今日"] + [f"{x} 日後" for x in horizons],
        "spot": _f(spot),
        "bands": {k: [spot] + v for k, v in bands.items()},
        "prob_up": int(round(p_up * 100)),
        "prob_flat": int(round(p_flat * 100)),
        "prob_down": int(round(p_down * 100)),
        "direction": "空頭" if p_below >= 0.5 else "多頭",
        "direction_pct": int(round(max(p_below, 1 - p_below) * 100)),
        "annual_drift": _f(mu * 252 * 100, 1),
        "annual_vol": _f(sd * math.sqrt(252) * 100, 1),
        "note": "以近 120 日報酬的常態分布假設推算的情境區間（±2% 為震盪門檻），"
                "非預測、非保證，實際走勢可能完全不同。",
    }


# -------------------------------------------------------------- 隔日沖風險

def overnight_risk(d: pd.DataFrame) -> int:
    last = d.iloc[-1]
    parts = []
    if last["close"]:
        parts.append(_scale(float((last["high"] - last["low"]) / last["close"] * 100), 1.0, 7.0))
    if pd.notna(last.get("vol_ma20")) and last["vol_ma20"]:
        parts.append(_scale(float(last["volume"] / last["vol_ma20"]), 0.6, 2.5))
    if pd.notna(last.get("atr_pct")):
        parts.append(_scale(float(last["atr_pct"]), 1.0, 6.0))
    return int(round(float(np.mean(parts)))) if parts else 50


# ---------------------------------------------------------------- 合理價

def fair_value(close: float, per_series: pd.Series | None) -> dict[str, Any]:
    """以近 5 年本益比中位數 × 目前每股盈餘推估的參考價位。"""
    if per_series is None or per_series.empty:
        return {"available": False}
    per_now = float(per_series.iloc[-1])
    per_med = float(per_series.median())
    if per_now <= 0 or per_med <= 0:
        return {"available": False}
    eps = close / per_now
    return {
        "available": True,
        "fair": _f(eps * per_med),
        "eps_ttm": _f(eps),
        "per_now": _f(per_now),
        "per_median": _f(per_med),
        "note": "合理價＝近 5 年本益比中位數 × 目前推估每股盈餘，僅為評價參考點位。",
    }
