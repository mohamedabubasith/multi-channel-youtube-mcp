"""Quota status and the audit log."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from ..auth.clients import project
from ..safety import audit
from ..safety import quota as q
from ._registry import Runtime, tool


class Bucket(BaseModel):
    used: int
    limit: int
    left: int


class QuotaStatus(BaseModel):
    day_pacific: str
    resets_at: str
    units: Bucket
    uploads: Bucket
    searches: Bucket
    note: str


@tool(title="Quota status", open_world=False)
async def yt_quota_status() -> QuotaStatus:
    """Show today's YouTube API quota for this server's Google Cloud project: units used and left (10,000 a day by
    default), uploads left (100 a day) and searches left (100 a day), and when it resets (midnight Pacific).
    All channels share one project's quota. Counts only calls made through this server."""
    s = q.status(project(), Runtime.settings.limits)
    return QuotaStatus(
        day_pacific=s["day_pacific"],
        resets_at=s["resets_at"],
        units=Bucket(**s["units"]),
        uploads=Bucket(**s["uploads"]),
        searches=Bucket(**s["searches"]),
        note="Cheap: list calls 1 unit. Writes usually 50. Captions 200-450. Search 1 call of its 100/day bucket.",
    )


class AuditEntry(BaseModel):
    ts: str
    channel: str
    method: str
    target: str
    units: int
    ok: bool
    detail: str


class History(BaseModel):
    entries: list[AuditEntry]


@tool(title="Change history", open_world=False)
async def yt_history(
    channel: Annotated[str, Field(description="Alias to filter by; empty for all channels.")] = "",
    limit: Annotated[int, Field(ge=1, le=500, description="How many entries, newest first.")] = 50,
) -> History:
    """Show the log of every change this server made on YouTube (uploads, edits, deletes, replies), newest first,
    with the quota each cost and whether it succeeded."""
    return History(entries=[AuditEntry(**e) for e in audit.recent(channel.strip().lower(), limit)])
