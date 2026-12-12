"""Result models for the media tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


class MediaInfo(BaseModel):
    file: str
    size_mb: float
    duration_s: float
    width: int
    height: int
    fps: float
    video_codec: str
    audio_codec: str
    vertical: bool
    short_eligible: bool
    notes: list[str]


class Thumb(BaseModel):
    image_path: str
    width: int
    height: int
    from_second: float
    next_step: str


class Loudness(BaseModel):
    file: str
    integrated_lufs: float
    true_peak_dbtp: float
    loudness_range_lu: float
    verdict: str
    fixed_file: str
