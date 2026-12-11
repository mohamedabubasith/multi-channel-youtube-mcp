"""Videos: list the channel's uploads (cheap), get details, edit with preview/undo, delete with confirmation."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from ..auth.clients import call
from ..auth.store import resolve
from ..errors import YtError
from ..safety import audit
from ..safety import changes as ch
from ._registry import Channel, Detail, PageToken, Runtime, tool
from ._util import as_int, iso_seconds, uploads_playlist, writable
from .changes import ChangeView, apply_change, view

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


# --- writing --------------------------------------------------------------------------------------------------------

Flag = Literal["keep", "yes", "no"]


def _flag(value: Flag, current: bool | None) -> bool | None:
    return current if value == "keep" else value == "yes"


@tool(title="Edit a video (preview first)", write=True)
async def yt_video_update(
    channel: Channel,
    video_id: Annotated[str, Field(description="Video to edit.")],
    title: Annotated[str, Field(max_length=100, description="New title. Empty = keep.")] = "",
    description: Annotated[str, Field(max_length=5000, description="New description. Empty = keep.")] = "",
    tags: Annotated[list[str], Field(description="Tags to add (or the full new list with replace_tags).")] = [],  # noqa: B006
    replace_tags: Annotated[bool, Field(description="Replace all tags with `tags` (an empty list clears them).")] = False,
    category_id: Annotated[str, Field(description="New category id. Empty = keep.")] = "",
    privacy: Annotated[Literal["keep", "private", "unlisted", "public"], Field(description="New privacy.")] = "keep",
    publish_at: Annotated[str, Field(description="New schedule (ISO 8601 with time zone; video must be private). 'none' removes it. Empty = keep.")] = "",
    made_for_kids: Annotated[Flag, Field(description="Made for kids.")] = "keep",
    synthetic_media: Annotated[Flag, Field(description="Altered or synthetic content disclosure.")] = "keep",
    paid_product_placement: Annotated[Flag, Field(description="Paid product placement disclosure.")] = "keep",
    default_language: Annotated[str, Field(description="Metadata language (BCP-47). Empty = keep.")] = "",
    audio_language: Annotated[str, Field(description="Spoken language (BCP-47). Empty = keep.")] = "",
    apply: Annotated[bool, Field(description="false (default): only preview the change and return a change_id. true: apply now.")] = False,
) -> ChangeView:
    """Edit a video's title, description, tags, category, privacy, schedule, disclosure flags or languages.
    By default returns a PREVIEW (before/after diff and a change_id) without touching YouTube; apply it with
    yt_changes_apply, or pass apply=true. Every applied edit can be undone with yt_changes_undo.
    1 quota unit to preview, 50 to apply."""
    parts = ["snippet", "status", "paidProductPlacementDetails"]
    res = await call(channel, "videos.list", lambda s: s.videos().list(part=",".join(parts), id=video_id),
                     Runtime.settings.limits)
    items = res.get("items", [])
    if not items:
        raise YtError(f"Video {video_id} not found on this channel.")
    before = writable("videos", items[0], parts)
    after = json.loads(json.dumps(before))
    sn, st, pp = after["snippet"], after["status"], after["paidProductPlacementDetails"]
    if title:
        sn["title"] = title
    if description:
        sn["description"] = description
    if replace_tags:
        sn["tags"] = list(tags)
    elif tags:
        sn["tags"] = list(dict.fromkeys([*sn.get("tags", []), *tags]))
    if category_id:
        sn["categoryId"] = category_id
    if default_language:
        sn["defaultLanguage"] = default_language
    if audio_language:
        sn["defaultAudioLanguage"] = audio_language
    if privacy != "keep":
        st["privacyStatus"] = privacy
    if publish_at == "none":
        st.pop("publishAt", None)
    elif publish_at:
        if st.get("privacyStatus") != "private":
            raise YtError("A schedule needs privacy 'private' (pass privacy='private' too).")
        st["publishAt"] = publish_at
    if st.get("privacyStatus") != "private":
        st.pop("publishAt", None)
    for key, val in (("selfDeclaredMadeForKids", made_for_kids), ("containsSyntheticMedia", synthetic_media)):
        new = _flag(val, st.get(key))
        if new is not None:
            st[key] = new
    paid = _flag(paid_product_placement, pp.get("hasPaidProductPlacement"))
    if paid is not None:
        pp["hasPaidProductPlacement"] = paid
    if not pp:
        after.pop("paidProductPlacementDetails")
        before.pop("paidProductPlacementDetails", None)
        parts.remove("paidProductPlacementDetails")
    acc = resolve(channel)
    c = ch.plan(acc.alias, "videos", video_id, ",".join(parts), before, after)
    if apply:
        return await apply_change(c)
    return view(c, f"Preview only. Apply with yt_changes_apply change_ids=[\"{c.id}\"].")


class Deleted(BaseModel):
    video_id: str
    title: str
    deleted: bool
    note: str


@tool(title="Delete a video", write=True, destructive=True)
async def yt_video_delete(
    channel: Channel,
    video_id: Annotated[str, Field(description="Video to delete.")],
    confirm_title: Annotated[str, Field(description="Type the video's exact current title to confirm. Deleting cannot be undone.")],
) -> Deleted:
    """Delete a video permanently. YouTube has no undelete, so you must pass the video's exact current title as
    confirmation; its details are saved in the change history first. 51 quota units."""
    res = await call(channel, "videos.list", lambda s: s.videos().list(part="snippet,status", id=video_id),
                     Runtime.settings.limits)
    items = res.get("items", [])
    if not items:
        raise YtError(f"Video {video_id} not found on this channel.")
    current = items[0]["snippet"]["title"]
    if confirm_title.strip() != current.strip():
        raise YtError(f"Not deleted: confirm_title must be exactly the current title: \"{current}\".")
    audit.record(resolve(channel).alias, "snapshot", target=video_id, ok=True, detail=json.dumps(items[0])[:2000])
    await call(channel, "videos.delete", lambda s: s.videos().delete(id=video_id), Runtime.settings.limits,
               write=True, target=video_id)
    return Deleted(video_id=video_id, title=current, deleted=True,
                   note="Deleted permanently. Its title, description and settings are in yt_history.")
