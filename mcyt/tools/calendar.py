"""Publishing calendar across all channels: what is scheduled and what went out recently, with clashes and gaps."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import BaseModel, Field

from ..auth.store import load_accounts, resolve
from ..errors import YtError
from ._registry import tool
from .videos import yt_videos_list


class Slot(BaseModel):
    channel: str
    video_id: str
    title: str
    when: str
    state: str  # scheduled | published
    likely_short: bool


class Calendar(BaseModel):
    from_date: str
    to_date: str
    slots: list[Slot]
    clashes: list[str]
    empty_days: dict[str, list[str]]
    note: str


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


@tool(title="Publishing calendar (all channels)")
async def yt_calendar(
    channels: Annotated[list[str], Field(description="Aliases; empty = every channel.")] = [],  # noqa: B006
    days_ahead: Annotated[int, Field(ge=0, le=60, description="Scheduled videos up to this many days ahead.")] = 14,
    days_back: Annotated[int, Field(ge=0, le=30, description="Published videos from this many days back.")] = 7,
    clash_minutes: Annotated[int, Field(ge=0, le=1440, description="Flag two releases closer than this (any channels).")] = 60,
) -> Calendar:
    """One timeline of scheduled and recently published videos across your channels, sorted by time. Flags releases
    that collide (closer than clash_minutes) and days with nothing scheduled per channel. Reads the latest 50 uploads
    per channel: 2 quota units each."""
    aliases = [resolve(c).alias for c in channels] if channels else sorted(load_accounts())
    if not aliases:
        raise YtError("No channels added yet. Run `mcyt auth add <alias>`.")
    now = datetime.now(UTC)
    start, end = now - timedelta(days=days_back), now + timedelta(days=days_ahead)
    slots: list[Slot] = []
    for a in aliases:
        page = await yt_videos_list(channel=a, max_results=50)
        for v in page.videos:
            if v.privacy == "private" and v.publish_at:
                when, state = _ts(v.publish_at), "scheduled"
            elif v.privacy == "public" and v.published_at:
                when, state = _ts(v.published_at), "published"
            else:
                continue
            if start <= when <= end:
                slots.append(Slot(channel=a, video_id=v.video_id, title=v.title, when=when.isoformat(), state=state,
                                  likely_short=v.likely_short))
    slots.sort(key=lambda s: s.when)
    clashes = []
    for x, y in zip(slots, slots[1:], strict=False):
        gap = (_ts(y.when) - _ts(x.when)).total_seconds() / 60
        if clash_minutes and gap < clash_minutes:
            clashes.append(f"{x.when[:16]} '{x.channel}' and {y.when[:16]} '{y.channel}' are {gap:.0f} min apart")
    empty: dict[str, list[str]] = {}
    for a in aliases:
        days = {s.when[:10] for s in slots if s.channel == a and s.state == "scheduled"}
        future = [(now + timedelta(days=i)).date().isoformat() for i in range(1, days_ahead + 1)]
        empty[a] = [d for d in future if d not in days]
    return Calendar(from_date=start.date().isoformat(), to_date=end.date().isoformat(), slots=slots, clashes=clashes,
                    empty_days=empty, note="Times are UTC. Only the latest 50 uploads per channel are read.")
