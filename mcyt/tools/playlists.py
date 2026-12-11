"""Playlists (reading; writing comes in a later phase)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from ..auth.clients import call
from ..auth.store import resolve
from ._registry import Channel, PageToken, Runtime, tool
from ._util import as_int


class Playlist(BaseModel):
    playlist_id: str
    title: str
    description: str
    privacy: str
    item_count: int
    url: str


class PlaylistPage(BaseModel):
    channel: str
    playlists: list[Playlist]
    next_page_token: str


@tool(title="List playlists")
async def yt_playlists_list(
    channel: Channel,
    max_results: Annotated[int, Field(ge=1, le=50, description="Playlists per page, 1-50.")] = 50,
    page_token: PageToken = "",
) -> PlaylistPage:
    """List the channel's playlists (public, unlisted and private) with item counts. 1 quota unit per page."""
    acc = resolve(channel)
    res = await call(
        channel,
        "playlists.list",
        lambda s: s.playlists().list(
            part="snippet,status,contentDetails", mine=True, maxResults=max_results, pageToken=page_token or None
        ),
        Runtime.settings.limits,
    )
    out = [
        Playlist(
            playlist_id=p["id"],
            title=p.get("snippet", {}).get("title", ""),
            description=p.get("snippet", {}).get("description", ""),
            privacy=p.get("status", {}).get("privacyStatus", ""),
            item_count=as_int(p.get("contentDetails", {}).get("itemCount")),
            url=f"https://www.youtube.com/playlist?list={p['id']}",
        )
        for p in res.get("items", [])
    ]
    return PlaylistPage(channel=acc.alias, playlists=out, next_page_token=res.get("nextPageToken", ""))
