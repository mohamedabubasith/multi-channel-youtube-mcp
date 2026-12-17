"""Result models for the abtest tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Variant(BaseModel):
    index: int
    title: str
    thumbnail: str
    days_counted: int
    views: int
    views_per_day: float = Field(
        description="Our own views/day, calculated locally from Analytics views; not from YouTube."
    )


class AbTest(BaseModel):
    test_id: str
    channel: str
    video_id: str
    status: str
    days_each: int
    showing: int
    next_switch: str
    variants: list[Variant]
    winner: int = Field(description="Our own choice from locally calculated views/day; not a YouTube ranking.")
    note: str


class AbTests(BaseModel):
    tests: list[AbTest]
    note: str = ""
