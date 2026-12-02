"""股利政策、財務報表與評價河流圖。"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import finmind as fm
from .analysis import _f

# 財報科目：FinMind type -> 中文
FS_FIELDS = {
    "Revenue": "營業收入",
    "GrossProfit": "營業毛利",
    "OperatingIncome": "營業利益",
    "PreTaxIncome": "稅前淨利",
    "IncomeAfterTaxes": "稅後淨利",
    "EPS": "每股盈餘",
}


async def dividends(stock_id: str, years: int = 11) -> dict[str, Any]:
    """歷年現金／股票股利，殖利率以除息年度的均價換算。"""
    start = fm.date_range(years * 366)[0]
    df, err = await fm.try_fetch("TaiwanStockDividend", data_id=stock_id,
                           start_date=start, end_date=fm.date_range(0)[1])
    if df.empty:
        return {"available": False, "error": err}

    df = df.copy()
    for c in ("CashEarningsDistribution", "CashStatutorySurplus",
              "StockEarningsDistribution", "StockStatutorySurplus"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce").fillna(0)
    df["cash"] = df["CashEarningsDistribution"] + df["CashStatutorySurplus"]
    df["stock"] = df["StockEarningsDistribution"] + df["StockStatutorySurplus"]
    # year 欄位是民國年，形如 "114年第4季" 或 "104年"；也相容 4 位數西元年
    def to_ad(raw: str) -> str | None:
        m = pd.Series([raw]).astype(str).str.extract(r"(\d{3,4})")[0].iloc[0]
        if pd.isna(m):
            return None
        n = int(m)
        return str(n if n >= 1911 else n + 1911)

    df["yr"] = df["year"].map(to_ad)
    df = df.dropna(subset=["yr"])
    if df.empty:
        return {"available": False, "error": "股利年度欄位無法解析"}

    grouped = df.groupby("yr", as_index=False)[["cash", "stock"]].sum().sort_values("yr")
    grouped = grouped.tail(years)

    # 以各年度平均收盤價換算殖利率
    price, _ = await fm.try_fetch("TaiwanStockPrice", data_id=stock_id,
                            start_date=f"{grouped['yr'].iloc[0]}-01-01",
                            end_date=fm.date_range(0)[1])
    yields: list[float | None] = []
    if not price.empty:
        price["yr"] = price["date"].dt.year.astype(str)
        avg = price.groupby("yr")["close"].mean()
        for _, row in grouped.iterrows():
            p = avg.get(row["yr"])
            yields.append(_f(row["cash"] / p * 100) if p else None)
    else:
        yields = [None] * len(grouped)

    consecutive = 0
    for v in grouped["cash"].values[::-1]:
        if v > 0:
            consecutive += 1
        else:
            break

    return {
        "available": True,
        "years": grouped["yr"].tolist(),
        "cash": [_f(v) for v in grouped["cash"]],
        "stock": [_f(v) for v in grouped["stock"]],
        "yield_pct": yields,
        "latest_year": grouped["yr"].iloc[-1],
        "latest_cash": _f(grouped["cash"].iloc[-1]),
        "latest_stock": _f(grouped["stock"].iloc[-1]),
        "consecutive_years": consecutive,
        "note": "殖利率以該年度平均收盤價換算，與實際買進價格的殖利率不同。",
    }


async def financials(stock_id: str, quarters: int = 12) -> dict[str, Any]:
    """近 N 季損益表與三率。"""
    start = fm.date_range(int(quarters / 4 * 366) + 200)[0]
    df, err = await fm.try_fetch("TaiwanStockFinancialStatements", data_id=stock_id,
                           start_date=start, end_date=fm.date_range(0)[1])
    if df.empty:
        return {"available": False, "error": err}

    wide = df.pivot_table(index="date", columns="type", values="value", aggfunc="last").sort_index()
    wide = wide.tail(quarters)
    labels = [f"{d.year}Q{(d.month - 1) // 3 + 1}" for d in wide.index]

    def col(name: str) -> list:
        return [_f(v / 1e8, 2) if pd.notna(v) else None for v in wide[name]] if name in wide else []

    rev = wide["Revenue"] if "Revenue" in wide else None
    margins: dict[str, list] = {}
    if rev is not None:
        for key, label in (("GrossProfit", "毛利率"), ("OperatingIncome", "營益率"),
                           ("IncomeAfterTaxes", "淨利率")):
            if key in wide:
                margins[label] = [_f(v) for v in (wide[key] / rev.replace(0, np.nan) * 100)]

    eps = [_f(v) for v in wide["EPS"]] if "EPS" in wide else []
    eps_ttm = None
    if "EPS" in wide and len(wide["EPS"].dropna()) >= 4:
        eps_ttm = _f(float(wide["EPS"].dropna().tail(4).sum()))

    return {
        "available": True,
        "labels": labels,
        "items": {FS_FIELDS[k]: col(k) for k in FS_FIELDS if k in wide and k != "EPS"},
        "eps": eps,
        "eps_ttm": eps_ttm,
        "margins": margins,
        "note": "金額單位為億元，為合併財報累計數字，依 FinMind 提供的季別呈現。",
    }


def valuation_river(per: pd.DataFrame) -> dict[str, Any]:
    """本益比／淨值比河流圖：時間序列＋ 10/25/50/75/90 百分位帶。"""
    if per is None or per.empty:
        return {"available": False}
    p = per.copy()
    out: dict[str, Any] = {
        "available": True,
        "dates": [str(pd.Timestamp(x).date()) for x in p["date"]],
        "bands": {},
        "series": {},
        "latest": {},
    }
    for key, label in (("PER", "本益比"), ("PBR", "淨值比")):
        if key not in p:
            continue
        s = pd.to_numeric(p[key], errors="coerce")
        valid = s.dropna()
        if valid.empty:
            continue
        out["series"][label] = [_f(v) for v in s]
        out["bands"][label] = {f"p{q}": _f(float(np.percentile(valid, q))) for q in (10, 25, 50, 75, 90)}
        cur = float(valid.iloc[-1])
        pctile = float((valid <= cur).mean() * 100)
        zone = ("偏低" if pctile < 25 else "合理區間" if pctile < 60
                else "偏高" if pctile < 85 else "明顯偏高")
        out["latest"][label] = {"value": _f(cur), "pctile": int(round(pctile)), "zone": zone}
    out["note"] = "色帶由下而上為 10/25/50/75/90 百分位，取近 5 年分布。"
    return out
