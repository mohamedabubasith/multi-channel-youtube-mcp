"""Channel admin: About-page settings (previewed, undoable), banner, home-page sections, video watermark,
subscriptions and channel members."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from googleapiclient.http import MediaFileUpload
from pydantic import Field

from ..auth.clients import call
from ..auth.store import resolve
from ..errors import YtError
from ..media.probe import IMAGE_EXT, safe_path
from ..models.admin import Done, Member, Members, Section, Sections, Subscription, Subscriptions
from ..safety import changes as ch
from ._registry import Channel, PageToken, Runtime, tool
from ._util import writable
from .changes import ChangeView, apply_change, view

PART = "brandingSettings"


def _mime(path) -> str:
    return "image/png" if path.suffix.lower() == ".png" else "image/jpeg"


async def _branding(channel: str) -> tuple[str, dict]:
    acc = resolve(channel)
    res = await call(
        channel, "channels.list", lambda s: s.channels().list(part=PART, id=acc.channel_id), Runtime.settings.limits
    )
    if not res.get("items"):
        raise YtError(f"Channel {acc.channel_id} not found.")
    return acc.channel_id, writable("channels", res["items"][0], [PART])


@tool(title="Edit channel settings (preview first)", toolset="admin", write=True, idempotent=False)
async def yt_channel_update(
    channel: Channel,
    description: Annotated[str, Field(description="New About text (max 1,000 characters). Empty = keep.")] = "",
    keywords: Annotated[
        list[str], Field(description="Channel keywords; replaces the current ones. Empty = keep.")
    ] = [],  # noqa: B006
    country: Annotated[str, Field(description="Two-letter country code like 'IN'. Empty = keep.")] = "",
    default_language: Annotated[
        str, Field(description="Language of the channel's title/description, like 'en'. Empty = keep.")
    ] = "",
    trailer_video_id: Annotated[
        str, Field(description="Trailer shown to visitors who are not subscribed. Empty = keep.")
    ] = "",
    apply: Annotated[
        bool, Field(description="false (default): preview only and return a change_id. true: apply now.")
    ] = False,
) -> ChangeView:
    """Change the channel's About description, keywords, country, language or trailer. Returns a before/after
    preview by default; apply with yt_changes_apply. Undo with yt_changes_undo. 1 unit to preview, 51 to apply."""
    if len(description) > 1000:
        raise YtError("The channel description is limited to 1,000 characters.")
    cid, before = await _branding(channel)
    after = json.loads(json.dumps(before))
    c = after[PART].setdefault("channel", {})
    for key, val in (
        ("description", description),
        ("country", country),
        ("defaultLanguage", default_language),
        ("unsubscribedTrailer", trailer_video_id),
    ):
        if val:
            c[key] = val
    if keywords:
        c["keywords"] = " ".join(f'"{k}"' if " " in k else k for k in keywords)  # YouTube's format
    change = ch.plan(resolve(channel).alias, "channels", cid, PART, before, after)
    if apply:
        return await apply_change(change)
    return view(change, f'Preview only. Apply with yt_changes_apply change_ids=["{change.id}"].')


@tool(title="Set the channel banner", toolset="admin", write=True)
async def yt_channel_banner_set(
    channel: Channel,
    image_path: Annotated[
        str,
        Field(
            description="Absolute path of a jpg or png, 16:9, at least 2048x1152, up to 6 MB. Keep text inside the middle 1235x338 (safe area on phones)."
        ),
    ],
) -> Done:
    """Upload a new channel banner (header image) and put it on the channel. 100 quota units."""
    path = safe_path(image_path, IMAGE_EXT, "Banner")
    if path.stat().st_size > 6 * 1024**2:
        raise YtError("Channel banners are limited to 6 MB.")
    lim = Runtime.settings.limits
    up = await call(
        channel,
        "channelBanners.insert",
        lambda s: s.channelBanners().insert(media_body=MediaFileUpload(str(path), mimetype=_mime(path))),
        lim,
        write=True,
        target=path.name,
    )
    cid, body = await _branding(channel)
    body[PART]["image"] = {"bannerExternalUrl": up["url"]}
    await call(
        channel,
        "channels.update",
        lambda s: s.channels().update(part=PART, body={"id": cid, **body}),
        lim,
        write=True,
        target=cid,
    )
    return Done(channel=resolve(channel).alias, done="banner set", details={"note": "May take a few minutes to show."})


@tool(title="Channel home-page sections", toolset="admin", write=True, idempotent=False)
async def yt_channel_sections(
    channel: Channel,
    action: Annotated[
        Literal["list", "add", "delete"], Field(description="list, add a section, or delete one.")
    ] = "list",
    section_type: Annotated[
        Literal[
            "singlePlaylist", "multiplePlaylists", "recentUploads", "popularUploads", "allPlaylists", "multipleChannels"
        ],
        Field(description="add: what the section shows."),
    ] = "singlePlaylist",
    playlist_ids: Annotated[
        list[str], Field(description="add: playlist(s) for singlePlaylist / multiplePlaylists.")
    ] = [],  # noqa: B006
    title: Annotated[
        str, Field(description="add: section title (needed for multiplePlaylists / multipleChannels).")
    ] = "",
    position: Annotated[int, Field(ge=0, le=12, description="add: 0 = top.")] = 0,
    section_id: Annotated[str, Field(description="delete: the section id.")] = "",
) -> Sections:
    """The shelves on the channel's home page (playlists, recent uploads, popular...). list 1 unit, add or
    delete 50."""
    acc = resolve(channel)
    lim = Runtime.settings.limits
    if action == "add":
        body = {"snippet": {"type": section_type, "position": position, **({"title": title} if title else {})}}
        if playlist_ids:
            body["contentDetails"] = {"playlists": playlist_ids}
        await call(
            channel,
            "channelSections.insert",
            lambda s: s.channelSections().insert(part="snippet,contentDetails", body=body),
            lim,
            write=True,
            target=section_type,
        )
    elif action == "delete":
        if not section_id:
            raise YtError("delete needs section_id.")
        await call(
            channel,
            "channelSections.delete",
            lambda s: s.channelSections().delete(id=section_id),
            lim,
            write=True,
            target=section_id,
        )
    res = await call(
        channel,
        "channelSections.list",
        lambda s: s.channelSections().list(part="snippet,contentDetails", channelId=acc.channel_id),
        lim,
    )
    return Sections(
        channel=acc.alias,
        sections=sorted(
            (
                Section(
                    section_id=x["id"],
                    type=x["snippet"].get("type", ""),
                    title=x["snippet"].get("title", ""),
                    position=int(x["snippet"].get("position", 0)),
                    playlist_ids=x.get("contentDetails", {}).get("playlists", []),
                )
                for x in res.get("items", [])
            ),
            key=lambda s: s.position,
        ),
        note="" if action == "list" else f"{action} done.",
    )


@tool(title="Video watermark (branding)", toolset="admin", write=True)
async def yt_watermark(
    channel: Channel,
    action: Annotated[Literal["set", "unset"], Field(description="set a watermark image on all videos, or remove it.")],
    image_path: Annotated[str, Field(description="set: square jpg/png (150x150 recommended), under 1 MB.")] = "",
    show: Annotated[Literal["whole_video", "end", "custom"], Field(description="set: when it shows.")] = "whole_video",
    start_ms: Annotated[int, Field(ge=0, description="set, custom: show from this time (ms from start).")] = 0,
) -> Done:
    """The small subscribe image in the corner of every video on the channel. 50 quota units."""
    acc = resolve(channel)
    lim = Runtime.settings.limits
    if action == "unset":
        await call(
            channel,
            "watermarks.unset",
            lambda s: s.watermarks().unset(channelId=acc.channel_id),
            lim,
            write=True,
            target=acc.channel_id,
        )
        return Done(channel=acc.alias, done="watermark removed", details={})
    path = safe_path(image_path, IMAGE_EXT, "Watermark")
    if path.stat().st_size > 1024**2:
        raise YtError("Watermark images are limited to 1 MB.")
    timing = {
        "whole_video": {"type": "offsetFromStart", "offsetMs": 0},
        "end": {"type": "offsetFromEnd", "offsetMs": 15000},
        "custom": {"type": "offsetFromStart", "offsetMs": start_ms},
    }[show]
    body = {"timing": timing, "position": {"type": "corner", "cornerPosition": "topRight"}}
    await call(
        channel,
        "watermarks.set",
        lambda s: s.watermarks().set(
            channelId=acc.channel_id, body=body, media_body=MediaFileUpload(str(path), mimetype=_mime(path))
        ),
        lim,
        write=True,
        target=acc.channel_id,
    )
    return Done(channel=acc.alias, done="watermark set", details={"timing": timing})


@tool(title="Channels this channel follows", toolset="admin", write=True, idempotent=False)
async def yt_subscriptions(
    channel: Channel,
    action: Annotated[
        Literal["list", "add", "remove"],
        Field(description="list, subscribe to target_channel_id, or remove subscription_id."),
    ] = "list",
    target_channel_id: Annotated[str, Field(description="add: the channel to subscribe to (UC...).")] = "",
    subscription_id: Annotated[str, Field(description="remove: id from list.")] = "",
    page_token: PageToken = "",
) -> Subscriptions:
    """List, add or remove the channels this channel is subscribed to. list 1 unit, add or remove 50."""
    acc = resolve(channel)
    lim = Runtime.settings.limits
    if action == "add":
        if not target_channel_id:
            raise YtError("add needs target_channel_id.")
        s = await call(
            channel,
            "subscriptions.insert",
            lambda svc: svc.subscriptions().insert(
                part="snippet",
                body={"snippet": {"resourceId": {"kind": "youtube#channel", "channelId": target_channel_id}}},
            ),
            lim,
            write=True,
            target=target_channel_id,
        )
        return Subscriptions(
            channel=acc.alias,
            next_page_token="",
            note="Subscribed.",
            subscriptions=[
                Subscription(subscription_id=s["id"], channel_id=target_channel_id, title=s["snippet"].get("title", ""))
            ],
        )
    if action == "remove":
        if not subscription_id:
            raise YtError("remove needs subscription_id (from list).")
        await call(
            channel,
            "subscriptions.delete",
            lambda s: s.subscriptions().delete(id=subscription_id),
            lim,
            write=True,
            target=subscription_id,
        )
        return Subscriptions(channel=acc.alias, subscriptions=[], next_page_token="", note="Unsubscribed.")
    res = await call(
        channel,
        "subscriptions.list",
        lambda s: s.subscriptions().list(
            part="snippet", mine=True, maxResults=50, pageToken=page_token or None, order="alphabetical"
        ),
        lim,
    )
    return Subscriptions(
        channel=acc.alias,
        next_page_token=res.get("nextPageToken", ""),
        subscriptions=[
            Subscription(
                subscription_id=x["id"],
                channel_id=x["snippet"]["resourceId"].get("channelId", ""),
                title=x["snippet"].get("title", ""),
            )
            for x in res.get("items", [])
        ],
    )


@tool(title="Channel members (memberships)", toolset="admin")
async def yt_members(channel: Channel, page_token: PageToken = "") -> Members:
    """Paying channel members and the membership levels. Needs memberships turned on and extra access:
    `mcyt auth add <alias> --members`. 2 quota units."""
    acc = resolve(channel)
    if not any(s.endswith("channel-memberships.creator") for s in acc.scopes):
        raise YtError(f"Members need extra access: run `mcyt auth add {acc.alias} --members`.")
    lim = Runtime.settings.limits
    lv = await call(channel, "membershipsLevels.list", lambda s: s.membershipsLevels().list(part="snippet"), lim)
    names = {x["id"]: x["snippet"].get("levelDetails", {}).get("displayName", "") for x in lv.get("items", [])}
    res = await call(
        channel,
        "members.list",
        lambda s: s.members().list(part="snippet", mode="all_current", maxResults=1000, pageToken=page_token or None),
        lim,
    )
    out = []
    for m in res.get("items", []):
        sn = m["snippet"]
        det, md = sn.get("memberDetails", {}), sn.get("membershipsDetails", {})
        dur = md.get("membershipsDuration", {})
        out.append(
            Member(
                name=det.get("displayName", ""),
                channel_id=det.get("channelId", ""),
                level=names.get(md.get("highestAccessibleLevel", ""), md.get("highestAccessibleLevelDisplayName", "")),
                member_since=dur.get("memberSince", ""),
                months=int(dur.get("memberTotalDurationMonths", 0)),
            )
        )
    return Members(
        channel=acc.alias, levels=list(names.values()), members=out, next_page_token=res.get("nextPageToken", "")
    )
