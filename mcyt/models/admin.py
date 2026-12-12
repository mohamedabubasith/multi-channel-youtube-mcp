"""Result models for the admin tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


class Done(BaseModel):
    channel: str
    done: str
    details: dict


class Section(BaseModel):
    section_id: str
    type: str
    title: str
    position: int
    playlist_ids: list[str]


class Sections(BaseModel):
    channel: str
    sections: list[Section]
    note: str = ""


class Subscription(BaseModel):
    subscription_id: str
    channel_id: str
    title: str


class Subscriptions(BaseModel):
    channel: str
    subscriptions: list[Subscription]
    next_page_token: str
    note: str = ""


class Member(BaseModel):
    name: str
    channel_id: str
    level: str
    member_since: str
    months: int


class Members(BaseModel):
    channel: str
    levels: list[str]
    members: list[Member]
    next_page_token: str
