"""朱家泓技術分析法（規則式整理）。

依朱家泓公開著作中的技術分析架構整理：
  四大金剛＝波浪型態、均線、K 線、成交量；MACD／KD 為輔助。
  轉折波以 5 日均線切分：收盤跌破 MA5 確認前一段的「頭」，站回 MA5 確認「底」。
  多頭＝頭頭高、底底高；空頭＝頭頭低、底底低；其餘視為盤整。
  多方進場：回後買上漲、盤整突破；空方進場：彈後空下跌、盤整跌破。

這裡是把書中方法寫成可重複檢查的規則，**不是朱家泓本人的意見或推薦**，
也不構成投資建議。
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .analysis import _f

ATTACK_VOL = 1.3       # 攻擊量：大於前一日（或 5 日均量）1.3 倍
BODY_PCT = 2.0         # 實體長紅／長黑門檻 %
BIAS_WARN = 15.0       # 與月線乖離超過 15% 視為過熱
BOX_RANGE = 0.15       # 盤整區間：20 日高低差 15% 以內
BOX_DAYS = 20


def turning_points(d: pd.DataFrame) -> list[dict[str, Any]]:
    """以 MA5 切分轉折波，回傳依時間排序的頭／底。"""
    close, high, low, ma5 = (d[c].values for c in ("close", "high", "low", "ma5"))
    pivots: list[dict[str, Any]] = []
    state = None
    start = 0
    for i in range(len(d)):
        if np.isnan(ma5[i]):
            continue
        above = bool(close[i] >= ma5[i])
        if state is None:
            state, start = above, i
            continue
        if above != state:
            if state:      # 原本在 MA5 之上，今日跌破 → 確認一個頭
                j = start + int(np.argmax(high[start:i]))
                pivots.append({"idx": j, "type": "H", "price": float(high[j]), "confirm": i})
            else:          # 原本在 MA5 之下，今日站回 → 確認一個底
                j = start + int(np.argmin(low[start:i]))
                pivots.append({"idx": j, "type": "L", "price": float(low[j]), "confirm": i})
            state, start = above, i
    return pivots


def _trend_at(pivots: list[dict], i: int) -> tuple[str, dict[str, Any]]:
    hs = [p for p in pivots if p["type"] == "H" and p["confirm"] <= i]
    ls = [p for p in pivots if p["type"] == "L" and p["confirm"] <= i]
    if len(hs) < 2 or len(ls) < 2:
        return "盤整", {}
    h1, h2, l1, l2 = hs[-2], hs[-1], ls[-2], ls[-1]
    hh, hl = h2["price"] > h1["price"], l2["price"] > l1["price"]
    lh, ll = h2["price"] < h1["price"], l2["price"] < l1["price"]
    info = {"h_prev": h1["price"], "h_last": h2["price"], "l_prev": l1["price"], "l_last": l2["price"]}
    if hh and hl:
        return "多頭", info
    if lh and ll:
        return "空頭", info
    return "盤整", info


def _signals(d: pd.DataFrame, pivots: list[dict]) -> list[dict[str, Any]]:
    o, h, l, c, v = (d[k].values for k in ("open", "high", "low", "close", "volume"))
    ma20 = d["ma20"].values
    out: list[dict[str, Any]] = []
    confirm_l = {p["confirm"] for p in pivots if p["type"] == "L"}
    confirm_h = {p["confirm"] for p in pivots if p["type"] == "H"}

    for i in range(max(BOX_DAYS + 5, 25), len(d)):
        if np.isnan(ma20[i]) or np.isnan(ma20[i - 3]):
            continue
        trend, _ = _trend_at(pivots, i)
        red, black = c[i] > o[i], c[i] < o[i]
        body = abs(c[i] - o[i]) / o[i] * 100 if o[i] else 0.0
        vol5 = float(np.mean(v[i - 5:i])) if i >= 5 else v[i]
        attack = v[i] >= ATTACK_VOL * v[i - 1] or v[i] >= ATTACK_VOL * vol5
        ma20_up, ma20_dn = ma20[i] > ma20[i - 3], ma20[i] < ma20[i - 3]
        box_hi, box_lo = float(np.max(h[i - BOX_DAYS:i])), float(np.min(l[i - BOX_DAYS:i]))
        in_box = box_lo > 0 and (box_hi - box_lo) / box_lo <= BOX_RANGE

        kind = side = None
        if (trend == "多頭" and (i in confirm_l or (i - 1) in confirm_l) and red
                and c[i] > h[i - 1] and c[i] > ma20[i] and ma20_up):
            kind, side = "回後買上漲", "long"
        elif in_box and red and body >= BODY_PCT and c[i] > box_hi and attack:
            kind, side = "盤整突破", "long"
        elif (trend == "空頭" and (i in confirm_h or (i - 1) in confirm_h) and black
                and c[i] < l[i - 1] and c[i] < ma20[i] and ma20_dn):
            kind, side = "彈後空下跌", "short"
        elif in_box and black and body >= BODY_PCT and c[i] < box_lo and attack:
            kind, side = "盤整跌破", "short"
        if not kind:
            continue
        if out and out[-1]["idx"] >= i - 2 and out[-1]["side"] == side:
            continue          # 連續幾天重複觸發只留第一次

        def fwd(n: int) -> float | None:
            return float((c[i + n] / c[i] - 1) * 100) if i + n < len(d) else None

        out.append({
            "idx": i, "date": str(pd.Timestamp(d["date"].iloc[i]).date()),
            "type": kind, "side": side, "price": _f(c[i]),
            "stop": _f(l[i] if side == "long" else h[i]),
            "attack_volume": bool(attack),
            "ret5": _f(fwd(5)), "ret10": _f(fwd(10)),
        })
    return out


def _side_stats(signals: list[dict], side: str) -> dict[str, Any]:
    rows = [s for s in signals if s["side"] == side and s["ret5"] is not None]
    if not rows:
        return {"count": 0}
    sign = 1 if side == "long" else -1
    r5 = [s["ret5"] * sign for s in rows]
    r10 = [s["ret10"] * sign for s in rows if s["ret10"] is not None]
    return {
        "count": len(rows),
        "hit5": _f(float(np.mean([x > 0 for x in r5]) * 100), 0),
        "avg5": _f(float(np.mean(r5))),
        "hit10": _f(float(np.mean([x > 0 for x in r10]) * 100), 0) if r10 else None,
        "avg10": _f(float(np.mean(r10))) if r10 else None,
    }


def analyze(d: pd.DataFrame, bars: int = 120) -> dict[str, Any]:
    """d 需為 indicators.enrich() 之後的日線。"""
    if len(d) < 60:
        return {"available": False, "error": "資料不足 60 根，無法判斷波浪型態"}

    pivots = turning_points(d)
    n = len(d) - 1
    last, prev = d.iloc[-1], d.iloc[-2]
    trend, tinfo = _trend_at(pivots, n)
    signals = _signals(d, pivots)

    close, open_ = float(last["close"]), float(last["open"])
    ma5, ma10, ma20 = float(last["ma5"]), float(last["ma10"]), float(last["ma20"])
    ma20_prev = float(d["ma20"].iloc[-4])
    ma5_prev, ma10_prev = float(d["ma5"].iloc[-2]), float(d["ma10"].iloc[-2])
    body = (close - open_) / open_ * 100 if open_ else 0.0
    vol, vol_prev = float(last["volume"]), float(prev["volume"])
    vol5 = float(d["volume"].iloc[-6:-1].mean())
    bias20 = (close / ma20 - 1) * 100 if ma20 else 0.0

    # ------------------------------------------------------------ 四大金剛
    def tone(bull: bool, bear: bool) -> str:
        return "bull" if bull else "bear" if bear else "neutral"

    wave_pts = []
    if tinfo:
        wave_pts = [
            f"最近兩個頭：{tinfo['h_prev']:,.2f} → {tinfo['h_last']:,.2f}"
            f"（{'頭頭高' if tinfo['h_last'] > tinfo['h_prev'] else '頭頭低'}）",
            f"最近兩個底：{tinfo['l_prev']:,.2f} → {tinfo['l_last']:,.2f}"
            f"（{'底底高' if tinfo['l_last'] > tinfo['l_prev'] else '底底低'}）",
        ]
    wave = {"name": "波浪型態", "tone": tone(trend == "多頭", trend == "空頭"),
            "title": {"多頭": "多頭架構（頭頭高、底底高）", "空頭": "空頭架構（頭頭低、底底低）",
                      "盤整": "盤整（頭底方向不一致）"}[trend],
            "points": wave_pts or ["轉折波數量不足，暫視為盤整"]}

    bull_align, bear_align = ma5 > ma10 > ma20, ma5 < ma10 < ma20
    ma20_up, ma20_dn = ma20 > ma20_prev, ma20 < ma20_prev
    ma = {"name": "均線", "tone": tone(bull_align and ma20_up, bear_align and ma20_dn),
          "title": ("三線多頭排列" if bull_align else "三線空頭排列" if bear_align else "均線糾結／排列不一"),
          "points": [
              f"MA5 {ma5:,.2f}（{'上揚' if ma5 > ma5_prev else '下彎'}）",
              f"MA10 {ma10:,.2f}（{'上揚' if ma10 > ma10_prev else '下彎'}）",
              f"MA20 {ma20:,.2f}（{'上揚' if ma20_up else '下彎' if ma20_dn else '走平'}）",
              f"收盤在月線{'之上' if close > ma20 else '之下'}，乖離 {bias20:+.2f}%",
          ]}

    over_prev_high = close > float(prev["high"])
    under_prev_low = close < float(prev["low"])
    k_title = ("長紅K" if body >= BODY_PCT else "長黑K" if body <= -BODY_PCT
               else "小紅K" if body > 0 else "小黑K" if body < 0 else "十字K")
    kbar = {"name": "K 線", "tone": tone(body >= BODY_PCT and over_prev_high, body <= -BODY_PCT and under_prev_low),
            "title": f"{k_title}（實體 {body:+.2f}%）",
            "points": [
                f"收盤{'突破' if over_prev_high else '未過'}前一日高點 {float(prev['high']):,.2f}",
                f"收盤{'跌破' if under_prev_low else '未破'}前一日低點 {float(prev['low']):,.2f}",
                f"收盤在 MA5 {'之上' if close >= ma5 else '之下'}",
            ]}

    attack = vol >= ATTACK_VOL * vol_prev or vol >= ATTACK_VOL * vol5
    volume = {"name": "成交量", "tone": tone(attack and body > 0, attack and body < 0),
              "title": ("出現攻擊量" if attack and body > 0 else "下跌出量" if attack else "量能普通"),
              "points": [
                  f"今日 {vol:,.0f} 張，為前一日的 {vol / vol_prev:.2f} 倍" if vol_prev else "無前日量",
                  f"為 5 日均量的 {vol / vol5:.2f} 倍" if vol5 else "無均量",
                  f"攻擊量門檻：{ATTACK_VOL} 倍",
              ]}

    macd_h, k_v, d_v = float(last["macd_hist"]), float(last["kd_k"]), float(last["kd_d"])
    aux = [
        {"name": "MACD", "tone": tone(macd_h > 0, macd_h < 0),
         "text": f"柱狀體 {macd_h:+.2f}（{'多方' if macd_h > 0 else '空方'}）"},
        {"name": "KD", "tone": tone(k_v > d_v, k_v < d_v),
         "text": f"K {k_v:.1f} / D {d_v:.1f}（{'K 在 D 之上' if k_v > d_v else 'K 在 D 之下'}）"},
    ]

    # ------------------------------------------------------------ 進場檢查表
    long_checks = [
        ("波浪為多頭架構（頭頭高、底底高）", trend == "多頭"),
        ("MA5 > MA10 > MA20 多頭排列", bull_align),
        ("月線（MA20）上揚", ma20_up),
        ("收盤站在月線之上", close > ma20),
        (f"紅K實體 ≥ {BODY_PCT:.0f}% 且收盤過前一日高點", body >= BODY_PCT and over_prev_high),
        (f"成交量 ≥ {ATTACK_VOL} 倍（攻擊量）", attack and body > 0),
    ]
    short_checks = [
        ("波浪為空頭架構（頭頭低、底底低）", trend == "空頭"),
        ("MA5 < MA10 < MA20 空頭排列", bear_align),
        ("月線（MA20）下彎", ma20_dn),
        ("收盤在月線之下", close < ma20),
        (f"黑K實體 ≥ {BODY_PCT:.0f}% 且收盤破前一日低點", body <= -BODY_PCT and under_prev_low),
        (f"下跌成交量 ≥ {ATTACK_VOL} 倍", attack and body < 0),
    ]
    ls, ss = sum(ok for _, ok in long_checks), sum(ok for _, ok in short_checks)
    today_sig = signals[-1] if signals and signals[-1]["idx"] == n else None

    if today_sig and today_sig["side"] == "long":
        side, label = "long", f"今日出現多方進場訊號：{today_sig['type']}"
    elif today_sig and today_sig["side"] == "short":
        side, label = "short", f"今日出現空方進場訊號：{today_sig['type']}"
    elif trend == "多頭" and ls >= 4:
        side, label = "long_wait", "多頭架構成立，等回檔後再上漲的進場點"
    elif trend == "空頭" and ss >= 4:
        side, label = "short_wait", "空頭架構成立，等反彈後再下跌的進場點"
    elif trend == "盤整":
        side, label = "wait", "盤整格局，等待帶量突破或跌破區間"
    else:
        side, label = "wait", "條件不足，觀望"

    cautions = []
    if bias20 >= BIAS_WARN:
        cautions.append(f"與月線正乖離 {bias20:.1f}% 已超過 {BIAS_WARN:.0f}%，屬過熱區，不宜追高")
    if bias20 <= -BIAS_WARN:
        cautions.append(f"與月線負乖離 {bias20:.1f}% 已超過 {BIAS_WARN:.0f}%，屬超跌區，不宜追空")
    if trend == "多頭" and close < ma20:
        cautions.append("多頭架構但收盤已跌破月線，架構可能轉弱")
    if trend == "空頭" and close > ma20:
        cautions.append("空頭架構但收盤已站上月線，留意是否打底")

    # ------------------------------------------------------------ 操作計畫
    box_hi, box_lo = float(d["high"].iloc[-BOX_DAYS - 1:-1].max()), float(d["low"].iloc[-BOX_DAYS - 1:-1].min())
    plan = {
        "close": _f(close), "ma5": _f(ma5), "ma10": _f(ma10), "ma20": _f(ma20),
        "bias20": _f(bias20),
        "long_stop": _f(float(last["low"])),
        "long_stop_pct": _f((float(last["low"]) / close - 1) * 100),
        "short_stop": _f(float(last["high"])),
        "short_stop_pct": _f((float(last["high"]) / close - 1) * 100),
        "box_high": _f(box_hi), "box_low": _f(box_lo),
        "last_low_pivot": _f(tinfo.get("l_last")) if tinfo else None,
        "last_high_pivot": _f(tinfo.get("h_last")) if tinfo else None,
        "rules": [
            "停損：做多以進場當日 K 線最低點為停損，收盤跌破即出場；做空以進場 K 線最高點為停損。",
            "短線停利：獲利後收盤跌破 MA5 出場（做空為站上 MA5）。",
            "波段停利：收盤跌破 MA10 減碼、跌破 MA20 全數出場。",
            f"與月線乖離超過 {BIAS_WARN:.0f}% 時，出現長黑或跌破 MA5 即先獲利了結。",
            "多頭架構被破壞（跌破前一個底）時，不論損益一律出場。",
        ],
    }

    # ------------------------------------------------------------ 圖表資料
    t = d.tail(bars)
    offset = len(d) - len(t)
    dates = [str(pd.Timestamp(x).date()) for x in t["date"]]
    zig = [None] * len(t)
    vis_pivots = []
    for p in pivots:
        j = p["idx"] - offset
        if 0 <= j < len(t):
            zig[j] = _f(p["price"])
            vis_pivots.append({"i": j, "date": dates[j], "type": p["type"], "price": _f(p["price"])})
    vis_signals = [dict(s, i=s["idx"] - offset) for s in signals if s["idx"] >= offset]

    def col(name: str) -> list:
        return [_f(x, 4) for x in t[name]]

    return {
        "available": True,
        "trend": trend,
        "pillars": [wave, ma, kbar, volume],
        "aux": aux,
        "verdict": {"side": side, "label": label, "long_score": int(ls), "short_score": int(ss),
                    "total": len(long_checks), "cautions": cautions},
        "long_checks": [{"text": tx, "ok": bool(ok)} for tx, ok in long_checks],
        "short_checks": [{"text": tx, "ok": bool(ok)} for tx, ok in short_checks],
        "plan": plan,
        "signals": [{k: v for k, v in s.items() if k != "idx"} for s in signals[::-1][:20]],
        "stats": {"long": _side_stats(signals, "long"), "short": _side_stats(signals, "short"),
                  "span_bars": int(len(d))},
        "series": {
            "dates": dates,
            "ohlc": [[_f(a), _f(b), _f(c2), _f(e)] for a, b, c2, e in
                     zip(t["open"], t["close"], t["low"], t["high"])],
            "volume": [_f(x, 0) for x in t["volume"]],
            "ret": col("ret"),
            "ma5": col("ma5"), "ma10": col("ma10"), "ma20": col("ma20"),
            "zigzag": zig, "pivots": vis_pivots, "signals": vis_signals,
        },
        "disclaimer": "本頁依朱家泓公開著作中的技術分析方法整理為規則式檢查，"
                      "並非朱家泓本人的意見或推薦，不構成投資建議。歷史訊號統計不代表未來表現。",
    }
