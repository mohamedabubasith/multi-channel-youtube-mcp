"""The local SQLite database: quota ledger, audit log, planned changes (preview/apply/undo), upload fingerprints
and comment replies (no double replies)."""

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
CREATE TABLE IF NOT EXISTS changes (
    id TEXT PRIMARY KEY,        -- short id the AI passes to yt_changes_apply / yt_changes_undo
    ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    channel TEXT NOT NULL,
    resource TEXT NOT NULL,     -- videos | playlists
    target TEXT NOT NULL,       -- resource id
    part TEXT NOT NULL,         -- parts sent with update
    before TEXT NOT NULL,       -- JSON body before the change (what undo restores)
    after TEXT NOT NULL,        -- JSON body to send
    summary TEXT NOT NULL,
    status TEXT NOT NULL,       -- planned | applied | undone | failed
    applied_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    channel TEXT NOT NULL,
    video_id TEXT NOT NULL,
    title TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    frames TEXT NOT NULL DEFAULT '',  -- perceptual frame hashes, space separated hex
    duration_s REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS uploads_sha ON uploads(sha256);
CREATE TABLE IF NOT EXISTS ab_tests (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    channel TEXT NOT NULL,
    video_id TEXT NOT NULL,
    variants TEXT NOT NULL,     -- JSON [{title, thumbnail}]
    days_each INTEGER NOT NULL,
    windows TEXT NOT NULL,      -- JSON [{variant, start}] in the order they ran
    ended_at TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,       -- running | scoring | done | stopped
    winner INTEGER NOT NULL DEFAULT -1,
    result TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS websub_seen (
    video_id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE IF NOT EXISTS replies (
    thread_id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    comment_id TEXT NOT NULL,
    ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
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


def purge_channel(alias: str) -> int:
    """Delete locally stored data for one channel (audit/history/uploads/replies/ab tests/websub). Returns rows deleted."""
    conn = db()
    total = 0
    for table in ("audit", "changes", "uploads", "replies", "ab_tests", "websub_seen"):
        cur = conn.execute(f"DELETE FROM {table} WHERE channel=?", (alias,))  # noqa: S608 - fixed table names
        total += cur.rowcount if cur.rowcount != -1 else 0
    return total


def prune_older_than(days: int = 30) -> int:
    """Delete local YouTube-derived records older than N days (retention hygiene)."""
    conn = db()
    total = 0
    cutoff = f"-{int(days)} days"
    for table, _ts_col in (
        ("audit", "ts"),
        ("changes", "ts"),
        ("uploads", "ts"),
        ("replies", "ts"),
        ("websub_seen", "ts"),
    ):
        cur = conn.execute(
            f"DELETE FROM {table} WHERE ts < strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)",  # noqa: S608
            (cutoff,),
        )
        total += cur.rowcount if cur.rowcount != -1 else 0
    # A/B tests: keep running/recent ones; remove old finished records.
    cur = conn.execute(
        "DELETE FROM ab_tests WHERE ended_at != '' AND ended_at < strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)",
        (cutoff,),
    )
    total += cur.rowcount if cur.rowcount != -1 else 0
    return total
