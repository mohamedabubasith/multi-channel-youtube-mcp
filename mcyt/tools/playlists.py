"""Playlists: list, create, edit (undoable), delete, and manage their items."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from ..auth.clients import call
from ..auth.store import resolve
from ..errors import YtError
from ..models.playlists import Item, ItemsResult, Playlist, PlaylistDeleted, PlaylistPage, PlaylistSaved
from ..safety import changes as ch
from ._registry import Channel, PageToken, Runtime, tool
from ._util import as_int, writable
from .changes import apply_change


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


# --- writing --------------------------------------------------------------------------------------------------------


@tool(title="Create or edit a playlist", write=True, idempotent=False)
async def yt_playlist_save(
    channel: Channel,
    title: Annotated[str, Field(min_length=1, max_length=150, description="Playlist title.")],
    playlist_id: Annotated[str, Field(description="Empty = create a new playlist; an id = edit that playlist.")] = "",
    description: Annotated[str, Field(max_length=5000, description="Playlist description.")] = "",
    privacy: Annotated[Literal["private", "unlisted", "public"], Field(description="Who can see it.")] = "public",
) -> PlaylistSaved:
    """Create a playlist, or edit an existing one's title, description and privacy. Edits are recorded so they can be
    undone with yt_changes_undo. 50 quota units (edits: +1 to read the current values)."""
    acc = resolve(channel)
    body = {"snippet": {"title": title, "description": description}, "status": {"privacyStatus": privacy}}
    if not playlist_id:
        res = await call(
            channel,
            "playlists.insert",
            lambda s: s.playlists().insert(part="snippet,status", body=body),
            Runtime.settings.limits,
            write=True,
            target=title,
        )
        pid = res["id"]
        return PlaylistSaved(
            playlist_id=pid,
            created=True,
            url=f"https://www.youtube.com/playlist?list={pid}",
            change_id="",
            note="Created.",
        )
    res = await call(
        channel,
        "playlists.list",
        lambda s: s.playlists().list(part="snippet,status", id=playlist_id),
        Runtime.settings.limits,
    )
    items = res.get("items", [])
    if not items:
        raise YtError(f"Playlist {playlist_id} not found on this channel.")
    before = writable("playlists", items[0], ["snippet", "status"])
    after = {
        "snippet": {**before["snippet"], "title": title, "description": description},
        "status": {"privacyStatus": privacy},
    }
    c = ch.plan(acc.alias, "playlists", playlist_id, "snippet,status", before, after)
    await apply_change(c)
    return PlaylistSaved(
        playlist_id=playlist_id,
        created=False,
        url=f"https://www.youtube.com/playlist?list={playlist_id}",
        change_id=c.id,
        note=f"Updated. Undo with yt_changes_undo change_id={c.id}.",
    )


@tool(title="Delete a playlist", write=True, destructive=True)
async def yt_playlist_delete(
    channel: Channel,
    playlist_id: Annotated[str, Field(description="Playlist to delete (the videos stay on the channel).")],
    confirm_title: Annotated[str, Field(description="Type the playlist's exact title to confirm.")],
) -> PlaylistDeleted:
    """Delete a playlist. The videos in it are not deleted. Needs the exact title as confirmation. 51 quota units."""
    res = await call(
        channel, "playlists.list", lambda s: s.playlists().list(part="snippet", id=playlist_id), Runtime.settings.limits
    )
    items = res.get("items", [])
    if not items:
        raise YtError(f"Playlist {playlist_id} not found on this channel.")
    current = items[0]["snippet"]["title"]
    if confirm_title.strip() != current.strip():
        raise YtError(f'Not deleted: confirm_title must be exactly "{current}".')
    await call(
        channel,
        "playlists.delete",
        lambda s: s.playlists().delete(id=playlist_id),
        Runtime.settings.limits,
        write=True,
        target=playlist_id,
    )
    return PlaylistDeleted(playlist_id=playlist_id, deleted=True)


@tool(title="Playlist items: list, add, remove, move", write=True, idempotent=False)
async def yt_playlist_items(
    channel: Channel,
    playlist_id: Annotated[str, Field(description="The playlist.")],
    action: Annotated[Literal["list", "add", "remove", "move"], Field(description="What to do.")] = "list",
    video_id: Annotated[str, Field(description="For add: the video to add.")] = "",
    item_id: Annotated[str, Field(description="For remove/move: the playlist item id (from action=list).")] = "",
    position: Annotated[int, Field(ge=-1, description="For add/move: 0-based position; -1 = end.")] = -1,
    page_token: PageToken = "",
) -> ItemsResult:
    """List a playlist's videos in order, add a video (optionally at a position), remove an item, or move an item to a
    new position. list: 1 unit per 50; add/remove/move: 50 units."""
    lim = Runtime.settings.limits
    if action == "list":
        res = await call(
            channel,
            "playlistItems.list",
            lambda s: s.playlistItems().list(
                part="snippet,contentDetails", playlistId=playlist_id, maxResults=50, pageToken=page_token or None
            ),
            lim,
        )
        items = [
            Item(
                item_id=i["id"],
                video_id=i["contentDetails"]["videoId"],
                title=i["snippet"].get("title", ""),
                position=int(i["snippet"].get("position", 0)),
            )
            for i in res.get("items", [])
        ]
        return ItemsResult(
            playlist_id=playlist_id, action=action, items=items, next_page_token=res.get("nextPageToken", ""), note=""
        )
    if action == "add":
        if not video_id:
            raise YtError("action=add needs video_id.")
        sn: dict = {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}
        if position >= 0:
            sn["position"] = position
        r = await call(
            channel,
            "playlistItems.insert",
            lambda s: s.playlistItems().insert(part="snippet", body={"snippet": sn}),
            lim,
            write=True,
            target=f"{playlist_id}+{video_id}",
        )
        return ItemsResult(
            playlist_id=playlist_id,
            action=action,
            next_page_token="",
            note="Added.",
            items=[
                Item(
                    item_id=r["id"],
                    video_id=video_id,
                    title=r["snippet"].get("title", ""),
                    position=int(r["snippet"].get("position", 0)),
                )
            ],
        )
    if not item_id:
        raise YtError(f"action={action} needs item_id (get it with action=list).")
    if action == "remove":
        await call(
            channel,
            "playlistItems.delete",
            lambda s: s.playlistItems().delete(id=item_id),
            lim,
            write=True,
            target=item_id,
        )
        return ItemsResult(playlist_id=playlist_id, action=action, items=[], next_page_token="", note="Removed.")
    if position < 0:
        raise YtError("action=move needs a position (0 = first).")
    cur = await call(channel, "playlistItems.list", lambda s: s.playlistItems().list(part="snippet", id=item_id), lim)
    if not cur.get("items"):
        raise YtError(f"Playlist item {item_id} not found.")
    rid = cur["items"][0]["snippet"]["resourceId"]
    r = await call(
        channel,
        "playlistItems.update",
        lambda s: s.playlistItems().update(
            part="snippet",
            body={"id": item_id, "snippet": {"playlistId": playlist_id, "resourceId": rid, "position": position}},
        ),
        lim,
        write=True,
        target=item_id,
    )
    return ItemsResult(
        playlist_id=playlist_id,
        action=action,
        next_page_token="",
        note="Moved.",
        items=[
            Item(
                item_id=item_id, video_id=rid.get("videoId", ""), title=r["snippet"].get("title", ""), position=position
            )
        ],
    )
