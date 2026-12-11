"""Append-only audit log of every YouTube write this server makes."""

from __future__ import annotations

from .state import db


def record(channel: str, method: str, *, target: str = "", units: int = 0, ok: bool, detail: str = "") -> None:
    db().execute(
        "INSERT INTO audit(channel, method, target, units, ok, detail) VALUES(?,?,?,?,?,?)",
        (channel, method, target, units, int(ok), detail[:2000]),
    )


def recent(channel: str = "", limit: int = 50) -> list[dict]:
    q = "SELECT ts, channel, method, target, units, ok, detail FROM audit"
    args: tuple = ()
    if channel:
        q += " WHERE channel=?"
        args = (channel,)
    q += " ORDER BY id DESC LIMIT ?"
    rows = db().execute(q, (*args, max(1, min(limit, 500)))).fetchall()
    keys = ("ts", "channel", "method", "target", "units", "ok", "detail")
    return [dict(zip(keys, r, strict=True)) | {"ok": bool(r[5])} for r in rows]
