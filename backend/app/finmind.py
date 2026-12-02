"""FinMind data-source adapter with a small in-process TTL cache.

All network calls are async so the same code runs under uvicorn (httpx) and on
Cloudflare Python Workers (Pyodide: no threads, no sync sockets -> JS fetch).
"""
from __future__ import annotations

import json
import os
import sys
import time
import threading
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

import pandas as pd

IS_PYODIDE = sys.platform == "emscripten"
if not IS_PYODIDE:
    import httpx

API_URL = "https://api.finmindtrade.com/api/v4/data"
TOKEN = os.getenv("FINMIND_TOKEN", "").strip()
CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "900"))
TIMEOUT = float(os.getenv("FINMIND_TIMEOUT", "25"))

_cache: dict[str, tuple[float, pd.DataFrame]] = {}
_lock = threading.Lock()


class FinMindError(RuntimeError):
    pass


class HttpError(RuntimeError):
    """Transport-level failure (DNS, timeout, connection reset...)."""


async def http_get_json(url: str, params: dict[str, Any] | None = None,
                        timeout: float = 30.0) -> tuple[int, Any]:
    """GET a URL and return (status_code, parsed JSON or None)."""
    if IS_PYODIDE:
        import js  # provided by the Workers runtime
        full = url + ("?" + urlencode(params) if params else "")
        try:
            resp = await js.fetch(full, signal=js.AbortSignal.timeout(int(timeout * 1000)))
            status = int(resp.status)
            text = str(await resp.text())
        except Exception as exc:  # noqa: BLE001
            raise HttpError(exc.__class__.__name__) from exc
    else:
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise HttpError(exc.__class__.__name__) from exc
        status, text = r.status_code, r.text
    try:
        return status, json.loads(text)
    except ValueError:
        return status, None


def _cache_get(key: str) -> pd.DataFrame | None:
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1].copy()
    return None


def _cache_put(key: str, df: pd.DataFrame) -> None:
    with _lock:
        _cache[key] = (time.time(), df.copy())


def clear_cache() -> int:
    with _lock:
        n = len(_cache)
        _cache.clear()
    return n


async def fetch(dataset: str, data_id: str | None = None,
          start_date: str | None = None, end_date: str | None = None) -> pd.DataFrame:
    """Call one FinMind dataset. Returns an empty DataFrame on 'no data'."""
    params: dict[str, Any] = {"dataset": dataset}
    if data_id:
        params["data_id"] = data_id
    if start_date:
        params["start_date"] = start_date
    if end_date:
        params["end_date"] = end_date
    if TOKEN:
        params["token"] = TOKEN

    key = "|".join(f"{k}={v}" for k, v in sorted(params.items()) if k != "token")
    cached = _cache_get(key)
    if cached is not None:
        return cached

    try:
        status, payload = await http_get_json(API_URL, params, TIMEOUT)
    except HttpError as exc:
        raise FinMindError(f"{dataset}: 連線失敗 ({exc})") from exc

    if status == 402:
        raise FinMindError(f"{dataset}: 已達 FinMind 用量上限（402），請稍後再試或升級方案")
    if status == 401:
        raise FinMindError(f"{dataset}: FINMIND_TOKEN 無效或未設定（401）")
    if status >= 400:
        raise FinMindError(f"{dataset}: HTTP {status}")

    if not isinstance(payload, dict):
        raise FinMindError(f"{dataset}: 回應格式異常")
    if payload.get("status") not in (200, "200", None):
        raise FinMindError(f"{dataset}: {payload.get('msg') or payload.get('status')}")

    df = pd.DataFrame(payload.get("data") or [])
    if not df.empty and "date" in df.columns:
        # some rows (e.g. TaiwanStockInfo) carry a null date — never let that kill the fetch
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.sort_values("date", na_position="first").reset_index(drop=True)
    _cache_put(key, df)
    return df.copy()


async def try_fetch(dataset: str, **kw) -> tuple[pd.DataFrame, str | None]:
    """Like fetch() but never raises: returns (df, error_message)."""
    try:
        return await fetch(dataset, **kw), None
    except FinMindError as exc:
        return pd.DataFrame(), str(exc)
    except Exception as exc:  # noqa: BLE001
        return pd.DataFrame(), f"{dataset}: {exc.__class__.__name__}: {exc}"


def date_range(days_back: int) -> tuple[str, str]:
    end = date.today()
    start = end - timedelta(days=days_back)
    return start.isoformat(), end.isoformat()


async def stock_info(stock_id: str) -> dict[str, Any]:
    df, err = await try_fetch("TaiwanStockInfo")
    if df.empty:
        return {"stock_id": stock_id, "stock_name": stock_id, "industry_category": "", "error": err}
    row = df[df["stock_id"].astype(str) == str(stock_id)]
    if row.empty:
        return {"stock_id": stock_id, "stock_name": stock_id, "industry_category": "", "error": "查無此股票代號"}
    r = row.iloc[-1]
    return {
        "stock_id": str(r.get("stock_id", stock_id)),
        "stock_name": str(r.get("stock_name", stock_id)),
        "industry_category": str(r.get("industry_category", "")),
        "type": str(r.get("type", "")),
        "error": None,
    }
