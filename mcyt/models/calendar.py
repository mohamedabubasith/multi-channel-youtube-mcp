"""Result models for the calendar tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


class Slot(BaseModel):
    channel: str
    video_id: str
    title: str
    when: str
    state: str  # scheduled | published
    likely_short: bool


class Calendar(BaseModel):
    from_date: str
    to_date: str
    slots: list[Slot]
    clashes: list[str]
    empty_days: dict[str, list[str]]
    note: str
