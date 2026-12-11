"""Captions (subtitles): list, upload, replace, download, delete. Caption calls are expensive in quota (200-450)."""

from __future__ import annotations

from typing import Annotated, Literal

from googleapiclient.http import MediaFileUpload
from pydantic import BaseModel, Field

from ..auth.clients import call
from ..errors import YtError
from ..media.probe import CAPTION_EXT, safe_path
from ._registry import Channel, Runtime, tool

VideoId = Annotated[str, Field(description="The video.")]


class Track(BaseModel):
    caption_id: str
    language: str
    name: str
    kind: str
    is_draft: bool
    auto_generated: bool
    last_updated: str


class Tracks(BaseModel):
    video_id: str
    tracks: list[Track]


@tool(title="List caption tracks", toolset="captions")
async def yt_captions_list(channel: Channel, video_id: VideoId) -> Tracks:
    """List a video's caption tracks (languages, drafts, auto-generated). 50 quota units."""
    res = await call(channel, "captions.list", lambda s: s.captions().list(part="snippet", videoId=video_id),
                     Runtime.settings.limits)
    return Tracks(video_id=video_id, tracks=[Track(
        caption_id=c["id"], language=c["snippet"].get("language", ""), name=c["snippet"].get("name", ""),
        kind=c["snippet"].get("trackKind", ""), is_draft=bool(c["snippet"].get("isDraft")),
        auto_generated=c["snippet"].get("trackKind") == "asr", last_updated=c["snippet"].get("lastUpdated", ""),
    ) for c in res.get("items", [])])


class CaptionDone(BaseModel):
    caption_id: str
    video_id: str
    note: str


CaptionFile = Annotated[str, Field(description="Absolute path of the caption file (.srt, .vtt, .sbv, .ttml, ...).")]


@tool(title="Upload a caption track", toolset="captions", write=True, idempotent=False)
async def yt_caption_upload(
    channel: Channel,
    video_id: VideoId,
    file_path: CaptionFile,
    language: Annotated[str, Field(description="BCP-47 language of the captions, e.g. 'en', 'ta'.")],
    name: Annotated[str, Field(description="Track name shown to viewers; empty for the default track.")] = "",
    draft: Annotated[bool, Field(description="Upload as a draft (not shown to viewers).")] = False,
) -> CaptionDone:
    """Add a caption/subtitle track in one language to a video. 400 quota units."""
    path = safe_path(file_path, CAPTION_EXT, "Caption file")
    res = await call(channel, "captions.insert", lambda s: s.captions().insert(
        part="snippet", body={"snippet": {"videoId": video_id, "language": language, "name": name, "isDraft": draft}},
        media_body=MediaFileUpload(str(path), mimetype="application/octet-stream")),
        Runtime.settings.limits, write=True, target=f"{video_id}:{language}")
    return CaptionDone(caption_id=res.get("id", ""), video_id=video_id, note="Uploaded.")


@tool(title="Replace a caption track", toolset="captions", write=True)
async def yt_caption_update(
    channel: Channel,
    caption_id: Annotated[str, Field(description="Track id from yt_captions_list.")],
    file_path: Annotated[str, Field(description="New caption file to replace the text; empty = keep text.")] = "",
    draft: Annotated[Literal["keep", "yes", "no"], Field(description="Publish (no) or unpublish (yes) the track.")] = "keep",
) -> CaptionDone:
    """Replace a caption track's text with a new file and/or publish or unpublish it. 450 quota units."""
    if not file_path and draft == "keep":
        raise YtError("Nothing to change: give file_path and/or draft.")
    body: dict = {"id": caption_id}
    if draft != "keep":
        body["snippet"] = {"isDraft": draft == "yes"}
    kw: dict = {"part": "snippet", "body": body}
    if file_path:
        kw["media_body"] = MediaFileUpload(str(safe_path(file_path, CAPTION_EXT, "Caption file")),
                                           mimetype="application/octet-stream")
    await call(channel, "captions.update", lambda s: s.captions().update(**kw), Runtime.settings.limits,
               write=True, target=caption_id)
    return CaptionDone(caption_id=caption_id, video_id="", note="Updated.")


class CaptionText(BaseModel):
    caption_id: str
    format: str
    saved_to: str
    text: str


@tool(title="Download a caption track", toolset="captions")
async def yt_caption_download(
    channel: Channel,
    caption_id: Annotated[str, Field(description="Track id from yt_captions_list (own videos only).")],
    fmt: Annotated[Literal["srt", "vtt", "sbv", "ttml"], Field(description="File format.")] = "srt",
    save_to: Annotated[str, Field(description="Absolute file path to save to; empty = return the text.")] = "",
) -> CaptionText:
    """Download a caption track of one of your videos as SRT/VTT/SBV/TTML, returned as text or saved to a file.
    200 quota units."""
    raw = await call(channel, "captions.download", lambda s: s.captions().download(id=caption_id, tfmt=fmt),
                     Runtime.settings.limits)
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    if save_to:
        from pathlib import Path

        out = Path(save_to).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        return CaptionText(caption_id=caption_id, format=fmt, saved_to=str(out), text="")
    return CaptionText(caption_id=caption_id, format=fmt, saved_to="", text=text[:50_000])


@tool(title="Delete a caption track", toolset="captions", write=True, destructive=True)
async def yt_caption_delete(
    channel: Channel,
    caption_id: Annotated[str, Field(description="Track id from yt_captions_list.")],
    confirm: Annotated[bool, Field(description="Must be true. Cannot be undone.")] = False,
) -> CaptionDone:
    """Delete a caption track. Needs confirm=true. 50 quota units."""
    if not confirm:
        raise YtError("Not deleted: pass confirm=true.")
    await call(channel, "captions.delete", lambda s: s.captions().delete(id=caption_id), Runtime.settings.limits,
               write=True, target=caption_id)
    return CaptionDone(caption_id=caption_id, video_id="", note="Deleted.")
