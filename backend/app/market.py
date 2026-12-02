"""同業（產業）資料：全市場快照排序 + 同業個股走勢與相關性。

成交值排序走 TWSE / TPEx 的全市場 OpenAPI（各一次請求就拿到全部個股），
再只對排名前段的同業抓 FinMind 歷史，避免為了排序打爆 API 流量。
"""
from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Any

import numpy as np
import pandas as pd

from . import finmind as fm
from .analysis import _f

TWSE_ALL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_ALL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
SNAPSHOT_TTL = int(os.getenv("SNAPSHOT_TTL_SECONDS", "3600"))
PEER_WORKERS = int(os.getenv("PEER_WORKERS", "6"))

_snap: dict[str, tuple[float, pd.DataFrame]] = {}
_snap_lock = threading.Lock()


def _num(x: Any) -> float:
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return float("nan")


async def snapshot() -> tuple[pd.DataFrame, list[str]]:
    """全市場當日快照：stock_id / close / volume / value。回傳 (df, 錯誤訊息)。"""
    with _snap_lock:
        hit = _snap.get("all")
    if hit and time.time() - hit[0] < SNAPSHOT_TTL:
        return hit[1].copy(), []

    rows: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        _, data = await fm.http_get_json(TWSE_ALL, timeout=30)
        for r in data:
            rows.append({"stock_id": str(r.get("Code", "")).strip(),
                         "close": _num(r.get("ClosingPrice")),
                         "volume": _num(r.get("TradeVolume")) / 1000.0,
                         "value": _num(r.get("TradeValue"))})
    except Exception as exc:  # noqa: BLE001
        errors.append(f"上市快照取得失敗（{exc.__class__.__name__}）")

    try:
        _, data = await fm.http_get_json(TPEX_ALL, timeout=30)
        for r in data:
            rows.append({"stock_id": str(r.get("SecuritiesCompanyCode", "")).strip(),
                         "close": _num(r.get("Close")),
                         "volume": _num(r.get("TradingShares")) / 1000.0,
                         "value": _num(r.get("TransactionAmount"))})
    except Exception as exc:  # noqa: BLE001
        errors.append(f"上櫃快照取得失敗（{exc.__class__.__name__}）")

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[df["stock_id"].str.len().between(4, 6)]
        df = df.dropna(subset=["value"]).drop_duplicates("stock_id")
        with _snap_lock:
            _snap["all"] = (time.time(), df.copy())
    return df, errors


async def _peer_history(stock_id: str, start: str, end: str) -> tuple[str, pd.DataFrame]:
    df, _ = await fm.try_fetch("TaiwanStockPrice", data_id=stock_id, start_date=start, end_date=end)
    return stock_id, df


async def industry_view(stock_id: str, top_n: int = 14, days: int = 120) -> dict[str, Any]:
    """產業星鏈 + 同業比較所需的全部資料。"""
    warnings: list[str] = []

    info_df, info_err = await fm.try_fetch("TaiwanStockInfo")
    if info_df.empty:
        return {"available": False, "error": info_err or "無法取得股票基本資料"}

    me = info_df[info_df["stock_id"].astype(str) == str(stock_id)]
    if me.empty:
        return {"available": False, "error": f"查無 {stock_id} 的產業分類"}
    industry = str(me.iloc[-1].get("industry_category") or "")
    my_name = str(me.iloc[-1].get("stock_name") or stock_id)

    peers_all = info_df[info_df["industry_category"].astype(str) == industry]
    peers_all = peers_all.drop_duplicates("stock_id")
    peer_ids = [str(x) for x in peers_all["stock_id"].tolist()]
    total_peers = len(peer_ids)

    snap, snap_err = await snapshot()
    warnings.extend(snap_err)

    if snap.empty:
        ranked = [p for p in peer_ids if p != stock_id][: top_n - 1]
        warnings.append("無法取得全市場成交值，同業改以代號順序選取")
    else:
        sub = snap[snap["stock_id"].isin(peer_ids)].sort_values("value", ascending=False)
        ranked = [p for p in sub["stock_id"].tolist() if p != stock_id][: top_n - 1]

    targets = [stock_id] + ranked
    start, end = fm.date_range(days + 60)

    histories: dict[str, pd.DataFrame] = {}
    failed: list[str] = []
    gate = asyncio.Semaphore(PEER_WORKERS)

    async def _limited(s: str) -> tuple[str, pd.DataFrame]:
        async with gate:
            return await _peer_history(s, start, end)

    for sid, df in await asyncio.gather(*(_limited(s) for s in targets)):
        if df.empty or "close" not in df:
            failed.append(sid)
        else:
            histories[sid] = df
    if failed:
        warnings.append(f"有 {len(failed)} 檔同業資料取得失敗")

    if stock_id not in histories:
        return {"available": False, "error": "主標的歷史資料取得失敗", "warnings": warnings}

    name_map = {str(r["stock_id"]): str(r["stock_name"])
                for _, r in peers_all.iterrows()}
    name_map[stock_id] = my_name

    base = histories[stock_id]
    base_ret = base.set_index("date")["close"].pct_change()

    def change(df: pd.DataFrame, n: int) -> float | None:
        c = df["close"]
        if len(c) <= n or not c.iloc[-1 - n]:
            return None
        return float((c.iloc[-1] / c.iloc[-1 - n] - 1) * 100)

    nodes: list[dict[str, Any]] = []
    for sid, df in histories.items():
        r = df.set_index("date")["close"].pct_change()
        joined = pd.concat([base_ret, r], axis=1).dropna()
        corr = float(joined.iloc[:, 0].corr(joined.iloc[:, 1])) if len(joined) > 20 else None
        vol20 = float(df["Trading_Volume"].tail(20).mean() / 1000) if "Trading_Volume" in df else None
        nodes.append({
            "stock_id": sid,
            "name": name_map.get(sid, sid),
            "is_self": sid == stock_id,
            "d1": _f(change(df, 1)),
            "d20": _f(change(df, 20)),
            "d60": _f(change(df, 60)),
            "corr": _f(corr) if corr is not None and not np.isnan(corr) else None,
            "avg_volume20": _f(vol20, 0),
            "close": _f(float(df["close"].iloc[-1])),
        })

    peers_only = [n for n in nodes if not n["is_self"]]
    self_node = next(n for n in nodes if n["is_self"])

    d20_vals = [n["d20"] for n in nodes if n["d20"] is not None]
    median20 = float(np.median(d20_vals)) if d20_vals else None
    rank = None
    if self_node["d20"] is not None and d20_vals:
        rank = int(sum(1 for v in d20_vals if v > self_node["d20"]) + 1)
    corrs = [n["corr"] for n in peers_only if n["corr"] is not None]
    avg_corr = float(np.mean(corrs)) if corrs else None
    synced = sorted([n for n in peers_only if n["corr"] is not None],
                    key=lambda x: -x["corr"])[:3]

    rel = (self_node["d20"] - median20) if (self_node["d20"] is not None and median20 is not None) else None
    if rel is None:
        rel_label = "資料不足"
    elif rel >= 5:
        rel_label = "領漲產業"
    elif rel >= 0:
        rel_label = "略強於同業"
    elif rel >= -5:
        rel_label = "略弱於同業"
    else:
        rel_label = "落後產業"

    corr_label = None
    if avg_corr is not None:
        corr_label = ("高度同步，受產業循環影響大" if avg_corr >= 0.6
                      else "中度同步" if avg_corr >= 0.35 else "連動性低，個股因素為主")

    return {
        "available": True,
        "industry": industry,
        "total_peers": total_peers,
        "picked": len(nodes),
        "nodes": sorted(nodes, key=lambda x: (not x["is_self"], -(x["avg_volume20"] or 0))),
        "self": self_node,
        "median20": _f(median20),
        "rank": rank,
        "rank_of": len(d20_vals),
        "relative": _f(rel),
        "relative_label": rel_label,
        "avg_corr": _f(avg_corr),
        "corr_label": corr_label,
        "most_synced": [{"name": n["name"], "corr": n["corr"]} for n in synced],
        "warnings": warnings,
        "note": "同業排序參考 TWSE／TPEx 當日成交值；相關係數為日報酬相關，"
                "節點大小＝近 20 日均成交量。紅漲綠跌，僅供參考。",
    }
