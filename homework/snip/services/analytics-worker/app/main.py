"""analytics-worker: reads click events from the Redis Stream as part of a consumer
group and writes them to the analytics database. Run several copies to share the work."""
import logging
import signal
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg
import redis
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from .common import HOSTNAME, env, env_int, pg_dsn, secret
from .schema import SCHEMA

STREAM = env("STREAM_NAME", "clicks")
GROUP = env("GROUP_NAME", "analytics")
CONSUMER = HOSTNAME                                  # one consumer per container or Pod
BATCH_SIZE = env_int("BATCH_SIZE", 100)
DELAY_MS = env_int("PROCESSING_DELAY_MS", 0)         # simulate a slow worker (per event)
CLAIM_IDLE_MS = env_int("CLAIM_IDLE_MS", 60000)      # take over events a dead worker left behind
PORT = env_int("PORT", 8001)

logging.basicConfig(level=env("LOG_LEVEL", "INFO"), format="%(asctime)s worker %(levelname)s %(message)s")
log = logging.getLogger("worker")
PROCESSED = Counter("worker_events_processed_total", "Click events written to the database")
FAILURES = Counter("worker_failures_total", "Errors while processing a batch")

r = redis.Redis(host=env("REDIS_HOST", "redis"), port=env_int("REDIS_PORT", 6379),
                password=secret("REDIS_PASSWORD") or None, decode_responses=True,
                socket_timeout=10, socket_connect_timeout=2)
state = {"last_loop": time.time(), "running": True}


# ---------- tiny HTTP server for /healthz, /readyz and /metrics ----------

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            alive = time.time() - state["last_loop"] < 60       # main loop is not stuck
            self.reply(200 if alive else 503, b"ok" if alive else b"stuck")
        elif self.path == "/readyz":
            try:
                r.ping()
                with psycopg.connect(pg_dsn()) as conn:
                    conn.execute("SELECT 1")
                self.reply(200, b"ready")
            except Exception:
                self.reply(503, b"dependencies unreachable")
        elif self.path == "/metrics":
            self.reply(200, generate_latest(), CONTENT_TYPE_LATEST)
        else:
            self.reply(404, b"not found")

    def reply(self, code, body, ctype="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def ensure_group():
    try:
        r.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
        log.info("created consumer group %s on stream %s", GROUP, STREAM)
    except redis.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


def store(conn, messages):
    with conn.transaction():
        for _id, ev in messages:
            ts = datetime.fromisoformat(ev["ts"])
            conn.execute("INSERT INTO clicks (code, ts, referrer, user_agent, served_by) "
                         "VALUES (%s, %s, %s, %s, %s)",
                         (ev["code"], ts, ev.get("referrer"), ev.get("user_agent"), ev.get("served_by")))
            conn.execute("INSERT INTO daily_clicks (code, day, count) VALUES (%s, %s, 1) "
                         "ON CONFLICT (code, day) DO UPDATE SET count = daily_clicks.count + 1",
                         (ev["code"], ts.date()))
            if DELAY_MS:
                time.sleep(DELAY_MS / 1000)
    r.xack(STREAM, GROUP, *[m[0] for m in messages])
    PROCESSED.inc(len(messages))


def main():
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever,
                     daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: state.update(running=False))

    conn = psycopg.connect(pg_dsn(), autocommit=True)   # fail fast if the database is down
    conn.execute(SCHEMA)
    ensure_group()
    log.info("consumer %s in group %s, batch %s, delay %s ms", CONSUMER, GROUP, BATCH_SIZE, DELAY_MS)

    while state["running"]:
        state["last_loop"] = time.time()
        try:
            # first, events another worker read but never acknowledged (it crashed)
            _, claimed, *_ = r.xautoclaim(STREAM, GROUP, CONSUMER, min_idle_time=CLAIM_IDLE_MS,
                                          start_id="0-0", count=BATCH_SIZE)
            if claimed:
                log.info("claimed %s abandoned events", len(claimed))
                store(conn, claimed)
            # then new events
            resp = r.xreadgroup(GROUP, CONSUMER, {STREAM: ">"}, count=BATCH_SIZE, block=5000)
            for _stream, messages in resp or []:
                store(conn, messages)
                log.info("stored %s events", len(messages))
        except redis.ResponseError as e:
            if "NOGROUP" in str(e):          # stream was deleted, for example Redis restarted
                ensure_group()
                continue
            FAILURES.inc(); log.warning("redis error: %s", e); time.sleep(2)
        except redis.RedisError as e:
            FAILURES.inc(); log.warning("redis unavailable: %s", e); time.sleep(2)
        except psycopg.OperationalError as e:
            FAILURES.inc(); log.warning("database unavailable: %s", e); time.sleep(2)
            try:
                conn = psycopg.connect(pg_dsn(), autocommit=True)
            except psycopg.Error:
                pass
    log.info("stopping: SIGTERM received")


if __name__ == "__main__":
    main()
