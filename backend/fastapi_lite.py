"""A tiny stand-in for the slice of FastAPI that app/main.py uses.

Cloudflare Workers caps Python *startup* memory; pandas alone fits, pandas plus
FastAPI/pydantic does not (deploy error 10021). On Workers, entry.py registers this
module as `fastapi` before importing app.main, so the routes in main.py stay
untouched and the Docker build keeps using the real FastAPI.

Supported: @app.get/@app.post, path params, Query(default, ge=, le=, pattern=),
HTTPException, JSON responses. Not supported: /api/docs, request bodies.
"""
from __future__ import annotations

import inspect
import json
import re
import sys
import types
from typing import Any, Callable


class HTTPException(Exception):
    def __init__(self, status_code: int, detail: Any = None) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class _Query:
    def __init__(self, default: Any = None, *, ge: float | None = None, le: float | None = None,
                 pattern: str | None = None, description: str | None = None, **_: Any) -> None:
        self.default, self.ge, self.le, self.pattern = default, ge, le, pattern


def Query(default: Any = None, **kw: Any) -> Any:  # noqa: N802 (mirrors FastAPI's name)
    return _Query(default, **kw)


class _Route:
    def __init__(self, method: str, path: str, func: Callable[..., Any]) -> None:
        self.method, self.func = method, func
        self.regex = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path) + "$")
        self.params = inspect.signature(func).parameters

    def bind(self, path_args: dict[str, str], query: dict[str, str]) -> dict[str, Any]:
        kwargs: dict[str, Any] = {}
        for name, p in self.params.items():
            if name in path_args:
                kwargs[name] = path_args[name]
                continue
            spec = p.default if isinstance(p.default, _Query) else _Query(
                None if p.default is inspect.Parameter.empty else p.default)
            if name not in query:
                kwargs[name] = spec.default
                continue
            raw: Any = query[name]
            if str(p.annotation) in ("int", "<class 'int'>"):
                try:
                    raw = int(raw)
                except ValueError:
                    raise HTTPException(422, f"參數 {name} 必須是整數") from None
            if spec.ge is not None and raw < spec.ge:
                raise HTTPException(422, f"參數 {name} 不可小於 {spec.ge}")
            if spec.le is not None and raw > spec.le:
                raise HTTPException(422, f"參數 {name} 不可大於 {spec.le}")
            if spec.pattern and not re.search(spec.pattern, str(raw)):
                raise HTTPException(422, f"參數 {name} 格式不符")
            kwargs[name] = raw
        return kwargs


class FastAPI:
    def __init__(self, **_: Any) -> None:
        self.routes: list[_Route] = []

    def _add(self, method: str, path: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def deco(func: Callable[..., Any]) -> Callable[..., Any]:
            self.routes.append(_Route(method, path, func))
            return func
        return deco

    def get(self, path: str, **_: Any):
        return self._add("GET", path)

    def post(self, path: str, **_: Any):
        return self._add("POST", path)

    def mount(self, *_: Any, **__: Any) -> None:
        pass

    async def handle(self, method: str, path: str, query: dict[str, str]) -> tuple[int, str]:
        """Returns (status, JSON text)."""
        path_known = False
        try:
            for r in self.routes:
                m = r.regex.match(path)
                if not m:
                    continue
                path_known = True
                if r.method != method:
                    continue
                out = r.func(**r.bind(m.groupdict(), query))
                if inspect.isawaitable(out):
                    out = await out
                return 200, json.dumps(out, ensure_ascii=False, allow_nan=False,
                                       separators=(",", ":"))
            if path_known:
                return 405, '{"detail":"Method Not Allowed"}'
            return 404, '{"detail":"Not Found"}'
        except HTTPException as exc:
            return exc.status_code, json.dumps({"detail": exc.detail}, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001 - surface the reason instead of a bare 1101 page
            return 500, json.dumps({"detail": f"{exc.__class__.__name__}: {exc}"}, ensure_ascii=False)


def install() -> None:
    """Register this module under the names app/main.py imports from."""
    me = sys.modules[__name__]
    sys.modules.setdefault("fastapi", me)
    for sub, names in (("responses", ("FileResponse",)), ("staticfiles", ("StaticFiles",))):
        mod = types.ModuleType(f"fastapi.{sub}")
        for n in names:
            setattr(mod, n, type(n, (), {"__init__": lambda self, *a, **k: None}))
        sys.modules.setdefault(f"fastapi.{sub}", mod)
