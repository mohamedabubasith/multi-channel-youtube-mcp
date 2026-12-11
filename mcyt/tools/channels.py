"""Channel details."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from ..auth.clients import call
from ..auth.store import resolve
from ..errors import YtError
from ._registry import Channel, Detail, Runtime, tool
from ._util import as_int, uploads_playlist


class ChannelInfo(BaseModel):
    alias: str
    channel_id: str
    title: str
    handle: str
    description: str
    country: str
    default_language: str
    subscribers: int
    subscribers_hidden: bool
    views: int
    videos: int
    uploads_playlist_id: str
    made_for_kids: bool
    keywords: str
    raw: dict[str, Any] = {}


@tool(title="Get channel details")
async def yt_channel_get(channel: Channel, detail: Detail = "brief") -> ChannelInfo:
    """Get a channel's title, handle, description, subscriber/view/video counts, country, language and settings.
    Costs 1 quota unit."""
    parts = "snippet,statistics,brandingSettings,status,contentDetails"
    if detail == "full":
        parts += ",topicDetails,localizations"
    res = await call(
        channel, "channels.list", lambda s: s.channels().list(part=parts, mine=True), Runtime.settings.limits
    )
    items = res.get("items", [])
    if not items:
        raise YtError("YouTube returned no channel for this login.")
    c = items[0]
    sn, st = c.get("snippet", {}), c.get("statistics", {})
    br = c.get("brandingSettings", {}).get("channel", {})
    return ChannelInfo(
        alias=resolve(channel).alias,
        channel_id=c["id"],
        title=sn.get("title", ""),
        handle=sn.get("customUrl", ""),
        description=sn.get("description", ""),
        country=sn.get("country", ""),
        default_language=sn.get("defaultLanguage", br.get("defaultLanguage", "")),
        subscribers=as_int(st.get("subscriberCount")),
        subscribers_hidden=bool(st.get("hiddenSubscriberCount", False)),
        views=as_int(st.get("viewCount")),
        videos=as_int(st.get("videoCount")),
        uploads_playlist_id=c.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
        or uploads_playlist(c["id"]),
        made_for_kids=bool(c.get("status", {}).get("madeForKids", False)),
        keywords=br.get("keywords", ""),
        raw=c if detail == "full" else {},
    )
