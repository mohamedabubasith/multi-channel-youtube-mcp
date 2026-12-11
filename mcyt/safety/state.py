"""The local SQLite database: quota ledger and audit log (more tables come with later features)."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from ..config import data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS quota (
    day TEXT NOT NULL,          -- Pacific-time date; YouTube resets quota at midnight PT
    project TEXT NOT NULL,      -- OAuth client id (not secret) = one Google Cloud project
    bucket TEXT NOT NULL,       -- units | uploads | searches
    used INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, project, bucket)
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    channel TEXT NOT NULL,
    method TEXT NOT NULL,       -- API method, e.g. videos.update
    target TEXT NOT NULL DEFAULT '',
    units INTEGER NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""

_conn_lock = threading.Lock()
_write_lock = threading.Lock()
_conns: dict[Path, sqlite3.Connection] = {}


def db() -> sqlite3.Connection:
    """One connection per database path, shared across threads (calls run in worker threads)."""
    path = data_dir() / "state.db"
    with _conn_lock:
        conn = _conns.get(path)
        if conn is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            _conns[path] = conn
        return conn


def lock() -> threading.Lock:
    """Serialises check-then-write sequences (quota). Separate from the connection lock, so no deadlock."""
    return _write_lock
