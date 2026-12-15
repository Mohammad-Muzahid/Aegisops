"""HTTP middleware: request id (kept from the caller or created), response time, basic security headers."""

import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from aegisops.observability import metrics

log = logging.getLogger("aegisops.http")
_SAFE_ID = re.compile(r"^[\w-]{1,64}$")
_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
_DOCS = ("/docs", "/redoc", "/openapi.json")


def _host(value: str) -> str:
    """Host name without scheme and port: `http://127.0.0.1:3110` → `127.0.0.1`."""
    try:
        return (urlsplit(value if "//" in value else f"//{value}").hostname or "").lower()
    except ValueError:
        return ""


def _foreign(request: Request, allowed: frozenset[str]) -> bool:
    """Is this request addressed to another name (DNS rebinding) or sent by another website's page?

    The dashboard passes the name the browser used in X-Forwarded-Host; a page cannot set or hide these headers.
    """
    named = [request.headers.get(h) for h in ("host", "x-forwarded-host", "origin")]
    cross_site = request.headers.get("sec-fetch-site") == "cross-site" and request.method != "GET"
    return cross_site or any(_host(v) not in allowed for v in named if v is not None)


def install(app: FastAPI, allowed_hosts: list[str]) -> None:
    allowed = frozenset(h.lower() for h in allowed_hosts)

    @app.middleware("http")
    async def _rate_limit(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        limiter = getattr(request.app.state, "rate_limiter", None)
        if limiter is not None and request.url.path.startswith("/api/"):
            who = request.client.host if request.client else "unknown"
            allowed, _remaining = await limiter.hit(f"api:{who}")
            if not allowed:
                return JSONResponse({"detail": "Too many requests; slow down", "code": "rate_limited"}, status_code=429,
                                    headers={"Retry-After": str(limiter.window_s)})  # fmt: skip
        return await call_next(request)

    @app.middleware("http")
    async def _only_this_computer(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if _foreign(request, allowed):
            return JSONResponse(
                {"detail": "AegisOps answers only to this computer", "code": "forbidden"}, status_code=403
            )
        return await call_next(request)

    @app.middleware("http")
    async def _request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _SAFE_ID.match(incoming) else secrets.token_hex(8)
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        route = request.scope.get("route")
        metrics.HTTP.labels(request.method, getattr(route, "path", "unmatched"), str(response.status_code)).observe(
            ms / 1000
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["Server-Timing"] = f"app;dur={ms:.1f}"
        for name, value in _HEADERS.items():
            response.headers.setdefault(name, value)
        if not request.url.path.startswith(_DOCS):
            response.headers.setdefault("Content-Security-Policy", _CSP)
        log.info(
            "request",
            extra={"request_id": request_id, "method": request.method, "path": request.url.path,
                   "status": response.status_code, "ms": round(ms, 1)},
        )  # fmt: skip
        return response
