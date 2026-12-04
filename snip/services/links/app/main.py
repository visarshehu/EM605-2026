"""links: creates, lists and deletes short links. The only service that owns link data."""
import logging
import re
import secrets
import string
from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from .common import HOSTNAME, VERSION, add_metrics_middleware, env, env_int, pg_dsn

SERVICE = "links"
CODE_LENGTH = env_int("CODE_LENGTH", 6)
DEFAULT_EXPIRY_DAYS = env_int("DEFAULT_EXPIRY_DAYS", 0)   # 0 means links never expire
ALPHABET = string.ascii_letters + string.digits
CODE_RE = re.compile(r"^[A-Za-z0-9-]{3,32}$")

logging.basicConfig(level=env("LOG_LEVEL", "INFO"), format="%(asctime)s links %(levelname)s %(message)s")
log = logging.getLogger("links")
LINKS_CREATED = Counter("links_created_total", "Short links created")

SCHEMA = """
CREATE TABLE IF NOT EXISTS links (
    code        TEXT PRIMARY KEY,
    target_url  TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ
);
"""


def db():
    return psycopg.connect(pg_dsn(), row_factory=dict_row)


app = FastAPI(title="Snip links service", docs_url="/api/links/docs",
              openapi_url="/api/links/openapi.json")
add_metrics_middleware(app, SERVICE)


@app.on_event("startup")
def create_schema():
    # Fail fast: if the database is not reachable the process exits and the
    # platform (Compose restart policy, Kubernetes) has to deal with it.
    with db() as conn:
        conn.execute(SCHEMA)
    log.info("schema ready, code length %s, default expiry %s days", CODE_LENGTH, DEFAULT_EXPIRY_DAYS)


def to_json(row):
    return {
        "code": row["code"],
        "target_url": row["target_url"],
        "created_at": row["created_at"].isoformat(),
        "expires_at": row["expires_at"].isoformat() if row["expires_at"] else None,
    }


class LinkIn(BaseModel):
    target_url: str = Field(..., max_length=2048)
    custom_code: str | None = None
    expires_in_days: int | None = Field(None, ge=0, le=3650)


# ---------- health, readiness, metrics (not exposed through the gateway) ----------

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
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------- public API, routed by the gateway under /api/links ----------

@app.get("/api/links/_info")
def info():
    try:
        with db() as conn:
            n = conn.execute("SELECT count(*) AS n FROM links").fetchone()["n"]
        db_status = "ok"
    except psycopg.Error:
        n, db_status = None, "down"
    return {"service": SERVICE, "host": HOSTNAME, "version": VERSION,
            "database": db_status, "links": n, "code_length": CODE_LENGTH}


@app.get("/api/links")
def list_links(limit: int = 50):
    with db() as conn:
        rows = conn.execute("SELECT * FROM links ORDER BY created_at DESC LIMIT %s",
                            (min(limit, 200),)).fetchall()
    return [to_json(r) for r in rows]


@app.post("/api/links", status_code=201)
def create_link(body: LinkIn):
    url = body.target_url.strip()
    if not re.match(r"^https?://", url):
        raise HTTPException(422, "target_url must start with http:// or https://")
    days = body.expires_in_days if body.expires_in_days is not None else DEFAULT_EXPIRY_DAYS
    expires = datetime.now(timezone.utc) + timedelta(days=days) if days else None

    if body.custom_code:
        if not CODE_RE.match(body.custom_code):
            raise HTTPException(422, "custom code: 3 to 32 letters, digits or dashes")
        candidates = [body.custom_code]
    else:
        candidates = ["".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH)) for _ in range(5)]

    with db() as conn:
        for code in candidates:
            row = conn.execute(
                "INSERT INTO links (code, target_url, expires_at) VALUES (%s, %s, %s) "
                "ON CONFLICT (code) DO NOTHING RETURNING *", (code, url, expires)).fetchone()
            if row:
                LINKS_CREATED.inc()
                log.info("created %s -> %s", code, url)
                return to_json(row)
    raise HTTPException(409, "code already taken")


@app.get("/api/links/{code}")
def get_link(code: str):
    with db() as conn:
        row = conn.execute("SELECT * FROM links WHERE code = %s", (code,)).fetchone()
    if not row:
        raise HTTPException(404, "no such link")
    return to_json(row)


@app.delete("/api/links/{code}", status_code=204)
def delete_link(code: str):
    with db() as conn:
        if conn.execute("DELETE FROM links WHERE code = %s", (code,)).rowcount == 0:
            raise HTTPException(404, "no such link")
    return Response(status_code=204)


# ---------- internal API, used by other services only (the gateway does not route /internal) ----------

@app.get("/internal/links/{code}")
def resolve(code: str):
    """Used by the redirect service on a cache miss."""
    return get_link(code)


@app.delete("/internal/expired")
def delete_expired():
    """Used by the cleanup job."""
    with db() as conn:
        n = conn.execute("DELETE FROM links WHERE expires_at IS NOT NULL AND expires_at < now()").rowcount
    log.info("cleanup removed %s expired links", n)
    return {"deleted": n}
