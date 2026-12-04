"""analytics: read-only statistics API over the analytics database.
The analytics-worker fills that database from the click stream."""
import logging

import psycopg
import redis
from fastapi import FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from psycopg.rows import dict_row

from .common import HOSTNAME, VERSION, add_metrics_middleware, env, env_int, pg_dsn, secret
from .schema import SCHEMA

SERVICE = "analytics"
STREAM = env("STREAM_NAME", "clicks")
GROUP = env("GROUP_NAME", "analytics")

logging.basicConfig(level=env("LOG_LEVEL", "INFO"), format="%(asctime)s analytics %(levelname)s %(message)s")
log = logging.getLogger("analytics")
BACKLOG = Gauge("click_stream_backlog", "Click events not yet processed by the worker")

r = redis.Redis(host=env("REDIS_HOST", "redis"), port=env_int("REDIS_PORT", 6379),
                password=secret("REDIS_PASSWORD") or None,
                decode_responses=True, socket_timeout=1, socket_connect_timeout=1)


def db():
    return psycopg.connect(pg_dsn(), row_factory=dict_row)


app = FastAPI(title="Snip analytics service", docs_url="/api/stats/docs",
              openapi_url="/api/stats/openapi.json")
add_metrics_middleware(app, SERVICE)


@app.on_event("startup")
def create_schema():
    with db() as conn:        # fail fast if the database is not reachable
        conn.execute(SCHEMA)
    log.info("schema ready")


def stream_state() -> dict:
    """Length of the stream and how far behind the worker group is."""
    try:
        length = r.xlen(STREAM)
        backlog, consumers = None, 0
        for g in r.xinfo_groups(STREAM):
            if g["name"] == GROUP:
                consumers = g["consumers"]
                lag = g.get("lag")
                backlog = (lag or 0) + g["pending"]
        if backlog is not None:
            BACKLOG.set(backlog)
        return {"redis": "ok", "stream_length": length, "backlog": backlog, "workers": consumers}
    except redis.ResponseError:      # stream does not exist yet: no clicks so far
        return {"redis": "ok", "stream_length": 0, "backlog": 0, "workers": 0}
    except redis.RedisError:
        return {"redis": "down", "stream_length": None, "backlog": None, "workers": None}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    try:
        with db() as conn:
            conn.execute("SELECT 1")
    except psycopg.Error:
        raise HTTPException(503, "database unreachable")
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    stream_state()
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/stats/_info")
def info():
    out = {"service": SERVICE, "host": HOSTNAME, "version": VERSION}
    try:
        with db() as conn:
            out["clicks_stored"] = conn.execute("SELECT count(*) AS n FROM clicks").fetchone()["n"]
        out["database"] = "ok"
    except psycopg.Error:
        out["database"] = "down"
    out.update(stream_state())
    return out


@app.get("/api/stats/summary")
def summary(codes: str = ""):
    """Total clicks for a comma-separated list of codes."""
    wanted = [c for c in codes.split(",") if c][:200]
    if not wanted:
        return {}
    with db() as conn:
        rows = conn.execute("SELECT code, sum(count) AS n FROM daily_clicks "
                            "WHERE code = ANY(%s) GROUP BY code", (wanted,)).fetchall()
    totals = {c: 0 for c in wanted}
    totals.update({row["code"]: int(row["n"]) for row in rows})
    return totals


@app.get("/api/stats/top")
def top(limit: int = 10):
    with db() as conn:
        rows = conn.execute("SELECT code, sum(count) AS clicks FROM daily_clicks GROUP BY code "
                            "ORDER BY clicks DESC LIMIT %s", (min(limit, 100),)).fetchall()
    return [{"code": row["code"], "clicks": int(row["clicks"])} for row in rows]


@app.get("/api/stats/{code}")
def link_stats(code: str, days: int = 14):
    days = max(1, min(days, 365))
    with db() as conn:
        daily = conn.execute(
            "WITH t AS (SELECT (now() AT TIME ZONE 'utc')::date AS utc_today) "
            "SELECT d::date AS day, coalesce(dc.count, 0) AS clicks FROM t, generate_series(utc_today - (%s - 1), utc_today, interval '1 day') d "
            "LEFT JOIN daily_clicks dc ON dc.code = %s AND dc.day = d::date ORDER BY day",
            (days, code)).fetchall()
        total = conn.execute("SELECT coalesce(sum(count), 0) AS n FROM daily_clicks WHERE code = %s",
                             (code,)).fetchone()["n"]
        referrers = conn.execute(
            "SELECT coalesce(nullif(referrer, ''), '(direct)') AS referrer, count(*) AS clicks "
            "FROM clicks WHERE code = %s GROUP BY 1 ORDER BY 2 DESC LIMIT 5", (code,)).fetchall()
        replicas = conn.execute(
            "SELECT served_by, count(*) AS clicks FROM clicks WHERE code = %s "
            "GROUP BY 1 ORDER BY 2 DESC", (code,)).fetchall()
    return {"code": code, "total": int(total),
            "daily": [{"day": d["day"].isoformat(), "clicks": int(d["clicks"])} for d in daily],
            "referrers": referrers,
            "served_by": replicas}


@app.delete("/internal/clicks")
def purge(older_than_days: int):
    """Used by the cleanup job: raw clicks are removed, daily totals are kept."""
    with db() as conn:
        n = conn.execute("DELETE FROM clicks WHERE ts < now() - make_interval(days => %s)",
                         (older_than_days,)).rowcount
    log.info("cleanup removed %s raw clicks older than %s days", n, older_than_days)
    return {"deleted": n}
