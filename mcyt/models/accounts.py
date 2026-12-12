"""Result models for the accounts tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


class AccountInfo(BaseModel):
    alias: str
    channel_id: str
    title: str
    signed_in: bool
    analytics_access: bool
    revenue_access: bool


class AccountsList(BaseModel):
    channels: list[AccountInfo]
    how_to_add: str
