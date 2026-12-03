"""Pure technical-indicator maths on a price DataFrame (date/open/high/low/close/volume)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=max(2, n // 2)).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=max(2, n // 2)).std(ddof=0)
    return mid, mid + k * sd, mid - k * sd


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev = close.shift(1)
    return pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    return true_range(high, low, close).ewm(alpha=1 / n, adjust=False).mean()


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    sign = np.sign(close.diff().fillna(0))
    return (sign * volume).cumsum()


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    dif = ema(close, fast) - ema(close, slow)
    dea = ema(dif, signal)
    return dif, dea, (dif - dea) * 2


def kdj(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 9):
    ll = low.rolling(n, min_periods=1).min()
    hh = high.rolling(n, min_periods=1).max()
    rsv = ((close - ll) / (hh - ll).replace(0, np.nan) * 100).fillna(50)
    k = rsv.ewm(alpha=1 / 3, adjust=False).mean()
    d = k.ewm(alpha=1 / 3, adjust=False).mean()
    return k, d


def vwap(close: pd.Series, volume: pd.Series, n: int = 20) -> pd.Series:
    pv = (close * volume).rolling(n, min_periods=2).sum()
    v = volume.rolling(n, min_periods=2).sum().replace(0, np.nan)
    return pv / v


def bias(close: pd.Series, n: int = 20) -> pd.Series:
    m = sma(close, n)
    return (close - m) / m.replace(0, np.nan) * 100


def dmi(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14):
    """+DI / -DI / ADX."""
    up = high.diff()
    down = -low.diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = true_range(high, low, close)
    atr_n = tr.ewm(alpha=1 / n, adjust=False).mean().replace(0, np.nan)
    plus_di = 100 * pd.Series(plus_dm, index=high.index).ewm(alpha=1 / n, adjust=False).mean() / atr_n
    minus_di = 100 * pd.Series(minus_dm, index=high.index).ewm(alpha=1 / n, adjust=False).mean() / atr_n
    dx = (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan) * 100
    adx = dx.ewm(alpha=1 / n, adjust=False).mean()
    return plus_di.fillna(0), minus_di.fillna(0), adx.fillna(0)


def resample_ohlc(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Daily bars -> weekly ('W-FRI') or monthly ('ME') bars."""
    d = df.set_index("date")
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    cols = {k: v for k, v in agg.items() if k in d.columns}
    out = d.resample(rule).agg(cols).dropna(subset=["close"]).reset_index()
    return out


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Attach every indicator column used by the dashboard."""
    out = df.copy()
    c, h, l, v = out["close"], out["high"], out["low"], out["volume"]

    for n in (5, 10, 20, 60):
        out[f"ma{n}"] = sma(c, n)
    out["bb_mid"], out["bb_up"], out["bb_low"] = bollinger(c, 20, 2.0)
    out["rsi14"] = rsi(c, 14)
    out["atr14"] = atr(h, l, c, 14)
    out["atr_pct"] = out["atr14"] / c.replace(0, np.nan) * 100
    out["obv"] = obv(c, v)
    out["macd_dif"], out["macd_dea"], out["macd_hist"] = macd(c)
    out["kd_k"], out["kd_d"] = kdj(h, l, c)
    out["vwap20"] = vwap(c, v, 20)
    out["bias20"] = bias(c, 20)
    out["vol_ma5"] = sma(v, 5)
    out["vol_ma20"] = sma(v, 20)
    out["ret"] = c.pct_change() * 100
    out["plus_di"], out["minus_di"], out["adx"] = dmi(h, l, c)
    out["bias10"] = bias(c, 10)
    out["bias60"] = bias(c, 60)
    return out


def swing_points(close: pd.Series, order: int = 5) -> tuple[list[int], list[int]]:
    """Indices of local maxima / minima using a simple symmetric window."""
    v = close.values
    highs, lows = [], []
    for i in range(order, len(v) - order):
        window = v[i - order: i + order + 1]
        if v[i] == window.max() and (v[i] > v[i - order] or v[i] > v[i + order]):
            highs.append(i)
        if v[i] == window.min() and (v[i] < v[i - order] or v[i] < v[i + order]):
            lows.append(i)
    return highs, lows


def chart_structures(df: pd.DataFrame, lookback: int = 120) -> list[dict]:
    """Detect W 底 / M 頭 / 頭肩底 / 頭肩頂 from swing points, with a neckline test."""
    d = df.tail(lookback).reset_index(drop=True)
    if len(d) < 40:
        return []
    close = d["close"]
    highs, lows = swing_points(close, order=4)
    last_price = float(close.iloc[-1])
    out: list[dict] = []

    def pct(a: float, b: float) -> float:
        return abs(a - b) / b * 100 if b else 999.0

    # --- W 底 / M 頭：兩個相近的低點(高點)，中間夾一個反向轉折
    for pts, kind in ((lows, "W 底"), (highs, "M 頭")):
        if len(pts) < 2:
            continue
        i1, i2 = pts[-2], pts[-1]
        if i2 - i1 < 5:
            continue
        p1, p2 = float(close[i1]), float(close[i2])
        if pct(p1, p2) > 4:            # 兩腳高度要接近
            continue
        mid = close[i1:i2]
        neck = float(mid.max() if kind == "W 底" else mid.min())
        if pct(neck, p1) < 3:          # 頸線要有足夠幅度
            continue
        broken = last_price > neck if kind == "W 底" else last_price < neck
        out.append({
            "label": kind, "neckline": round(neck, 2),
            "state": "已突破頸線" if broken else "成形中",
            "broken": bool(broken),
            "side": "bull" if kind == "W 底" else "bear",
            "start": str(pd.Timestamp(d.loc[i1, "date"]).date()),
            "end": str(pd.Timestamp(d.loc[i2, "date"]).date()),
            "index_end": int(i2),
        })

    # --- 頭肩底 / 頭肩頂：三個轉折，中間那個最極端，兩肩相近
    for pts, kind in ((lows, "頭肩底"), (highs, "頭肩頂")):
        if len(pts) < 3:
            continue
        i1, i2, i3 = pts[-3], pts[-2], pts[-1]
        p1, p2, p3 = float(close[i1]), float(close[i2]), float(close[i3])
        head_ok = (p2 < p1 and p2 < p3) if kind == "頭肩底" else (p2 > p1 and p2 > p3)
        if not head_ok or pct(p1, p3) > 6:
            continue
        seg = close[i1:i3]
        neck = float(seg.max() if kind == "頭肩底" else seg.min())
        broken = last_price > neck if kind == "頭肩底" else last_price < neck
        out.append({
            "label": kind, "neckline": round(neck, 2),
            "state": "已突破頸線" if broken else "成形中",
            "broken": bool(broken),
            "side": "bull" if kind == "頭肩底" else "bear",
            "start": str(pd.Timestamp(d.loc[i1, "date"]).date()),
            "end": str(pd.Timestamp(d.loc[i3, "date"]).date()),
            "index_end": int(i3),
        })

    out.sort(key=lambda x: x["index_end"])
    return out[-3:]


def candle_patterns(df: pd.DataFrame, lookback: int = 120) -> list[dict]:
    """Rule-based detection of a few classic single/two-bar patterns.

    用 numpy 陣列逐筆比較；先前直接對 pandas Series 取值，同樣的迴圈慢十倍以上。
    """
    d = df.tail(lookback)
    o, c, h, l = (d[k].to_numpy(dtype=float) for k in ("open", "close", "high", "low"))
    dates = d["date"].dt.strftime("%Y-%m-%d").tolist()
    body = np.abs(c - o)
    rng = h - l
    out: list[dict] = []

    for i in range(1, len(d)):
        label = None
        side = "neutral"
        has_range = rng[i] > 0
        # 十字星: tiny body relative to range
        if has_range and body[i] / rng[i] < 0.1:
            label, side = "十字星", "neutral"
        # 吞噬
        prev_body = body[i - 1]
        if prev_body and body[i] > prev_body * 1.2:
            if c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] >= o[i - 1] and o[i] <= c[i - 1]:
                label, side = "多頭吞噬", "bull"
            elif c[i] < o[i] and c[i - 1] > o[i - 1] and o[i] >= c[i - 1] and c[i] <= o[i - 1]:
                label, side = "空頭吞噬", "bear"
        # 錘子 / 流星
        if label is None and has_range:
            lower = min(o[i], c[i]) - l[i]
            upper = h[i] - max(o[i], c[i])
            if lower > body[i] * 2 and upper < body[i] * 0.5:
                label, side = "錘子線", "bull"
            elif upper > body[i] * 2 and lower < body[i] * 0.5:
                label, side = "流星線", "bear"
        if label:
            out.append({"date": dates[i], "label": label, "side": side, "price": float(c[i])})
    return out[-12:][::-1]
