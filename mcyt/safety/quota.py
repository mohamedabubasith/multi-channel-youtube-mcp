"""YouTube Data API quota: the official cost of every method and a local ledger per Google Cloud project.

Costs from https://developers.google.com/youtube/v3/determine_quota_cost (page updated 2026-12-03).
videos.insert and search.list are counted in their own buckets of 100 calls a day, 1 unit each.
Quota resets at midnight Pacific time.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..config import Limits
from ..errors import QuotaError
from .state import db, lock

PT = ZoneInfo("America/Los_Angeles")

COST: dict[str, int] = {
    "activities.list": 1,
    "captions.list": 50,
    "captions.insert": 400,
    "captions.update": 450,
    "captions.delete": 50,
    "captions.download": 200,
    "channelBanners.insert": 50,
    "channels.list": 1,
    "channels.update": 50,
    "channelSections.list": 1,
    "channelSections.insert": 50,
    "channelSections.update": 50,
    "channelSections.delete": 50,
    "comments.list": 1,
    "comments.insert": 50,
    "comments.update": 50,
    "comments.setModerationStatus": 50,
    "comments.delete": 50,
    "commentThreads.list": 1,
    "commentThreads.insert": 50,
    "commentThreads.update": 50,
    "i18nLanguages.list": 1,
    "i18nRegions.list": 1,
    "liveBroadcasts.bind": 1,
    "liveBroadcasts.delete": 1,
    "liveBroadcasts.insert": 1,
    "liveBroadcasts.insertCuepoint": 1,
    "liveBroadcasts.list": 1,
    "liveBroadcasts.transition": 1,
    "liveBroadcasts.update": 1,
    "liveChatBans.delete": 200,
    "liveChatBans.insert": 200,
    "liveChatMessages.delete": 20,
    "liveChatMessages.insert": 20,
    "liveChatMessages.list": 5,
    "liveChatModerators.delete": 200,
    "liveChatModerators.insert": 200,
    "liveChatModerators.list": 50,
    "liveStreams.delete": 1,
    "liveStreams.insert": 1,
    "liveStreams.list": 1,
    "liveStreams.update": 1,
    "members.list": 1,
    "membershipsLevels.list": 1,
    "playlistImages.list": 1,
    "playlistImages.insert": 50,
    "playlistImages.update": 50,
    "playlistImages.delete": 50,
    "playlistItems.list": 1,
    "playlistItems.insert": 50,
    "playlistItems.update": 50,
    "playlistItems.delete": 50,
    "playlists.list": 1,
    "playlists.insert": 50,
    "playlists.update": 50,
    "playlists.delete": 50,
    "search.list": 1,
    "subscriptions.list": 1,
    "subscriptions.insert": 50,
    "subscriptions.delete": 50,
    "superChatEvents.list": 1,
    "thumbnails.set": 50,
    "videoAbuseReportReasons.list": 1,
    "videoCategories.list": 1,
    "videos.list": 1,
    "videos.insert": 1,
    "videos.update": 50,
    "videos.rate": 50,
    "videos.getRating": 1,
    "videos.reportAbuse": 50,
    "videos.delete": 50,
    "watermarks.set": 50,
    "watermarks.unset": 50,
}

# Methods with their own daily bucket (calls, not units).
BUCKET = {"videos.insert": "uploads", "search.list": "searches"}


def cost(method: str) -> int:
    if method not in COST:
        raise KeyError(f"No quota cost known for {method}")
    return COST[method]


def pt_day(now: datetime | None = None) -> str:
    return (now or datetime.now(PT)).astimezone(PT).date().isoformat()


def next_reset(now: datetime | None = None) -> datetime:
    now = (now or datetime.now(PT)).astimezone(PT)
    return datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), PT)


def _limit(limits: Limits, bucket: str) -> int:
    return {"units": limits.units, "uploads": limits.uploads, "searches": limits.searches}[bucket]


def used(project: str, bucket: str = "units", day: str | None = None) -> int:
    row = (
        db()
        .execute("SELECT used FROM quota WHERE day=? AND project=? AND bucket=?", (day or pt_day(), project, bucket))
        .fetchone()
    )
    return row[0] if row else 0


def charge(project: str, method: str, limits: Limits, *, n: int = 1) -> int:
    """Check and record the cost of ``n`` calls of ``method`` before making them. Returns units charged."""
    bucket = BUCKET.get(method, "units")
    amount = cost(method) * n
    day = pt_day()
    with lock():
        have = used(project, bucket, day)
        limit = _limit(limits, bucket)
        if have + amount > limit:
            raise QuotaError(
                f"Daily {bucket} quota would be exceeded for this Google Cloud project: "
                f"{have} used + {amount} needed > {limit}. It resets at {next_reset():%Y-%m-%d %H:%M %Z}."
            )
        db().execute(
            "INSERT INTO quota(day, project, bucket, used) VALUES(?,?,?,?) "
            "ON CONFLICT(day, project, bucket) DO UPDATE SET used = used + excluded.used",
            (day, project, bucket, amount),
        )
    return amount


def status(project: str, limits: Limits) -> dict:
    day = pt_day()
    out = {"day_pacific": day, "resets_at": next_reset().isoformat()}
    for bucket in ("units", "uploads", "searches"):
        u = used(project, bucket, day)
        lim = _limit(limits, bucket)
        out[bucket] = {"used": u, "limit": lim, "left": max(lim - u, 0)}
    return out
