"""Result models for the analytics tools (shared by MCP and the REST API)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class Report(BaseModel):
    channel: str
    report: str
    start_date: str
    end_date: str
    columns: list[str]
    rows: list[dict[str, Any]]
    note: str


class Threshold(BaseModel):
    name: str
    needed: str
    have: str
    met: bool


class YppProgress(BaseModel):
    channel: str
    subscribers: int
    public_watch_hours_365d: float
    shorts_views_90d: int
    uploads_90d: int
    full_ypp: list[Threshold]
    early_ypp: list[Threshold]
    note: str


class ChannelStats(BaseModel):
    channel: str
    subscribers: int
    views: int
    engaged_views: int
    watch_hours: float
    avg_view_percentage: float
    subscribers_net: int
    likes: int
    comments: int


class Comparison(BaseModel):
    start_date: str
    end_date: str
    channels: list[ChannelStats]


class Weekday(BaseModel):
    weekday: str
    avg_views: float
    avg_subscribers_net: float


class ScheduleAdvice(BaseModel):
    channel: str
    best_weekdays: list[Weekday]
    note: str


class ReportingItem(BaseModel):
    id: str
    name: str
    detail: str


class ReportingList(BaseModel):
    channel: str
    action: str
    items: list[ReportingItem]
    note: str


class ReportData(BaseModel):
    channel: str
    job_id: str
    report_date: str
    columns: list[str]
    rows: list[list[str]]
    total_rows: int
    note: str
