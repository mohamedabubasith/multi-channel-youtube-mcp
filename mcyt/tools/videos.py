"""Reading videos: the channel's own uploads (cheap) and details for specific video ids."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from ..auth.clients import call
from ..auth.store import resolve
from ..errors import YtError
from ._registry import Channel, Detail, PageToken, Runtime, tool
from ._util import as_int, iso_seconds, uploads_playlist

VIDEO_PARTS_BRIEF = "snippet,status,contentDetails,statistics"
VIDEO_PARTS_FULL = VIDEO_PARTS_BRIEF + ",localizations,recordingDetails,topicDetails,paidProductPlacementDetails"


class Video(BaseModel):
    video_id: str
    title: str
    published_at: str
    privacy: str
    publish_at: str
    duration_s: int
    likely_short: bool
    views: int
    likes: int
    comments: int
    made_for_kids: bool
    synthetic_media: bool
    upload_status: str
    url: str
    description: str = ""
    tags: list[str] = []
    category_id: str = ""
    default_language: str = ""
    raw: dict[str, Any] = {}


class VideoPage(BaseModel):
    channel: str
    videos: list[Video]
    next_page_token: str
    note: str = ""


def to_video(v: dict, detail: str) -> Video:
    sn, st, cd, stats = v.get("snippet", {}), v.get("status", {}), v.get("contentDetails", {}), v.get("statistics", {})
    dur = iso_seconds(cd.get("duration", ""))
    full = detail == "full"
    return Video(
        video_id=v["id"],
        title=sn.get("title", ""),
        published_at=sn.get("publishedAt", ""),
        privacy=st.get("privacyStatus", ""),
        publish_at=st.get("publishAt", ""),
        duration_s=dur,
        likely_short=0 < dur <= 180,
        views=as_int(stats.get("viewCount")),
        likes=as_int(stats.get("likeCount")),
        comments=as_int(stats.get("commentCount")),
        made_for_kids=bool(st.get("madeForKids", False)),
        synthetic_media=bool(st.get("containsSyntheticMedia", False)),
        upload_status=st.get("uploadStatus", ""),
        url=f"https://www.youtube.com/watch?v={v['id']}",
        description=sn.get("description", "") if full else "",
        tags=sn.get("tags", []) if full else [],
        category_id=sn.get("categoryId", "") if full else "",
        default_language=sn.get("defaultLanguage", "") if full else "",
        raw=v if full else {},
    )


@tool(title="List the channel's videos")
async def yt_videos_list(
    channel: Channel,
    max_results: Annotated[int, Field(ge=1, le=50, description="Videos per page, 1-50.")] = 20,
    page_token: PageToken = "",
    privacy: Annotated[
        Literal["any", "public", "unlisted", "private"], Field(description="Only videos with this privacy.")
    ] = "any",
    kind: Annotated[
        Literal["any", "short", "long"], Field(description="'short' = 3 minutes or less, 'long' = longer.")
    ] = "any",
    title_contains: Annotated[str, Field(description="Only titles containing this text (case-insensitive).")] = "",
    detail: Detail = "brief",
) -> VideoPage:
    """List the channel's own uploads, newest first, including private, unlisted and scheduled videos, with views,
    likes, comments, privacy and Shorts/long-form. Uses the uploads playlist (2 quota units per page), not search
    (100 units). Filters apply to the page fetched; follow next_page_token for more."""
    acc = resolve(channel)
    limits = Runtime.settings.limits
    page = await call(
        channel,
        "playlistItems.list",
        lambda s: s.playlistItems().list(
            part="contentDetails",
            playlistId=uploads_playlist(acc.channel_id),
            maxResults=max_results,
            pageToken=page_token or None,
        ),
        limits,
    )
    ids = [i["contentDetails"]["videoId"] for i in page.get("items", [])]
    videos: list[Video] = []
    if ids:
        parts = VIDEO_PARTS_FULL if detail == "full" else VIDEO_PARTS_BRIEF
        res = await call(channel, "videos.list", lambda s: s.videos().list(part=parts, id=",".join(ids)), limits)
        by_id = {v["id"]: v for v in res.get("items", [])}
        videos = [to_video(by_id[i], detail) for i in ids if i in by_id]
    needle = title_contains.lower()
    videos = [
        v
        for v in videos
        if (privacy == "any" or v.privacy == privacy)
        and (kind == "any" or (kind == "short") == v.likely_short)
        and (not needle or needle in v.title.lower())
    ]
    note = "Shorts are detected by length (3 minutes or less); YouTube's API has no Shorts flag."
    return VideoPage(channel=acc.alias, videos=videos, next_page_token=page.get("nextPageToken", ""), note=note)


@tool(title="Get videos by id")
async def yt_video_get(
    channel: Channel,
    video_ids: Annotated[list[str], Field(min_length=1, max_length=50, description="1-50 video ids.")],
    detail: Detail = "full",
) -> VideoPage:
    """Get title, description, tags, privacy, schedule, disclosure flags, duration and stats for up to 50 videos in
    one call (1 quota unit). Works for any public video; private ones only on the channel that owns them."""
    acc = resolve(channel)
    parts = VIDEO_PARTS_FULL if detail == "full" else VIDEO_PARTS_BRIEF
    res = await call(
        channel, "videos.list", lambda s: s.videos().list(part=parts, id=",".join(video_ids)), Runtime.settings.limits
    )
    found = [to_video(v, detail) for v in res.get("items", [])]
    missing = sorted(set(video_ids) - {v.video_id for v in found})
    if not found:
        raise YtError(f"None of these videos were found (or they are private on another channel): {', '.join(missing)}")
    note = f"Not found or not visible: {', '.join(missing)}" if missing else ""
    return VideoPage(channel=acc.alias, videos=found, next_page_token="", note=note)
