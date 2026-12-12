"""Result models for the captions tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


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


class CaptionDone(BaseModel):
    caption_id: str
    video_id: str
    note: str


class CaptionText(BaseModel):
    caption_id: str
    format: str
    saved_to: str
    text: str
