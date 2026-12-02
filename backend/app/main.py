"""台股 AI 儀表板 — FastAPI backend.

All scores are rule-based indicators, not profit probabilities.
Data is end-of-day, not a real-time quote.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import analysis as an
from . import chu
from . import finmind as fm
from . import fundamentals as fu
from . import indicators as ind
from . import market as mk
from . import news as nw
from . import panels as pn
from . import strategy as st
from . import verdict as vd

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="台股 AI 儀表板", version="1.0.0", docs_url="/api/docs")

INST_LABELS = {
    "Foreign_Investor": "外資",
    "Foreign_Dealer_Self": "外資自營",
    "Investment_Trust": "投信",
    "Dealer_self": "自營商(自行)",
    "Dealer_Hedging": "自營商(避險)",
    "Dealer": "自營商",
}


# ------------------------------------------------------------------ loaders

async def load_prices(stock_id: str, days_back: int) -> pd.DataFrame:
    start, end = fm.date_range(days_back)
    try:
        df = await fm.fetch("TaiwanStockPrice", data_id=stock_id, start_date=start, end_date=end)
    except fm.FinMindError as exc:
        # 額度用完或 token 失效時，把真正的原因回給前端，不要只丟一個 500
        raise HTTPException(503, str(exc)) from exc
    if df.empty:
        raise HTTPException(404, f"查無 {stock_id} 的日線資料（請確認股票代號）")
    df = df.rename(columns={"max": "high", "min": "low", "Trading_Volume": "volume_shares",
                            "Trading_money": "turnover", "Trading_turnover": "deal_count"})
    df["volume"] = df["volume_shares"] / 1000.0          # 股 -> 張
    for col in ("open", "high", "low", "close", "volume", "turnover"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    if "deal_count" in df:
        df["deal_count"] = pd.to_numeric(df["deal_count"], errors="coerce")
    return df


async def load_institutional(stock_id: str, days_back: int):
    """Returns (daily net by date, per-investor breakdown, raw rows, error)."""
    start, end = fm.date_range(days_back)
    raw, err = await fm.try_fetch("TaiwanStockInstitutionalInvestorsBuySell",
                            data_id=stock_id, start_date=start, end_date=end)
    if raw.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), err
    raw["buy"] = pd.to_numeric(raw["buy"], errors="coerce").fillna(0) / 1000.0
    raw["sell"] = pd.to_numeric(raw["sell"], errors="coerce").fillna(0) / 1000.0
    raw["net"] = raw["buy"] - raw["sell"]

    wide = raw.pivot_table(index="date", columns="name", values="net",
                           aggfunc="sum").fillna(0).sort_index()
    daily = wide.sum(axis=1).rename("net").reset_index()
    return daily, wide.reset_index(), raw, err


async def load_shareholding(stock_id: str, days_back: int) -> tuple[pd.DataFrame, str | None]:
    """外資及陸資持股比率（集保 / TWSE 申報資料）。"""
    start, end = fm.date_range(days_back)
    df, err = await fm.try_fetch("TaiwanStockShareholding",
                           data_id=stock_id, start_date=start, end_date=end)
    if df.empty:
        return df, err
    df = df.rename(columns={
        "ForeignInvestmentSharesRatio": "foreign_ratio",
        "ForeignInvestmentRemainRatio": "remain_ratio",
        "ForeignInvestmentUpperLimitRatio": "limit_ratio",
        "ForeignInvestmentShares": "foreign_shares",
        "NumberOfSharesIssued": "shares_issued",
    })
    for c in ("foreign_ratio", "remain_ratio", "limit_ratio", "foreign_shares", "shares_issued"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.dropna(subset=["foreign_ratio"]).reset_index(drop=True), err


async def load_margin(stock_id: str, days_back: int) -> tuple[pd.DataFrame, str | None]:
    start, end = fm.date_range(days_back)
    df, err = await fm.try_fetch("TaiwanStockMarginPurchaseShortSale",
                           data_id=stock_id, start_date=start, end_date=end)
    if df.empty:
        return df, err
    df = df.rename(columns={"MarginPurchaseTodayBalance": "margin_balance",
                            "ShortSaleTodayBalance": "short_balance"})
    for c in ("margin_balance", "short_balance"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    return df, err


# -------------------------------------------------------------- serializers

def series_payload(d: pd.DataFrame, bars: int) -> dict[str, Any]:
    t = d.tail(bars)
    def col(name: str) -> list:
        if name not in t:
            return []
        return [an._f(v, 4) for v in t[name]]
    return {
        "dates": [str(pd.Timestamp(x).date()) for x in t["date"]],
        "ohlc": [[an._f(o), an._f(c), an._f(l), an._f(h)]  # ECharts candlestick order
                 for o, c, l, h in zip(t["open"], t["close"], t["low"], t["high"])],
        "volume": [an._f(v, 0) for v in t["volume"]],
        "ret": col("ret"),
        "ma5": col("ma5"), "ma10": col("ma10"), "ma20": col("ma20"), "ma60": col("ma60"),
        "bb_up": col("bb_up"), "bb_low": col("bb_low"),
        "rsi14": col("rsi14"), "atr_pct": col("atr_pct"),
        "macd_dif": col("macd_dif"), "macd_dea": col("macd_dea"), "macd_hist": col("macd_hist"),
        "obv": col("obv"), "kd_k": col("kd_k"), "kd_d": col("kd_d"),
        "vwap20": col("vwap20"), "bias20": col("bias20"),
    }


def quote_payload(d: pd.DataFrame) -> dict[str, Any]:
    last, prev = d.iloc[-1], (d.iloc[-2] if len(d) > 1 else d.iloc[-1])
    chg = float(last["close"] - prev["close"])
    pct = (chg / prev["close"] * 100) if prev["close"] else 0.0
    deal = last.get("deal_count")
    return {
        "close": an._f(last["close"]),
        "change": an._f(chg),
        "change_pct": an._f(pct),
        "volume": an._f(last["volume"], 0),
        "deal_count": an._f(deal, 0) if pd.notna(deal) else None,
        "open": an._f(last["open"]),
        "high": an._f(last["high"]),
        "low": an._f(last["low"]),
        "last_date": str(pd.Timestamp(last["date"]).date()),
        "bars": int(len(d)),
        "first_date": str(pd.Timestamp(d.iloc[0]["date"]).date()),
    }


# -------------------------------------------------------------------- routes

@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "time": datetime.now().isoformat(timespec="seconds"),
        "finmind_token": bool(fm.TOKEN),
        "cache_ttl": fm.CACHE_TTL,
    }


@app.post("/api/cache/clear")
async def cache_clear() -> dict[str, Any]:
    return {"cleared": fm.clear_cache()}


@app.get("/api/stock/{stock_id}")
async def stock(stock_id: str,
          days: int = Query(400, ge=90, le=1500, description="往回抓取的日曆天數"),
          bars: int = Query(260, ge=30, le=1000, description="回傳的交易日根數")) -> dict[str, Any]:
    stock_id = stock_id.strip()
    warnings: list[str] = []

    prices = await load_prices(stock_id, days)
    d = ind.enrich(prices)

    inst_daily, inst_wide, inst_raw, inst_err = await load_institutional(stock_id, days)
    if inst_err:
        warnings.append(f"法人資料：{inst_err}")
    margin, margin_err = await load_margin(stock_id, days)
    if margin_err:
        warnings.append(f"融資券資料：{margin_err}")
    shares, shares_err = await load_shareholding(stock_id, max(days, 400))
    if shares_err:
        warnings.append(f"外資持股資料：{shares_err}")

    info = await fm.stock_info(stock_id)
    if info.get("error"):
        warnings.append(f"股票基本資料：{info['error']}")

    # ---- dimension scores
    dims = {
        "趨勢": an.trend_score(d),
        "動能": an.momentum_score(d),
        "籌碼": an.chip_health_score(inst_daily, margin, d),
        "法人": an.institutional_score(inst_daily),
        "波動": an.volatility_score(d),
        "流動性": an.liquidity_score(d),
    }
    weights = {"趨勢": 0.25, "動能": 0.2, "籌碼": 0.2, "法人": 0.15, "波動": 0.1, "流動性": 0.1}
    overall = sum(dims[k] * weights[k] for k in dims)

    chip_health = dims["籌碼"]
    tech_struct = an.tech_structure_score(d)
    semantics = an.dealer_semantics(d, inst_daily)
    risk = an.short_term_risk(d, inst_daily, margin)
    vprofile = an.volume_profile(d)
    last_close = float(d["close"].iloc[-1])

    datasets_total, datasets_ok = 5, 1          # 日K 一定有，其餘逐一加總
    for ok in (not inst_daily.empty, not margin.empty, not shares.empty):
        datasets_ok += int(ok)

    # ---- institutional table (last 20 sessions, per investor type)
    inst_table: list[dict[str, Any]] = []
    inst_chart: dict[str, Any] = {"dates": [], "series": []}
    if not inst_wide.empty:
        tail = inst_wide.tail(60)
        inst_chart["dates"] = [str(pd.Timestamp(x).date()) for x in tail["date"]]
        for col in tail.columns:
            if col == "date":
                continue
            inst_chart["series"].append({
                "name": INST_LABELS.get(col, col),
                "data": [an._f(v, 0) for v in tail[col]],
            })
        for _, row in inst_wide.tail(20)[::-1].iterrows():
            entry = {"date": str(pd.Timestamp(row["date"]).date())}
            for col in inst_wide.columns:
                if col != "date":
                    entry[INST_LABELS.get(col, col)] = an._f(row[col], 0)
            entry["合計"] = an._f(sum(v for k, v in entry.items() if k != "date" and v), 0)
            inst_table.append(entry)

    net5 = float(inst_daily["net"].tail(5).sum()) if not inst_daily.empty else 0.0
    net20 = float(inst_daily["net"].tail(20).sum()) if not inst_daily.empty else 0.0

    # ---- margin summary
    margin_payload: dict[str, Any] = {"available": False}
    if not margin.empty:
        m = margin.tail(60)
        margin_payload = {
            "available": True,
            "dates": [str(pd.Timestamp(x).date()) for x in m["date"]],
            "margin_balance": [an._f(v, 0) for v in m.get("margin_balance", [])],
            "short_balance": [an._f(v, 0) for v in m.get("short_balance", [])],
            "margin_latest": an._f(m["margin_balance"].iloc[-1], 0) if "margin_balance" in m else None,
            "short_latest": an._f(m["short_balance"].iloc[-1], 0) if "short_balance" in m else None,
        }

    # ---- 外資持股比率（對齊當日收盤價一起畫）
    shareholding: dict[str, Any] = {"available": False}
    if not shares.empty:
        merged = shares[["date", "foreign_ratio", "remain_ratio"]].merge(
            d[["date", "close"]], on="date", how="left")
        merged["close"] = merged["close"].ffill()
        latest = merged["foreign_ratio"].iloc[-1]
        ref20 = merged["foreign_ratio"].iloc[-21] if len(merged) > 20 else None
        ref1y = merged["foreign_ratio"].iloc[0] if len(merged) > 60 else None
        shareholding = {
            "available": True,
            "dates": [str(pd.Timestamp(x).date()) for x in merged["date"]],
            "ratio": [an._f(v) for v in merged["foreign_ratio"]],
            "close": [an._f(v) for v in merged["close"]],
            "latest": an._f(latest),
            "remain": an._f(shares["remain_ratio"].iloc[-1]) if "remain_ratio" in shares else None,
            "limit": an._f(shares["limit_ratio"].iloc[-1]) if "limit_ratio" in shares else None,
            "chg20": an._f(float(latest - ref20)) if ref20 is not None else None,
            "chg1y": an._f(float(latest - ref1y)) if ref1y is not None else None,
            "span_days": int(len(merged)),
        }

    # ---- fundamentals (best effort)
    fundamentals: dict[str, Any] = {}
    rev, rev_err = await fm.try_fetch("TaiwanStockMonthRevenue", data_id=stock_id,
                                start_date=fm.date_range(900)[0], end_date=fm.date_range(0)[1])
    if not rev.empty:
        rev = rev.tail(24).copy()
        rev["revenue"] = pd.to_numeric(rev["revenue"], errors="coerce")
        rev["label"] = rev["revenue_year"].astype(str) + "/" + rev["revenue_month"].astype(str).str.zfill(2)
        yoy = rev["revenue"].pct_change(12) * 100
        mom = rev["revenue"].pct_change(1) * 100
        fundamentals["revenue"] = {
            "labels": rev["label"].tolist(),
            "values": [an._f(v / 1e8, 2) for v in rev["revenue"]],   # 億元
            "yoy": [an._f(v) for v in yoy],
            "mom": [an._f(v) for v in mom],
            "latest_label": rev["label"].iloc[-1],
            "latest_value": an._f(rev["revenue"].iloc[-1] / 1e8, 2),
            "latest_yoy": an._f(yoy.iloc[-1]),
            "latest_mom": an._f(mom.iloc[-1]),
        }
    elif rev_err:
        warnings.append(f"月營收：{rev_err}")

    # 評價位階要看長期分布，固定抓近 5 年，不跟著 days 走
    per, per_err = await fm.try_fetch("TaiwanStockPER", data_id=stock_id,
                                start_date=fm.date_range(1825)[0], end_date=fm.date_range(0)[1])
    if not per.empty:
        p = per.copy()
        for c in ("PER", "PBR", "dividend_yield"):
            if c in p:
                p[c] = pd.to_numeric(p[c], errors="coerce")
        fundamentals["valuation"] = {
            "dates": [str(pd.Timestamp(x).date()) for x in p["date"]],
            "per": [an._f(v) for v in p.get("PER", [])],
            "pbr": [an._f(v) for v in p.get("PBR", [])],
            "per_latest": an._f(p["PER"].iloc[-1]) if "PER" in p else None,
            "pbr_latest": an._f(p["PBR"].iloc[-1]) if "PBR" in p else None,
            "yield_latest": an._f(p["dividend_yield"].iloc[-1]) if "dividend_yield" in p else None,
            "window_years": 5,
            "per_pctile": an._f(float((p["PER"] <= p["PER"].iloc[-1]).mean() * 100), 0) if "PER" in p else None,
            "pbr_pctile": an._f(float((p["PBR"] <= p["PBR"].iloc[-1]).mean() * 100), 0) if "PBR" in p else None,
        }
    elif per_err:
        warnings.append(f"本益比：{per_err}")
    per_series = pd.to_numeric(per["PER"], errors="coerce").dropna() if ("PER" in per) else None
    if per_series is not None and not per_series.empty:
        fundamentals["river"] = fu.valuation_river(per)

    # ---- 主力動能頁的各個面板
    hr = st.hit_rate(d)
    packs = {
        "energy": pn.energy_bar(d),
        "health": pn.health_dials(chip_health, tech_struct, dims["動能"], dims["波動"]),
        "lights": pn.signal_lights(dims, risk["index"]),
        "sentiment": pn.sentiment(d, inst_daily, margin, dims["法人"]),
        "confidence": pn.confidence(dims, datasets_ok, datasets_total, d, hr),
        "chip_flow": pn.chip_flow(inst_wide, margin, INST_LABELS),
        "buy_sell_power": pn.buy_sell_power(d, inst_raw),
        "strength": pn.strength_split(dims, overall),
        "heat_zones": pn.chip_heat_zones(vprofile, last_close),
        "risk_radar": pn.risk_radar(dims, risk["index"]),
        "forecast": pn.forecast_paths(d),
        "fair_value": pn.fair_value(last_close, per_series),
        "structures": ind.chart_structures(d, bars),
    }

    return {
        "meta": {
            "stock_id": stock_id,
            "stock_name": info.get("stock_name") or stock_id,
            "industry": info.get("industry_category") or "",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "source": "FinMind" + ("（已帶 token）" if fm.TOKEN else "（匿名，流量受限）"),
            "warnings": warnings,
            "disclaimer": "本頁為規則式技術分析整理，日資料非即時報價，僅供參考，不構成投資建議。",
        },
        "quote": quote_payload(d),
        "series": series_payload(d, bars),
        "decision": {
            "trend_label": an.trend_label(dims["趨勢"]),
            "short_term_state": an.short_term_state(d),
            "dealer": semantics,
            "chip_label": an.chip_label(chip_health),
            "chip_health": int(round(float(chip_health))),
            "tech_structure": int(round(float(tech_struct))),
            "overall": int(round(float(overall))),
            "grade": an.grade(overall),
            "caution": bool(float(overall) < 55 or semantics["tone"] == "bear"),
            "overnight_risk": pn.overnight_risk(d),
        },
        "panels": packs,
        "radar": [{"name": k, "value": int(round(float(v)))} for k, v in dims.items()],
        "zones": an.price_zones(d),
        "volume_profile": vprofile,
        "institutional": {
            "available": not inst_daily.empty,
            "net5": an._f(net5, 0),
            "net20": an._f(net20, 0),
            "chart": inst_chart,
            "table": inst_table,
        },
        "margin": margin_payload,
        "shareholding": shareholding,
        "risk": risk,
        "patterns": ind.candle_patterns(d, bars),
        "fundamentals": fundamentals,
    }


@app.get("/api/kline/{stock_id}")
async def kline(stock_id: str,
          period: str = Query("D", pattern="^[DWM]$", description="D 日K / W 週K / M 月K"),
          bars: int = Query(120, ge=30, le=800)) -> dict[str, Any]:
    """K 線工作台專用：可切換週期與根數，含型態標註。"""
    stock_id = stock_id.strip()
    days = {"D": 800, "W": 2200, "M": 5000}[period]
    prices = await load_prices(stock_id, days)
    if period != "D":
        prices = ind.resample_ohlc(prices, {"W": "W-FRI", "M": "ME"}[period])
    d = ind.enrich(prices)
    t = d.tail(bars)
    return {
        "period": period,
        "period_label": {"D": "日K", "W": "週K", "M": "月K"}[period],
        "bars": int(len(t)),
        "range": [str(pd.Timestamp(t["date"].iloc[0]).date()),
                  str(pd.Timestamp(t["date"].iloc[-1]).date())],
        "series": series_payload(d, bars),
        "dmi": {
            "plus_di": [an._f(v) for v in t["plus_di"]],
            "minus_di": [an._f(v) for v in t["minus_di"]],
            "adx": [an._f(v) for v in t["adx"]],
        },
        "bias": {
            "bias10": [an._f(v) for v in t["bias10"]],
            "bias20": [an._f(v) for v in t["bias20"]],
            "bias60": [an._f(v) for v in t["bias60"]],
        },
        "patterns": ind.candle_patterns(d, bars),
        "structures": ind.chart_structures(d, bars),
        "atr_latest": an._f(d["atr14"].iloc[-1]),
        "atr_pct_latest": an._f(d["atr_pct"].iloc[-1]),
    }


@app.get("/api/industry/{stock_id}")
async def industry(stock_id: str,
             top: int = Query(14, ge=5, le=30),
             days: int = Query(120, ge=60, le=400)) -> dict[str, Any]:
    """產業星鏈圖與同業比較。較慢，前端單獨載入。"""
    return await mk.industry_view(stock_id.strip(), top_n=top, days=days)


@app.get("/api/fundamentals/{stock_id}")
async def fundamentals_route(stock_id: str) -> dict[str, Any]:
    """股利政策與財務報表（財報估值頁）。"""
    sid = stock_id.strip()
    return {"dividends": await fu.dividends(sid), "financials": await fu.financials(sid)}


@app.get("/api/backtest/{stock_id}")
async def backtest_route(stock_id: str,
                   strategy: str = Query("ma_cross"),
                   days: int = Query(1200, ge=200, le=3000)) -> dict[str, Any]:
    sid = stock_id.strip()
    if strategy not in st.STRATEGIES:
        raise HTTPException(400, f"未知策略：{strategy}")
    d = ind.enrich(await load_prices(sid, days))
    return st.backtest(d, strategy)


@app.get("/api/chu/{stock_id}")
async def chu_route(stock_id: str,
              bars: int = Query(120, ge=60, le=400)) -> dict[str, Any]:
    """朱家泓技術分析法（規則式整理）。抓較長歷史以累積訊號樣本。"""
    sid = stock_id.strip()
    d = ind.enrich(await load_prices(sid, 1100))
    out = chu.analyze(d, bars)
    info = await fm.stock_info(sid)
    out["meta"] = {"stock_id": sid, "stock_name": info.get("stock_name") or sid,
                   "last_date": str(pd.Timestamp(d["date"].iloc[-1]).date())}
    return out


@app.get("/api/news/{stock_id}")
async def news_route(stock_id: str,
                     days: int = Query(30, ge=5, le=90)) -> dict[str, Any]:
    """新聞情緒（關鍵字規則）與事後驗證。days 為往回的交易日數。"""
    sid = stock_id.strip()
    prices = await load_prices(sid, days * 2 + 60)
    info = await fm.stock_info(sid)
    name = info.get("stock_name") or sid
    out = await nw.analyze(sid, name, prices, days)
    out["meta"] = {"stock_id": sid, "stock_name": name}
    return out


@app.get("/api/search")
async def search_route(q: str = Query(""), limit: int = Query(10, ge=1, le=30)) -> dict[str, Any]:
    """依代號或中文名稱找股票。排序：代號完全相符 > 代號開頭 > 名稱完全相符 > 名稱開頭 > 名稱包含。"""
    text = q.strip()
    if not text:
        return {"results": []}
    df, err = await fm.try_fetch("TaiwanStockInfo")
    if df.empty:
        return {"results": [], "error": err or "無法取得股票清單"}
    df = df.drop_duplicates("stock_id", keep="last")
    sid = df["stock_id"].astype(str)
    name = df["stock_name"].astype(str)
    key, key_nospace = text.upper(), text.replace(" ", "")
    rank = pd.Series(99, index=df.index)
    rank[name.str.contains(key_nospace, case=False, regex=False)] = 4
    rank[name.str.startswith(key_nospace)] = 3
    rank[name == key_nospace] = 2
    rank[sid.str.upper().str.startswith(key)] = 1
    rank[sid.str.upper() == key] = 0
    hit = df[rank < 99].copy()
    if hit.empty:          # 對空表 assign 一條 Series 會把整張表撐回原本的列數，要先擋掉
        return {"results": []}
    hit["_rank"] = rank[hit.index]
    hit["_len"] = hit["stock_id"].astype(str).str.len()
    hit = hit.sort_values(["_rank", "_len", "stock_id"]).head(limit)
    return {"results": [{"stock_id": str(r["stock_id"]), "stock_name": str(r["stock_name"]),
                         "industry": str(r.get("industry_category") or "")}
                        for _, r in hit.iterrows()]}


@app.get("/api/verdict/{stock_id}")
async def verdict_route(stock_id: str) -> dict[str, Any]:
    """買進評等與歷史驗證。只有 AI 研判頁會用，獨立成一支 API 是為了不拖慢其他分頁
    （Workers 免費方案的 CPU 額度很緊，放在 /api/stock 裡會讓每一頁都多算這一段）。"""
    sid = stock_id.strip()
    d = ind.enrich(await load_prices(sid, 400))
    inst_daily, _wide, _raw, _err = await load_institutional(sid, 400)
    shares, _ = await load_shareholding(sid, 400)
    per, _ = await fm.try_fetch("TaiwanStockPER", data_id=sid,
                                start_date=fm.date_range(1825)[0], end_date=fm.date_range(0)[1])
    per_series = pd.to_numeric(per["PER"], errors="coerce").dropna() if ("PER" in per) else None
    return vd.build(d, inst_daily, shares, per_series, an.price_zones(d))


@app.get("/api/strategies")
async def strategies() -> dict[str, Any]:
    return {"strategies": [{"id": k, "label": v} for k, v in st.STRATEGIES.items()]}


# On Cloudflare Workers the static files are served by Workers Static Assets instead.
if not fm.IS_PYODIDE and (STATIC_DIR / "assets").is_dir():
    # 靜態檔一律要求瀏覽器先向伺服器確認（ETag 沒變就回 304）。
    # 沒有這個標頭時瀏覽器會自行猜測快取時間，重建後會拿到新舊混雜的 JS。
    @app.middleware("http")
    async def _revalidate_static(request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path == "/" or path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")
