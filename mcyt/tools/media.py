"""Local media helpers (need ffmpeg on the machine running the server): inspect a video, pick a thumbnail frame,
measure and fix loudness. No YouTube quota; nothing is uploaded."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from ..errors import YtError
from ..media.probe import VIDEO_EXT, have_ffmpeg, probe, safe_path
from ..models.media import Loudness, MediaInfo, Thumb
from ._registry import tool

FilePath = Annotated[str, Field(description="Absolute path of a local video file.")]
TARGET_LUFS = -14.0  # what YouTube normalises playback to


def _need_ffmpeg() -> None:
    if not have_ffmpeg():
        raise YtError("ffmpeg is not installed on the machine running this server (brew/apt/winget install ffmpeg).")


def _out_path(src: Path, out: str, suffix: str, ext: str, overwrite: bool) -> Path:
    p = Path(out).expanduser().resolve() if out else src.with_name(f"{src.stem}.{suffix}{ext}")
    if p.suffix.lower() != ext:
        raise YtError(f"Output must end in {ext}.")
    if p == src:
        raise YtError("Output would replace the source file; pick another name.")
    if p.exists() and not overwrite:
        raise YtError(f"{p} exists. Pass overwrite=true to replace it.")
    dirs = [Path(d).expanduser().resolve() for d in os.environ.get("MCYT_MEDIA_DIRS", "").split(":") if d]
    if dirs and not any(p.is_relative_to(d) for d in dirs):
        raise YtError(f"{p} is outside the allowed media folders (MCYT_MEDIA_DIRS).")
    return p


def _ffmpeg(args: list[str], timeout: int = 600) -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise YtError(f"ffmpeg failed: {r.stderr.strip()[-400:]}")
    return r.stderr


@tool(title="Inspect a local video", toolset="media", open_world=False)
async def yt_media_probe(file_path: FilePath) -> MediaInfo:
    """Length, resolution, frame rate, codecs and whether YouTube will treat it as a Short (vertical or square,
    3 minutes or less). Reads the file only."""
    src = safe_path(file_path, VIDEO_EXT, "Video")
    pr = probe(src)
    notes = list(pr.notes)
    if pr.probed and not pr.audio_codec:
        notes.append("No audio track.")
    if pr.probed and pr.duration_s > 180 and pr.height >= pr.width:
        notes.append("Vertical but longer than 3 minutes: it will be a normal video, not a Short.")
    return MediaInfo(
        file=str(src),
        size_mb=round(pr.size_bytes / 1024**2, 1),
        duration_s=round(pr.duration_s, 2),
        width=pr.width,
        height=pr.height,
        fps=pr.fps,
        video_codec=pr.video_codec,
        audio_codec=pr.audio_codec,
        vertical=pr.vertical,
        short_eligible=pr.short_eligible,
        notes=notes,
    )


@tool(title="Make a thumbnail from a video frame", toolset="media", write=True, open_world=False)
async def yt_media_thumbnail(
    file_path: FilePath,
    aspect: Annotated[
        Literal["16:9", "9:16"], Field(description="16:9 for normal videos (1280x720), 9:16 for Shorts (1080x1920).")
    ] = "16:9",
    at_second: Annotated[
        float,
        Field(ge=-1, description="Use the frame at this second; -1 = let ffmpeg pick the most typical sharp frame."),
    ] = -1,
    out_path: Annotated[
        str, Field(description="Where to save the .jpg; empty = next to the video as <name>.thumb.jpg.")
    ] = "",
    overwrite: Annotated[bool, Field(description="Replace out_path if it exists.")] = False,
) -> Thumb:
    """Save a frame of the video as a thumbnail-sized JPEG, centre-cropped to the aspect. Pick the frame yourself
    or let ffmpeg choose a representative one (it skips black and blurred frames). Then use yt_thumbnail_set."""
    _need_ffmpeg()
    src = safe_path(file_path, VIDEO_EXT, "Video")
    out = _out_path(src, out_path, "thumb", ".jpg", overwrite)
    w, h = (1280, 720) if aspect == "16:9" else (1080, 1920)
    crop = f"crop='min(iw,ih*{w}/{h})':'min(ih,iw*{h}/{w})',scale={w}:{h}"
    dur = probe(src).duration_s
    if at_second >= 0:
        if dur and at_second > dur:
            raise YtError(f"The video is only {dur:.1f} s long.")
        args, t = ["-ss", f"{at_second:.3f}", "-i", str(src), "-vf", crop], at_second
    else:  # skip the first and last 5 %: fades and end screens
        start = dur * 0.05 if dur else 0
        span = dur * 0.9 if dur else 0
        batch = max(1, min(int(span * 2) or 60, 600))  # 2 frames a second, all in one batch
        args = [
            "-ss",
            f"{start:.3f}",
            *(["-t", f"{span:.3f}"] if span else []),
            "-i",
            str(src),
            "-vf",
            f"fps=2,thumbnail={batch},{crop},showinfo",
        ]
        t = -1.0
    log = _ffmpeg(["-y", *args, "-frames:v", "1", "-q:v", "2", str(out)])
    if t < 0:  # read which frame the thumbnail filter took
        m = re.search(r"pts_time:([\d.]+)", log)
        t = round(start + float(m.group(1)), 2) if m else 0.0
    return Thumb(
        image_path=str(out),
        width=w,
        height=h,
        from_second=t,
        next_step="Look at the image; if it works, yt_thumbnail_set with image_path.",
    )


def _measure(src: Path) -> dict:
    log = _ffmpeg(
        ["-i", str(src), "-vn", "-af", f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"]
    )
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", log, re.S)
    if not m:
        raise YtError("Could not measure loudness (does the file have audio?).")
    return json.loads(m.group(0))


@tool(title="Measure (and fix) loudness", toolset="media", write=True, open_world=False)
async def yt_media_loudness(
    file_path: FilePath,
    fix: Annotated[
        bool, Field(description="Also write a copy normalised to -14 LUFS (video stream copied untouched).")
    ] = False,
    out_path: Annotated[str, Field(description="fix: where to save; empty = <name>.loud<ext> next to the video.")] = "",
    overwrite: Annotated[bool, Field(description="Replace out_path if it exists.")] = False,
) -> Loudness:
    """Measure integrated loudness (LUFS) and true peak. YouTube plays everything at about -14 LUFS: quieter
    videos sound weak next to others, louder ones are turned down and lose punch. fix=true writes a corrected copy
    with two-pass loudnorm; the original is never changed."""
    _need_ffmpeg()
    src = safe_path(file_path, VIDEO_EXT, "Video")
    m = _measure(src)
    i, tp = float(m["input_i"]), float(m["input_tp"])
    gap = i - TARGET_LUFS
    verdict = "about right" if abs(gap) <= 1.5 else f"{abs(gap):.1f} LU too {'loud' if gap > 0 else 'quiet'}"
    if tp > -1.0:
        verdict += "; peaks near clipping"
    fixed = ""
    if fix:
        out = _out_path(src, out_path, "loud", src.suffix.lower(), overwrite)
        af = (
            f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
            f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
            "linear=true"
        )
        _ffmpeg(
            [
                "-y",
                "-i",
                str(src),
                "-map",
                "0",
                "-c",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-af",
                af,
                str(out),
            ],
            timeout=3600,
        )
        fixed = str(out)
    return Loudness(
        file=str(src),
        integrated_lufs=round(i, 1),
        true_peak_dbtp=round(tp, 1),
        loudness_range_lu=round(float(m["input_lra"]), 1),
        verdict=verdict,
        fixed_file=fixed,
    )
