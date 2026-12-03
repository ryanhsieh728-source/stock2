"""FinMind data-source adapter with a small in-process TTL cache.

All network calls are async so the same code runs under uvicorn (httpx) and on
Cloudflare Python Workers (Pyodide: no threads, no sync sockets -> JS fetch).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import threading
from datetime import date, datetime, timedelta, timezone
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
OFFHOURS_TTL = int(os.getenv("OFFHOURS_TTL_SECONDS", str(6 * 3600)))
DISK_DIR = os.getenv("FINMIND_CACHE_DIR", "/srv/data/finmind")   # 只有 Docker 會用到
_last_sweep = 0.0
_info_index: dict[str, Any] = {}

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


def cache_ttl() -> int:
    """盤中與資料陸續更新的時段用短快取，其餘時間資料不會變，快取久一點。

    台灣時間平日 09:00–21:30 之間（盤中、收盤後法人與融資券陸續公布）用 CACHE_TTL；
    其他時間（深夜、清晨、假日）改用 OFFHOURS_TTL，省下大量重複請求。
    """
    now = datetime.now(timezone.utc) + timedelta(hours=8)
    minutes = now.hour * 60 + now.minute
    if now.weekday() < 5 and 9 * 60 <= minutes < 21 * 60 + 30:
        return CACHE_TTL
    return max(CACHE_TTL, OFFHOURS_TTL)


def _disk_file(key: str) -> str:
    return os.path.join(DISK_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def _disk_read(key: str) -> tuple[float, list] | None:
    if IS_PYODIDE or not DISK_DIR:
        return None
    try:
        with open(_disk_file(key), encoding="utf-8") as fh:
            obj = json.load(fh)
        return float(obj["ts"]), obj["data"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _disk_write(key: str, data: list) -> None:
    if IS_PYODIDE or not DISK_DIR:
        return
    global _last_sweep
    try:
        os.makedirs(DISK_DIR, exist_ok=True)
        tmp = _disk_file(key) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"ts": time.time(), "key": key, "data": data}, fh, ensure_ascii=False)
        os.replace(tmp, _disk_file(key))
        # 查詢條件含日期，每天都會產生新檔；偶爾清掉放超過三天的舊檔
        if time.time() - _last_sweep > 3600:
            _last_sweep = time.time()
            for name in os.listdir(DISK_DIR):
                path = os.path.join(DISK_DIR, name)
                if time.time() - os.path.getmtime(path) > 3 * 86400:
                    os.remove(path)
    except OSError:
        pass                      # 沒有可寫的磁碟就只用記憶體


def _frame(data: list) -> pd.DataFrame:
    df = pd.DataFrame(data or [])
    if not df.empty and "date" in df.columns:
        # some rows (e.g. TaiwanStockInfo) carry a null date — never let that kill the fetch
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.sort_values("date", na_position="first").reset_index(drop=True)
    return df


def _cache_get(key: str, max_age: float | None = None) -> pd.DataFrame | None:
    ttl = cache_ttl() if max_age is None else max_age
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1].copy()
    disk = _disk_read(key)        # 容器重啟後記憶體是空的，先看磁碟
    if disk and time.time() - disk[0] < ttl:
        df = _frame(disk[1])
        with _lock:
            _cache[key] = (disk[0], df)
        return df.copy()
    return None


def _cache_put(key: str, df: pd.DataFrame) -> None:
    with _lock:
        _cache[key] = (time.time(), df.copy())


def clear_cache() -> int:
    with _lock:
        n = len(_cache)
        _cache.clear()
        _info_index.clear()
    if not IS_PYODIDE and DISK_DIR and os.path.isdir(DISK_DIR):
        for name in os.listdir(DISK_DIR):
            try:
                os.remove(os.path.join(DISK_DIR, name))
            except OSError:
                pass
    return n


async def fetch(dataset: str, data_id: str | None = None,
                start_date: str | None = None, end_date: str | None = None,
                max_age: float | None = None) -> pd.DataFrame:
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
    cached = _cache_get(key, max_age)
    if cached is not None:
        return cached

    def stale_or_raise(message: str) -> pd.DataFrame:
        # FinMind 暫時出錯（額度用完、斷線）時，有舊資料就先用舊的，不要讓整頁掛掉
        old = _disk_read(key)
        if old:
            return _frame(old[1])
        raise FinMindError(message)

    try:
        status, payload = await http_get_json(API_URL, params, TIMEOUT)
    except HttpError as exc:
        return stale_or_raise(f"{dataset}: 連線失敗 ({exc})")

    if status == 402:
        return stale_or_raise(f"{dataset}: 已達 FinMind 用量上限（402），請稍後再試或升級方案")
    if status == 401:
        raise FinMindError(f"{dataset}: FINMIND_TOKEN 無效或未設定（401）")
    if status >= 400:
        raise FinMindError(f"{dataset}: HTTP {status}")

    if not isinstance(payload, dict):
        raise FinMindError(f"{dataset}: 回應格式異常")
    if payload.get("status") not in (200, "200", None):
        raise FinMindError(f"{dataset}: {payload.get('msg') or payload.get('status')}")

    data = payload.get("data") or []
    df = _frame(data)
    _cache_put(key, df)
    _disk_write(key, data)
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


async def info_index() -> tuple[dict[str, dict[str, str]], str | None]:
    """{代號: {stock_name, industry_category, type}}，一天重建一次。"""
    if _info_index.get("ts", 0) and time.time() - _info_index["ts"] < 86400:
        return _info_index["map"], None
    df, err = await try_fetch("TaiwanStockInfo")
    if df.empty:
        return _info_index.get("map", {}), err
    table: dict[str, dict[str, str]] = {}
    cols = [df[c].astype(str).tolist() if c in df else [""] * len(df)
            for c in ("stock_id", "stock_name", "industry_category", "type")]
    for sid, name, industry, kind in zip(*cols):
        table[sid] = {"stock_name": name, "industry_category": "" if industry in ("nan", "None") else industry,
                      "type": kind}                  # 同代號多筆時，後面（日期較新）的蓋掉前面的
    _info_index.update(ts=time.time(), map=table)
    return table, None


async def stock_info(stock_id: str) -> dict[str, Any]:
    table, err = await info_index()
    sid = str(stock_id)
    if not table:
        return {"stock_id": sid, "stock_name": sid, "industry_category": "", "error": err}
    row = table.get(sid)
    if row is None:
        return {"stock_id": sid, "stock_name": sid, "industry_category": "", "error": "查無此股票代號"}
    return {"stock_id": sid, "stock_name": row["stock_name"],
            "industry_category": row["industry_category"], "type": row["type"], "error": None}
