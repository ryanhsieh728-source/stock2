"""Cloudflare Python Workers entrypoint.

Static files (index.html, /assets/*) are served by Workers Static Assets straight
from ./static; only /api/* reaches this code.

Everything heavy is imported at module scope on purpose: Workers snapshots the
interpreter after startup, so pandas is already loaded when a request arrives
(importing it inside a request blows the per-request CPU limit). FastAPI is swapped
for fastapi_lite because pandas + FastAPI together exceed the startup memory limit.
"""
from urllib.parse import parse_qsl, urlsplit

from workers import Response, WorkerEntrypoint

import fastapi_lite

fastapi_lite.install()

from app import finmind as fm  # noqa: E402
from app.main import app  # noqa: E402

JSON_HEADERS = {"content-type": "application/json; charset=utf-8", "cache-control": "no-store"}


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        # Secrets/vars live on self.env in Workers, not in os.environ at import time.
        token = getattr(self.env, "FINMIND_TOKEN", None)
        fm.TOKEN = token.strip() if isinstance(token, str) else ""
        ttl = getattr(self.env, "CACHE_TTL_SECONDS", None)
        if isinstance(ttl, str) and ttl.isdigit():
            fm.CACHE_TTL = int(ttl)

        url = urlsplit(str(request.url))
        status, body = await app.handle(str(request.method).upper(), url.path,
                                        dict(parse_qsl(url.query)))
        return Response(body, status=status, headers=JSON_HEADERS)
