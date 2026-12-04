"""redirect: the hot path. Looks up a code in Redis, falls back to the links service,
answers with a 302 and publishes a click event to a Redis Stream."""
import json
import logging
import time
from datetime import datetime, timezone

import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from .common import HOSTNAME, VERSION, add_metrics_middleware, env, env_int, secret

SERVICE = "redirect"
LINKS_URL = env("LINKS_URL", "http://links:8000")
CACHE_TTL = env_int("CACHE_TTL_SECONDS", 60)
STREAM = env("STREAM_NAME", "clicks")
STREAM_MAXLEN = env_int("STREAM_MAXLEN", 100000)

logging.basicConfig(level=env("LOG_LEVEL", "INFO"), format="%(asctime)s redirect %(levelname)s %(message)s")
log = logging.getLogger("redirect")
logging.getLogger("httpx").setLevel(logging.WARNING)

REDIRECTS = Counter("redirects_total", "Redirect requests by outcome", ["result"])
CACHE = Counter("redirect_cache_total", "Cache lookups", ["result"])          # hit, miss, error
EVENTS = Counter("click_events_total", "Click events", ["result"])            # published, dropped

cache = aioredis.Redis(host=env("REDIS_HOST", "redis"), port=env_int("REDIS_PORT", 6379),
                       password=secret("REDIS_PASSWORD") or None,
                       decode_responses=True, socket_timeout=1, socket_connect_timeout=1)
http = httpx.AsyncClient(base_url=LINKS_URL, timeout=2.0)

app = FastAPI(title="Snip redirect service", docs_url=None, redoc_url=None)
add_metrics_middleware(app, SERVICE)


async def redis_ok() -> bool:
    try:
        return await cache.ping()
    except Exception:
        return False


async def links_ok() -> bool:
    try:
        return (await http.get("/healthz")).status_code == 200
    except httpx.HTTPError:
        return False


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    # Without the links service every cache miss fails, so we report not ready.
    if not await links_ok():
        raise HTTPException(503, "links service unreachable")
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/r/_info")
async def info():
    return {"service": SERVICE, "host": HOSTNAME, "version": VERSION,
            "redis": "ok" if await redis_ok() else "down",
            "links_service": "ok" if await links_ok() else "down",
            "cache_ttl_seconds": CACHE_TTL}


def page(status: int, title: str, text: str) -> HTMLResponse:
    html = (f"<!doctype html><title>{title}</title><body style='font-family:sans-serif;"
            f"max-width:40rem;margin:4rem auto'><h1>{title}</h1><p>{text}</p>"
            f"<p><a href='/'>Snip</a></p></body>")
    return HTMLResponse(html, status_code=status)


async def lookup(code: str) -> tuple[dict | None, str]:
    """Return (link or None, cache result)."""
    key = f"link:{code}"
    try:
        cached = await cache.get(key)
        if cached:
            CACHE.labels("hit").inc()
            return json.loads(cached), "HIT"
        CACHE.labels("miss").inc()
        result = "MISS"
    except Exception:
        CACHE.labels("error").inc()
        result = "BYPASS"          # Redis down: slower, but redirects keep working

    try:
        r = await http.get(f"/internal/links/{code}")
    except httpx.HTTPError as e:
        log.warning("links service unreachable: %s", e)
        raise HTTPException(503, "links service unreachable")
    if r.status_code == 404:
        return None, result
    r.raise_for_status()
    link = r.json()
    if result == "MISS":
        try:
            await cache.set(key, json.dumps(link), ex=CACHE_TTL)
        except Exception:
            pass
    return link, result


async def publish_click(code: str, request: Request):
    event = {"code": code, "ts": datetime.now(timezone.utc).isoformat(),
             "referrer": request.headers.get("referer", "")[:300],
             "user_agent": request.headers.get("user-agent", "")[:300],
             "served_by": HOSTNAME}
    try:
        await cache.xadd(STREAM, event, maxlen=STREAM_MAXLEN, approximate=True)
        EVENTS.labels("published").inc()
    except Exception:
        EVENTS.labels("dropped").inc()
        log.warning("click on %s not counted: Redis unavailable", code)


@app.get("/r/{code}")
async def follow(code: str, request: Request):
    try:
        link, cache_result = await lookup(code)
    except HTTPException:
        REDIRECTS.labels("error").inc()
        return page(503, "Try again in a moment", "The link service is not reachable right now.")
    if link is None:
        REDIRECTS.labels("not_found").inc()
        return page(404, "Link not found", f"There is no short link <code>{code}</code>.")
    if link.get("expires_at") and datetime.fromisoformat(link["expires_at"]) < datetime.now(timezone.utc):
        REDIRECTS.labels("expired").inc()
        return page(410, "Link expired", f"The link <code>{code}</code> has expired.")
    await publish_click(code, request)
    REDIRECTS.labels("ok").inc()
    return RedirectResponse(link["target_url"], status_code=302, headers={"X-Cache": cache_result})
