"""Publishing: preflight checks, resumable upload with scheduling and disclosures, processing status, thumbnails."""

from __future__ import annotations

import logging
import mimetypes
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

import anyio
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from mcp.server.mcpserver import Context
from pydantic import Field

from .. import notify
from ..auth.clients import call, prepare
from ..auth.store import resolve
from ..errors import YtError, from_http_error
from ..media import fetch
from ..media.probe import IMAGE_EXT, MAX_IMAGE_BYTES, MAX_VIDEO_BYTES, VIDEO_EXT, frame_hashes, probe, safe_path, sha256
from ..models.publish import UPLOAD_CERTIFICATION, Check, ThumbResult, UploadResult, UploadStatus
from ..safety import audit
from ..safety.guards import check_upload, record_upload
from ._registry import Channel, Runtime, tool

log = logging.getLogger(__name__)

CHUNK = 8 * 1024 * 1024

FilePath = Annotated[str, Field(description="Absolute path of the video file on the server. Give this or video_url.")]
VideoUrl = Annotated[
    str,
    Field(
        description="https URL of the video; the server downloads it first (public addresses only, size cap MCYT_MEDIA_MAX_MB). Give this or file_path."
    ),
]

Title = Annotated[str, Field(min_length=1, max_length=100, description="Video title, 1-100 characters, no < or >.")]
Description = Annotated[str, Field(max_length=5000, description="Description, up to 5000 bytes of UTF-8.")]
Tags = Annotated[list[str], Field(description="Tags (keywords). All tags together must stay under 500 characters.")]
Privacy = Annotated[
    Literal["private", "unlisted", "public"],
    Field(description="Who can see it. To schedule, use 'private' plus publish_at."),
]
Kids = Annotated[bool, Field(description="Made for kids? Required by law (COPPA); YouTube needs an explicit answer.")]
Synthetic = Annotated[
    bool,
    Field(description="Altered or synthetic content: realistic AI-made or edited people, places or events. Required."),
]
Paid = Annotated[
    bool, Field(description="Contains paid product placement, sponsorship or endorsement? Must be stated explicitly.")
]
PublishAt = Annotated[
    str,
    Field(description="Schedule: ISO 8601 time in the future, e.g. 2026-12-24T09:00:00+05:30. Empty = no schedule."),
]


def _metadata_problems(
    title: str, description: str, tags: list[str], privacy: str, publish_at: str
) -> tuple[list, list]:
    blocked, warn = [], []
    if "<" in title or ">" in title or "<" in description or ">" in description:
        blocked.append("YouTube rejects '<' and '>' in titles and descriptions.")
    desc_bytes = len(description.encode("utf-8"))
    if desc_bytes > 5000:
        blocked.append(f"Description is {desc_bytes} bytes; YouTube allows 5000 bytes.")
    tag_len = sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)
    if tag_len > 500:
        blocked.append(f"Tags total {tag_len} characters; YouTube allows 500.")
    hashtags = [w for w in (title + " " + description).split() if w.startswith("#") and len(w) > 1]
    if len(hashtags) > 15:
        warn.append(f"{len(hashtags)} hashtags: YouTube ignores all hashtags when there are more than 15.")
    if publish_at:
        try:
            when = datetime.fromisoformat(publish_at.replace("Z", "+00:00"))
        except ValueError:
            blocked.append("publish_at is not an ISO 8601 time (example: 2026-12-24T09:00:00+05:30).")
        else:
            if when.tzinfo is None:
                blocked.append("publish_at needs a time zone (e.g. +05:30 or Z).")
            elif when <= datetime.now(UTC):
                blocked.append("publish_at must be in the future.")
            if privacy != "private":
                blocked.append("To schedule with publish_at, privacy must be 'private' (it turns public at that time).")
    return blocked, warn


@asynccontextmanager
async def _source(file_path: str, video_url: str):
    """Yield (path, trusted): the server file, or a downloaded copy that is deleted afterwards."""
    if bool(file_path) == bool(video_url):
        raise YtError("Give exactly one of file_path or video_url.")
    if file_path:
        yield file_path, False
        return
    path = await anyio.to_thread.run_sync(fetch.download, video_url, VIDEO_EXT)
    try:
        yield str(path), True
    finally:
        path.unlink(missing_ok=True)


async def _check(
    channel: str,
    file_path: str,
    title: str,
    description: str,
    tags: list[str],
    privacy: str,
    publish_at: str,
    allow_duplicate: bool,
    trusted: bool = False,
) -> tuple[Check, list[str]]:
    acc = resolve(channel)
    path = Path(file_path) if trusted else safe_path(file_path, VIDEO_EXT, "Video file")
    pr = await anyio.to_thread.run_sync(probe, path)
    digest = await anyio.to_thread.run_sync(sha256, path)
    frames = await anyio.to_thread.run_sync(frame_hashes, path, pr.duration_s)
    blocked, warn = _metadata_problems(title, description, tags, privacy, publish_at)
    warn += pr.notes
    if pr.size_bytes > MAX_VIDEO_BYTES:
        blocked.append("File is larger than YouTube's 256 GiB (about 275 GB) limit.")
    if pr.probed and not pr.video_codec:
        blocked.append("The file has no video stream.")
    if pr.probed and not pr.audio_codec:
        warn.append("The file has no audio track.")
    if pr.probed and pr.vertical and pr.duration_s > 180:
        warn.append("Vertical but longer than 3 minutes: it will be a normal video, not a Short.")
    g = check_upload(acc.alias, title, digest, frames, allow_duplicate=allow_duplicate)
    blocked += g.blocked
    warn += g.warnings
    chk = Check(
        ok=not blocked,
        blocked=blocked,
        warnings=warn,
        file=str(path),
        size_mb=round(pr.size_bytes / 1e6, 1),
        duration_s=round(pr.duration_s, 2),
        width=pr.width,
        height=pr.height,
        video_codec=pr.video_codec,
        audio_codec=pr.audio_codec,
        will_be_short=pr.short_eligible,
        sha256=digest,
        quota_note="Upload uses 1 of the project's 100 uploads a day; a thumbnail adds 50 units, a playlist add 50.",
    )
    return chk, frames


@tool(title="Check a video before upload")
async def yt_upload_preflight(
    channel: Channel,
    title: Title,
    file_path: FilePath = "",
    video_url: VideoUrl = "",
    description: Description = "",
    tags: Tags = [],  # noqa: B006 - pydantic copies defaults
    privacy: Privacy = "private",
    publish_at: PublishAt = "",
    allow_duplicate: Annotated[bool, Field(description="Skip the duplicate-video block (still reported).")] = False,
) -> Check:
    """Check a video file and its metadata without uploading or using quota: file type, size, length, resolution,
    whether it becomes a Short, title/tag/hashtag limits, schedule time, the channel's daily upload cap, and whether
    the same or a near-identical video was already uploaded to ANY of your channels."""
    async with _source(file_path, video_url) as (path, trusted):
        chk, _ = await _check(channel, path, title, description, tags, privacy, publish_at, allow_duplicate, trusted)
    return chk


@tool(title="Upload a video", write=True, idempotent=False)
async def yt_video_upload(
    channel: Channel,
    title: Title,
    privacy: Privacy,
    made_for_kids: Kids,
    synthetic_media: Synthetic,
    paid_product_placement: Paid,
    file_path: FilePath = "",
    video_url: VideoUrl = "",
    description: Description = "",
    tags: Tags = [],  # noqa: B006
    category_id: Annotated[
        str,
        Field(
            description="Category id (22 People & Blogs, 27 Education, 24 Entertainment, 25 News & Politics, 26 Howto & Style)."
        ),
    ] = "22",
    default_language: Annotated[
        str, Field(description="Language of title/description, BCP-47 like 'en' or 'ta'.")
    ] = "",
    audio_language: Annotated[str, Field(description="Spoken language of the video, BCP-47 like 'en' or 'ta'.")] = "",
    publish_at: PublishAt = "",
    playlist_id: Annotated[str, Field(description="Add to this playlist after upload. Empty = none.")] = "",
    thumbnail_path: Annotated[str, Field(description="Custom thumbnail (jpg/png, up to 50 MB). Empty = none.")] = "",
    notify_subscribers: Annotated[bool, Field(description="Send the upload notification to subscribers.")] = True,
    allow_duplicate: Annotated[
        bool, Field(description="Upload even if the same video is already on one of your channels.")
    ] = False,
    translation_language: Annotated[
        str,
        Field(
            description="Add the title/description in a second language (BCP-47, e.g. 'en'). Needs default_language."
        ),
    ] = "",
    translation_title: Annotated[str, Field(max_length=100, description="Title in translation_language.")] = "",
    translation_description: Annotated[
        str, Field(max_length=5000, description="Description in translation_language, up to 5000 bytes of UTF-8.")
    ] = "",
    ctx: Context = None,
) -> UploadResult:
    """Upload a video to one channel (resumable, with progress), with every required disclosure set explicitly:
    made for kids, altered/synthetic content and paid placement. Can schedule (privacy 'private' + publish_at), add a
    thumbnail and a playlist in the same call. Runs the same checks as yt_upload_preflight first and refuses
    duplicates across all your channels and uploads over the channel's daily cap. Uses 1 of 100 daily uploads.
    Certification, required with the upload action: By clicking 'upload,' you certify that the content you are
    uploading complies with the YouTube Terms of Service (including the YouTube Community Guidelines) at
    https://www.youtube.com/t/terms. Please be sure not to violate others' copyright or privacy rights."""
    async with _source(file_path, video_url) as (path, trusted):
        return await _upload(
            channel,
            path,
            trusted,
            title,
            privacy,
            made_for_kids,
            synthetic_media,
            paid_product_placement,
            description,
            tags,
            category_id,
            default_language,
            audio_language,
            publish_at,
            playlist_id,
            thumbnail_path,
            notify_subscribers,
            allow_duplicate,
            ctx,
            translation=(translation_language, translation_title, translation_description),
        )


async def _upload(
    channel,
    file_path,
    trusted,
    title,
    privacy,
    made_for_kids,
    synthetic_media,
    paid_product_placement,
    description,
    tags,
    category_id,
    default_language,
    audio_language,
    publish_at,
    playlist_id,
    thumbnail_path,
    notify_subscribers,
    allow_duplicate,
    ctx,
    translation: tuple[str, str, str] = ("", "", ""),
) -> UploadResult:
    t_lang, t_title, t_desc = translation
    if t_lang and not (default_language and t_title):
        raise YtError("translation_language needs default_language and translation_title.")
    if t_lang and len(t_desc.encode("utf-8")) > 5000:
        raise YtError("translation_description is over YouTube's 5000-byte limit.")
    t0 = time.monotonic()
    tag = f"upload {channel} {Path(file_path).name}"
    log.info("%s: start", tag)
    chk, frames = await _check(
        channel, file_path, title, description, tags, privacy, publish_at, allow_duplicate, trusted
    )
    log.info("%s: checked in %.1fs ok=%s", tag, time.monotonic() - t0, chk.ok)
    if not chk.ok:
        raise YtError("Upload refused: " + " ".join(chk.blocked))
    acc, svc, units = await prepare(channel, "videos.insert", Runtime.settings.limits)
    log.info("%s: auth+quota ready at %.1fs", tag, time.monotonic() - t0)
    snippet = {"title": title, "description": description, "tags": tags, "categoryId": category_id}
    if default_language:
        snippet["defaultLanguage"] = default_language
    if audio_language:
        snippet["defaultAudioLanguage"] = audio_language
    status = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": made_for_kids,
        "containsSyntheticMedia": synthetic_media,
        "embeddable": True,
        "license": "youtube",
    }
    if publish_at:
        status["publishAt"] = publish_at
    body = {
        "snippet": snippet,
        "status": status,
        "paidProductPlacementDetails": {"hasPaidProductPlacement": paid_product_placement},
    }
    if t_lang:
        body["localizations"] = {t_lang: {"title": t_title, "description": t_desc}}
    mime = mimetypes.guess_type(chk.file)[0] or "video/*"
    media = MediaFileUpload(chk.file, mimetype=mime, chunksize=CHUNK, resumable=True)
    request = svc.videos().insert(
        part="snippet,status,paidProductPlacementDetails" + (",localizations" if t_lang else ""),
        body=body,
        media_body=media,
        notifySubscribers=notify_subscribers,
    )
    response = None
    try:
        while response is None:
            st, response = await anyio.to_thread.run_sync(lambda: request.next_chunk(num_retries=5))
            log.info("%s: %s at %.1fs", tag, f"{st.progress():.0%}" if st else "sent", time.monotonic() - t0)
            if st is not None and ctx is not None:
                await ctx.report_progress(round(st.progress() * 100, 1), 100, "uploading")
    except HttpError as e:
        err = from_http_error(e, acc.alias)
        log.warning("%s: YouTube error at %.1fs: %s", tag, time.monotonic() - t0, err)
        audit.record(acc.alias, "videos.insert", target=chk.file, units=units, ok=False, detail=str(err))
        raise err from e
    except (OSError, TimeoutError) as e:  # connection dropped mid-upload: no video was created
        log.warning("%s: network error at %.1fs: %s", tag, time.monotonic() - t0, e)
        audit.record(acc.alias, "videos.insert", target=chk.file, units=units, ok=False, detail=f"network: {e}")
        raise YtError(f"Upload interrupted by a network error ({e}). No video was created; try again.") from e
    vid = response["id"]
    log.info("%s: done %s in %.1fs", tag, vid, time.monotonic() - t0)
    asked = privacy
    privacy = response.get("status", {}).get("privacyStatus", privacy)  # what YouTube actually set
    audit.record(acc.alias, "videos.insert", target=vid, units=units, ok=True, detail=title)
    record_upload(acc.alias, vid, title, chk.sha256, frames, chk.duration_s)
    warnings = list(chk.warnings)
    if privacy != asked:
        warnings.append(
            f"Asked for '{asked}' but YouTube set '{privacy}'. YouTube can set a different privacy status "
            "based on the creator account's settings (some uploads default to private). Check YouTube Studio "
            "to change it."
        )
    label = response.get("status", {}).get("containsSyntheticMedia")  # write answers echo it; videos.list never does
    log.info("%s: altered/synthetic label asked=%s, YouTube answered=%s", tag, synthetic_media, label)
    if bool(label) != synthetic_media:
        warnings.append(
            f"Asked for the altered or synthetic content label = {synthetic_media}, but YouTube answered {label}. "
            "Check the video in YouTube Studio (Details > Altered content)."
        )
    thumb = added = False
    if thumbnail_path:
        try:
            await _set_thumbnail(channel, vid, thumbnail_path)
            thumb = True
        except YtError as e:
            warnings.append(
                f"Video uploaded, but the thumbnail failed: {e}. Retry with yt_thumbnail_set after processing."
            )
    if playlist_id:
        try:
            await call(
                channel,
                "playlistItems.insert",
                lambda s: s.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": vid}}
                    },
                ),
                Runtime.settings.limits,
                write=True,
                target=f"{playlist_id}+{vid}",
            )
            added = True
        except YtError as e:
            warnings.append(f"Video uploaded, but adding it to the playlist failed: {e}")
    when = f", goes public {publish_at}" if publish_at else ""
    await notify.send(
        "video.uploaded",
        acc.alias,
        f"Uploaded to {acc.title}: {title} ({privacy}{when})\nhttps://www.youtube.com/watch?v={vid}",
        {"video_id": vid, "title": title, "privacy": privacy, "publish_at": publish_at, "short": chk.will_be_short},
    )
    return UploadResult(
        video_id=vid,
        url=f"https://www.youtube.com/watch?v={vid}",
        studio_url=f"https://studio.youtube.com/video/{vid}/edit",
        privacy=privacy,
        publish_at=publish_at,
        will_be_short=chk.will_be_short,
        thumbnail_set=thumb,
        added_to_playlist=added,
        warnings=warnings,
        certification_notice=UPLOAD_CERTIFICATION,
        next_step="YouTube is processing the video; check with yt_upload_status before relying on it.",
    )


@tool(title="Upload processing status")
async def yt_upload_status(
    channel: Channel, video_id: Annotated[str, Field(description="The uploaded video's id.")]
) -> UploadStatus:
    """Check whether YouTube finished processing an upload, and why it failed or was rejected if it did
    (duplicate, copyright, length, terms). 1 quota unit."""
    res = await call(
        channel,
        "videos.list",
        lambda s: s.videos().list(part="status,processingDetails", id=video_id),
        Runtime.settings.limits,
    )
    items = res.get("items", [])
    if not items:
        raise YtError(f"Video {video_id} not found on this channel.")
    st, pd = items[0].get("status", {}), items[0].get("processingDetails", {})
    prog = pd.get("processingProgress", {})
    total = int(prog.get("partsTotal") or 0)
    return UploadStatus(
        video_id=video_id,
        upload_status=st.get("uploadStatus", ""),
        processing_status=pd.get("processingStatus", ""),
        processing_percent=(
            int(100 * int(prog.get("partsProcessed") or 0) / total)
            if total
            else (100 if pd.get("processingStatus") == "succeeded" else 0)
        ),
        time_left_s=int(prog.get("timeLeftMs") or 0) // 1000,
        failure_reason=st.get("failureReason", ""),
        rejection_reason=st.get("rejectionReason", ""),
        privacy=st.get("privacyStatus", ""),
        publish_at=st.get("publishAt", ""),
        url=f"https://www.youtube.com/watch?v={video_id}",
    )


async def _set_thumbnail(channel: str, video_id: str, image_path: str) -> None:
    path = safe_path(image_path, IMAGE_EXT, "Thumbnail")
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise YtError("Thumbnail is larger than 50 MB.")
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    await call(
        channel,
        "thumbnails.set",
        lambda s: s.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(path), mimetype=mime)),
        Runtime.settings.limits,
        write=True,
        target=video_id,
    )


@tool(title="Set a custom thumbnail", write=True)
async def yt_thumbnail_set(
    channel: Channel,
    video_id: Annotated[str, Field(description="Video to change.")],
    image_path: Annotated[
        str,
        Field(
            description="Absolute path of a jpg or png, up to 50 MB. 1280x720 for normal videos; Shorts thumbnails work once processing is done."
        ),
    ],
) -> ThumbResult:
    """Set a custom thumbnail on a video or Short. Needs a phone-verified channel. 50 quota units."""
    await _set_thumbnail(channel, video_id, image_path)
    return ThumbResult(
        video_id=video_id,
        thumbnail_set=True,
        note="YouTube may take a few minutes to show the new thumbnail everywhere.",
    )
