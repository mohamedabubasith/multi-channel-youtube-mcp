"""Result models for the playlists tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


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


class PlaylistSaved(BaseModel):
    playlist_id: str
    created: bool
    url: str
    change_id: str
    note: str


class PlaylistDeleted(BaseModel):
    playlist_id: str
    deleted: bool


class Item(BaseModel):
    item_id: str
    video_id: str
    title: str
    position: int


class ItemsResult(BaseModel):
    playlist_id: str
    action: str
    items: list[Item]
    next_page_token: str
    note: str
