"""Result models for the channels tools (shared by MCP and the REST API)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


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
