"""Schema of the analytics database. Used by both analytics and analytics-worker,
which together form the analytics part of the system and share this database."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS clicks (
    id          BIGSERIAL PRIMARY KEY,
    code        TEXT NOT NULL,
    ts          TIMESTAMPTZ NOT NULL,
    referrer    TEXT,
    user_agent  TEXT,
    served_by   TEXT
);
CREATE INDEX IF NOT EXISTS clicks_code_ts ON clicks (code, ts);
CREATE TABLE IF NOT EXISTS daily_clicks (
    code   TEXT NOT NULL,
    day    DATE NOT NULL,
    count  BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (code, day)
);
"""
