"""規則式策略回測。

單一標的、收盤價進出、不含手續費與滑價以外的任何假設；
回測結果是歷史統計，不代表未來績效。
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .analysis import _f

FEE = 0.001425 * 0.3 + 0.003 / 2   # 券商手續費（3 折）+ 證交稅攤分，粗估單邊成本

STRATEGIES = {
    "ma_cross": "均線黃金交叉（MA5 上穿 MA20 進場，下穿出場）",
    "rsi_reversion": "RSI 超賣反轉（RSI<30 進場，>70 出場）",
    "bb_breakout": "布林通道突破（站上上軌進場，跌破中軌出場）",
    "kd_cross": "KD 黃金交叉（K 上穿 D 且 K<50 進場，K 下穿 D 出場）",
    "trend_follow": "趨勢跟隨（收盤站上 MA60 且 ADX>20 進場，跌破 MA20 出場）",
    "chu_trend": "朱家泓戰法（三線多排＋帶量長紅過前高進場，收盤跌破 MA10 出場）",
}


def _signals(d: pd.DataFrame, name: str) -> pd.Series:
    c, ma5, ma20, ma60 = d["close"], d["ma5"], d["ma20"], d["ma60"]
    if name == "ma_cross":
        return (ma5 > ma20).astype(int)
    if name == "rsi_reversion":
        pos, holding = [], 0
        for r in d["rsi14"]:
            if holding == 0 and r < 30:
                holding = 1
            elif holding == 1 and r > 70:
                holding = 0
            pos.append(holding)
        return pd.Series(pos, index=d.index)
    if name == "bb_breakout":
        pos, holding = [], 0
        for px, up, mid in zip(c, d["bb_up"], d["bb_mid"]):
            if holding == 0 and pd.notna(up) and px > up:
                holding = 1
            elif holding == 1 and pd.notna(mid) and px < mid:
                holding = 0
            pos.append(holding)
        return pd.Series(pos, index=d.index)
    if name == "kd_cross":
        k, dd = d["kd_k"], d["kd_d"]
        pos, holding = [], 0
        prev = None
        for kv, dv in zip(k, dd):
            if prev is not None:
                if holding == 0 and prev[0] <= prev[1] and kv > dv and kv < 50:
                    holding = 1
                elif holding == 1 and prev[0] >= prev[1] and kv < dv:
                    holding = 0
            pos.append(holding)
            prev = (kv, dv)
        return pd.Series(pos, index=d.index)
    if name == "trend_follow":
        pos, holding = [], 0
        for px, m60, m20, adx in zip(c, ma60, ma20, d["adx"]):
            if holding == 0 and pd.notna(m60) and px > m60 and adx > 20:
                holding = 1
            elif holding == 1 and pd.notna(m20) and px < m20:
                holding = 0
            pos.append(holding)
        return pd.Series(pos, index=d.index)
    if name == "chu_trend":
        pos, holding = [], 0
        rows = zip(c, d["open"], ma5, d["ma10"], ma20, d["high"].shift(1),
                   d["volume"], d["volume"].shift(1))
        for px, op, m5, m10, m20, ph, v, pv in rows:
            ready = pd.notna(m20) and pd.notna(ph) and pd.notna(pv) and op
            if (holding == 0 and ready and m5 > m10 > m20 and px > op
                    and (px - op) / op >= 0.02 and px > ph and v >= 1.3 * pv):
                holding = 1
            elif holding == 1 and pd.notna(m10) and px < m10:
                holding = 0
            pos.append(holding)
        return pd.Series(pos, index=d.index)
    raise ValueError(f"未知策略：{name}")


def backtest(d: pd.DataFrame, name: str = "ma_cross") -> dict[str, Any]:
    if name not in STRATEGIES:
        raise ValueError(f"未知策略：{name}")
    df = d.dropna(subset=["ma20"]).reset_index(drop=True)
    if len(df) < 40:
        return {"available": False, "error": "資料不足以回測"}

    pos = _signals(df, name).shift(1).fillna(0)        # 訊號隔日開始持有，避免偷看
    ret = df["close"].pct_change().fillna(0)
    trades_mask = pos.diff().abs().fillna(0) > 0
    cost = trades_mask * FEE
    strat_ret = pos * ret - cost

    equity = (1 + strat_ret).cumprod()
    bench = (1 + ret).cumprod()
    peak = equity.cummax()
    dd = (equity / peak - 1) * 100

    # 逐筆交易
    trades: list[dict[str, Any]] = []
    entry_i = None
    for i in range(len(df)):
        if pos.iloc[i] == 1 and (i == 0 or pos.iloc[i - 1] == 0):
            entry_i = i
        elif entry_i is not None and pos.iloc[i] == 0 and pos.iloc[i - 1] == 1:
            pnl = (df["close"].iloc[i] / df["close"].iloc[entry_i] - 1) * 100 - FEE * 200
            trades.append({
                "entry": str(pd.Timestamp(df["date"].iloc[entry_i]).date()),
                "exit": str(pd.Timestamp(df["date"].iloc[i]).date()),
                "entry_price": _f(df["close"].iloc[entry_i]),
                "exit_price": _f(df["close"].iloc[i]),
                "pnl_pct": _f(pnl),
                "days": int(i - entry_i),
            })
            entry_i = None
    if entry_i is not None:
        pnl = (df["close"].iloc[-1] / df["close"].iloc[entry_i] - 1) * 100 - FEE * 100
        trades.append({
            "entry": str(pd.Timestamp(df["date"].iloc[entry_i]).date()),
            "exit": "持有中",
            "entry_price": _f(df["close"].iloc[entry_i]),
            "exit_price": _f(df["close"].iloc[-1]),
            "pnl_pct": _f(pnl),
            "days": int(len(df) - 1 - entry_i),
        })

    wins = [t for t in trades if (t["pnl_pct"] or 0) > 0]
    win_rate = len(wins) / len(trades) * 100 if trades else None
    total = (equity.iloc[-1] - 1) * 100
    bench_total = (bench.iloc[-1] - 1) * 100
    years = max(len(df) / 252, 0.1)
    cagr = ((equity.iloc[-1]) ** (1 / years) - 1) * 100
    vol = strat_ret.std(ddof=1) * np.sqrt(252) * 100
    sharpe = (cagr / vol) if vol else None
    exposure = float(pos.mean() * 100)

    return {
        "available": True,
        "strategy": name,
        "strategy_label": STRATEGIES[name],
        "dates": [str(pd.Timestamp(x).date()) for x in df["date"]],
        "equity": [_f(v * 100, 2) for v in equity],
        "benchmark": [_f(v * 100, 2) for v in bench],
        "drawdown": [_f(v) for v in dd],
        "stats": {
            "總報酬率": _f(total),
            "買進持有": _f(bench_total),
            "年化報酬": _f(cagr),
            "最大回檔": _f(float(dd.min())),
            "年化波動": _f(float(vol)),
            "夏普值": _f(sharpe) if sharpe is not None else None,
            "勝率": _f(win_rate) if win_rate is not None else None,
            "交易次數": len(trades),
            "持倉時間占比": _f(exposure),
        },
        "trades": trades[::-1][:30],
        "note": "單邊成本以手續費 3 折＋證交稅粗估；訊號於隔日收盤成交，不含滑價。"
                "歷史回測結果不代表未來績效。",
    }


def hit_rate(d: pd.DataFrame) -> float | None:
    """儀表板「區間回測命中率」：MA5>MA20 當下，未來 5 日上漲的歷史比例。"""
    df = d.dropna(subset=["ma5", "ma20"])
    if len(df) < 40:
        return None
    bull = df["ma5"] > df["ma20"]
    fwd = df["close"].shift(-5) / df["close"] - 1
    mask = bull & fwd.notna()
    if mask.sum() < 10:
        return None
    return float((fwd[mask] > 0).mean() * 100)
