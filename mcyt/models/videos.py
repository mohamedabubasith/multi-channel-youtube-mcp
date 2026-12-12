"""Result models for the videos tools (shared by MCP and the REST API)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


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


class Deleted(BaseModel):
    video_id: str
    title: str
    deleted: bool
    note: str
