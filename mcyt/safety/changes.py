"""Preview, apply and undo for edits: a change stores the body before and after, so it can be shown as a diff,
applied later, and reversed. Before applying, the live resource is re-read; if someone changed it since the preview,
the change is refused instead of overwriting their edit."""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..errors import YtError
from .state import db


@dataclass
class Change:
    id: str
    channel: str
    resource: str
    target: str
    part: str
    before: dict
    after: dict
    summary: str
    status: str
    ts: str = ""
    applied_at: str = ""


def diff(before: dict, after: dict, prefix: str = "") -> list[dict[str, Any]]:
    """Field-level differences between two nested dicts, as [{field, before, after}]."""
    out = []
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        name = f"{prefix}{k}"
        if isinstance(a, dict) and isinstance(b, dict):
            out.extend(diff(a, b, name + "."))
        elif a != b:
            out.append({"field": name, "before": a, "after": b})
    return out


def plan(channel: str, resource: str, target: str, part: str, before: dict, after: dict) -> Change:
    changes = diff(before, after)
    if not changes:
        raise YtError("Nothing would change: the new values are the same as the current ones.")
    summary = ", ".join(c["field"] for c in changes)
    c = Change(secrets.token_hex(4), channel, resource, target, part, before, after, summary, "planned")
    db().execute(
        "INSERT INTO changes(id, channel, resource, target, part, before, after, summary, status) VALUES(?,?,?,?,?,?,?,?,?)",
        (c.id, channel, resource, target, part, json.dumps(before), json.dumps(after), summary, c.status),
    )
    return c


def get(change_id: str) -> Change:
    row = (
        db()
        .execute(
            "SELECT id, channel, resource, target, part, before, after, summary, status, ts, applied_at FROM changes WHERE id=?",
            (change_id.strip(),),
        )
        .fetchone()
    )
    if not row:
        raise YtError(f"No change with id '{change_id}'. Plan one first (for example yt_video_update).")
    return Change(
        row[0], row[1], row[2], row[3], row[4], json.loads(row[5]), json.loads(row[6]), row[7], row[8], row[9], row[10]
    )


def mark(change_id: str, status: str) -> None:
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    db().execute("UPDATE changes SET status=?, applied_at=? WHERE id=?", (status, now, change_id))


def recent(channel: str = "", limit: int = 20) -> list[Change]:
    q, args = "SELECT id FROM changes", ()
    if channel:
        q, args = q + " WHERE channel=?", (channel,)
    rows = db().execute(q + " ORDER BY ts DESC, rowid DESC LIMIT ?", (*args, limit)).fetchall()
    return [get(r[0]) for r in rows]
