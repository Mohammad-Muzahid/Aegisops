"""One image, four roles (SERVICE_NAME): api-gateway, payment-service, user-service, notification-service.

    api-gateway  /checkout → user-service /me, payment-service /pay, notification-service /notify
                 /login    → user-service /login
Faults (from the controller) change real behaviour: held DB connections exhaust the pool, pg_sleep slows
queries, retained buffers grow memory, a tmpfs volume fills up, Redis becomes unreachable, a bad config or
version breaks payments, a rotated key breaks authentication, a slow dependency causes timeouts.
"""

import asyncio
import os
import random
import time
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from simsvc import telemetry as t
from simsvc.state import SERVICE, SimState

log = t.setup()
sim = SimState()
app = FastAPI(title=SERVICE)
URLS = {name: f"http://{name}:8000" for name in ("payment-service", "user-service", "notification-service")}
DATA = Path(os.environ.get("DATA_DIR", "/data"))
retained: list[bytes] = []
pool: asyncpg.Pool | None = None
POOL_SIZE = int(os.environ.get("DB_POOL_SIZE", "10"))
waiting = 0
background: set[asyncio.Task[None]] = set()  # keep references so tasks are not garbage collected

if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,health")
    HTTPXClientInstrumentor().instrument()
    AsyncPGInstrumentor().instrument()


async def make_pool() -> None:
    global pool
    if os.environ.get("DATABASE_URL"):
        pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=1, max_size=POOL_SIZE)
        async with pool.acquire() as c:
            await c.execute(
                "CREATE TABLE IF NOT EXISTS payments (id serial primary key, amount numeric, at timestamptz default now())"
            )
        t.POOL_MAX.labels(SERVICE).set(POOL_SIZE)


async def restart() -> None:
    """What a restart clears: retained memory, temporary files, the connection pool."""
    retained.clear()
    for f in DATA.glob("spool-*"):
        f.unlink(missing_ok=True)
    if pool is not None:
        pool.terminate()
        await make_pool()


@app.on_event("startup")
async def startup() -> None:
    sim.on_restart.append(restart)
    for _ in range(30):
        try:
            await make_pool()
            break
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(2)
    background.add(asyncio.create_task(sim.poll()))
    background.add(asyncio.create_task(gauges()))
    log.info("service started")


async def gauges() -> None:
    while True:
        t.INFO.clear()
        t.INFO.labels(SERVICE, sim.version).set(1)
        if pool is not None:
            t.POOL_IN_USE.labels(SERVICE).set(pool.get_size() - pool.get_idle_size())
            t.POOL_WAITING.labels(SERVICE).set(waiting)
        t.LEAK.labels(SERVICE).set(sum(len(b) for b in retained))
        try:
            st = os.statvfs(DATA)
            t.DISK.labels(SERVICE).set(1 - st.f_bavail / st.f_blocks)
        except OSError:
            pass
        await asyncio.sleep(2)


@app.middleware("http")
async def observe(request: Request, call_next: Any) -> Response:
    route = request.url.path
    if route in ("/metrics", "/health"):
        return await call_next(request)
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "unknown")
    t.CLIENT_REQ.labels(SERVICE, ip).inc()
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        log.error(f"unhandled error on {route}: {type(exc).__name__}: {exc}", extra={"route": route, "status": 500})
        response = JSONResponse({"error": "internal error"}, status_code=500)
    t.LATENCY.labels(SERVICE, route).observe(time.perf_counter() - start)
    t.REQUESTS.labels(SERVICE, route, str(response.status_code)).inc()
    return response


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"service": SERVICE, "version": sim.version, "status": "ok"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------- api-gateway
async def _call(client: httpx.AsyncClient, method: str, url: str, **kw: Any) -> httpx.Response:
    name = url.split("//")[1].split(":", maxsplit=1)[0]
    try:
        return await client.request(method, url, **kw)
    except httpx.TimeoutException:
        log.error(f"upstream {name} timeout after {kw.get('timeout', 3)}s", extra={"status": 504})
        raise


@app.post("/checkout")
async def checkout(request: Request) -> JSONResponse:
    ip = request.headers.get("x-forwarded-for", "unknown")
    headers = {"authorization": request.headers.get("authorization", ""), "x-forwarded-for": ip}
    async with httpx.AsyncClient() as client:
        try:
            me = await _call(client, "GET", f"{URLS['user-service']}/me", headers=headers, timeout=3)
            if me.status_code != 200:
                log.warning(
                    f"checkout refused: user-service returned {me.status_code}", extra={"status": me.status_code}
                )
                return JSONResponse({"error": "user lookup failed"}, status_code=me.status_code)
            pay = await _call(
                client,
                "POST",
                f"{URLS['payment-service']}/pay",
                json={"amount": round(random.uniform(5, 500), 2)},
                timeout=5,
            )
            if pay.status_code != 200:
                log.error(f"checkout failed: payment-service returned {pay.status_code}", extra={"status": 502})
                return JSONResponse({"error": "payment failed"}, status_code=502)
            note = await _call(
                client, "POST", f"{URLS['notification-service']}/notify", json={"user": me.json()["user"]}, timeout=3
            )
            if note.status_code != 200:
                log.warning(f"notification-service returned {note.status_code}; receipt not sent")
        except httpx.TimeoutException:
            return JSONResponse({"error": "upstream timeout"}, status_code=504)
        except httpx.HTTPError as exc:
            log.error(f"upstream unavailable: {exc}", extra={"status": 503})
            return JSONResponse({"error": "upstream unavailable"}, status_code=503)
    return JSONResponse({"status": "paid"})


@app.post("/login")
async def login(request: Request) -> JSONResponse:
    body = await request.json()
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{URLS['user-service']}/login",
            json=body,
            headers={"x-forwarded-for": request.headers.get("x-forwarded-for", "unknown")},
            timeout=3,
        )
    return JSONResponse(r.json(), status_code=r.status_code)


# ---------------------------------------------------------------- payment-service
@app.post("/pay")
async def pay(request: Request) -> JSONResponse:
    global waiting
    body = await request.json()
    amount = float(body.get("amount", 0))
    if sim.fault("memory_leak"):
        if sum(len(b) for b in retained) < 400 * 1024 * 1024:  # capped: the simulation never takes the host down
            retained.append(bytes(1024 * 1024))
        if sum(len(b) for b in retained) > 350 * 1024 * 1024:
            log.error("MemoryError: cannot allocate buffer for payment batch (out of memory)")
            return JSONResponse({"error": "out of memory"}, status_code=500)
    provider = sim.config.get("PAYMENT_PROVIDER_URL", "https://psp.internal")
    if ".invalid" in provider:
        log.error(f"configuration error: invalid configuration PAYMENT_PROVIDER_URL={provider} (version {sim.version})")
        return JSONResponse({"error": "configuration error"}, status_code=500)
    if sim.version.startswith("2.4") and amount > 100:  # code regression shipped in 2.4.x
        log.error(f"ValueError: amount must be positive (got {-amount}) in apply_discount, version {sim.version}")
        return JSONResponse({"error": "internal error"}, status_code=500)
    if pool is None:
        return JSONResponse({"error": "no database"}, status_code=503)
    waiting += 1
    try:
        conn = await pool.acquire(timeout=2)
    except TimeoutError:
        log.error(f"QueuePool limit of size {POOL_SIZE} reached: connection pool exhausted, timed out after 2s")
        return JSONResponse({"error": "database busy"}, status_code=503)
    finally:
        waiting -= 1
    try:
        async with conn.transaction():
            if f := sim.fault("db_connection_exhaustion"):
                await conn.execute("SELECT 1")
                await asyncio.sleep(float(f.get("hold_s", 8)))  # transaction left open: connection held
            if sim.fault("slow_query"):
                await conn.execute("SELECT pg_sleep(1.5)")
                log.warning("slow query: INSERT INTO payments took 1.5s (statement waiting on missing index)")
            await conn.execute("INSERT INTO payments(amount) VALUES($1)", amount)
    except asyncpg.PostgresError as exc:
        log.error(f"database error: {exc}")
        return JSONResponse({"error": "database error"}, status_code=500)
    finally:
        await pool.release(conn)
    return JSONResponse({"paid": amount})


# ---------------------------------------------------------------- user-service
_redis: aioredis.Redis | None = None


def redis_client() -> aioredis.Redis:
    global _redis
    host = "redis-unreachable" if sim.fault("redis_failure") else os.environ.get("REDIS_HOST", "redis")
    if _redis is None or _redis.connection_pool.connection_kwargs.get("host") != host:
        _redis = aioredis.Redis(host=host, port=6379, socket_connect_timeout=1, socket_timeout=1)
    return _redis


def _client_ip(request: Request) -> str:
    return request.headers.get("x-forwarded-for", "unknown")


@app.get("/me")
async def me(request: Request) -> JSONResponse:
    token = request.headers.get("authorization", "")
    if sim.fault("auth_failure") or not token.startswith("Bearer user-"):
        t.AUTH_FAIL.labels(SERVICE, _client_ip(request)).inc()
        log.warning(
            "authentication failed: invalid token signature verification failed (key id k2 unknown)",
            extra={"client_ip": _client_ip(request), "status": 401},
        )
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    user = token.removeprefix("Bearer ")
    try:
        await redis_client().set(f"session:{user}", "1", ex=60)
        t.REDIS_UP.labels(SERVICE).set(1)
    except (aioredis.ConnectionError, aioredis.TimeoutError, OSError) as exc:
        t.REDIS_UP.labels(SERVICE).set(0)
        log.error(f"redis connection error: {exc}")
        return JSONResponse({"error": "session store unavailable"}, status_code=503)
    return JSONResponse({"user": user})


@app.post("/login")  # same path on user-service: role decides which handler runs (see ROUTES below)
async def user_login(request: Request) -> JSONResponse:
    body = await request.json()
    if body.get("password") != "correct-horse":
        t.AUTH_FAIL.labels(SERVICE, _client_ip(request)).inc()
        log.warning(
            f"authentication failed for {body.get('user')!r}", extra={"client_ip": _client_ip(request), "status": 401}
        )
        return JSONResponse({"error": "invalid credentials"}, status_code=401)
    return JSONResponse({"token": f"user-{body.get('user')}"})


# ---------------------------------------------------------------- notification-service
@app.post("/notify")
async def notify(request: Request) -> JSONResponse:
    if f := sim.fault("dependency_timeout"):
        await asyncio.sleep(float(f.get("delay_s", 6)))
    if sim.fault("disk_exhaustion"):
        try:
            with open(DATA / f"spool-{time.time_ns()}", "wb") as fh:
                fh.write(os.urandom(2 * 1024 * 1024))
        except OSError as exc:
            log.error(f"failed to spool notification: {exc}")
            return JSONResponse({"error": "spool failed"}, status_code=500)
    return JSONResponse({"sent": True})


# keep only the routes that belong to this role
ROUTES = {
    "api-gateway": {"/checkout", "/login"},
    "payment-service": {"/pay"},
    "user-service": {"/me", "/login"},
    "notification-service": {"/notify"},
}
keep = ROUTES.get(SERVICE, set()) | {"/health", "/metrics", "/openapi.json", "/docs"}
app.router.routes = [
    r
    for r in app.router.routes
    if getattr(r, "path", "") in keep
    and not (
        getattr(r, "path", "") == "/login"
        and getattr(r, "endpoint", None) is (user_login if SERVICE == "api-gateway" else login)
    )
]
