"""SQLite helpers. The DB path comes from the DB_PATH env var so it can point
at a mounted Azure Files share (e.g. /data/app.db) in the cloud."""
import os
import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS links (
    code       TEXT PRIMARY KEY,
    url        TEXT NOT NULL,
    clicks     INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""


def get_db_path() -> str:
    return os.getenv("DB_PATH", "./data/app.db")


@contextmanager
def get_conn():
    conn = sqlite3.connect(get_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    path = os.path.abspath(get_db_path())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with get_conn() as conn:
        # WAL allows readers during writes and is what Litestream requires.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
