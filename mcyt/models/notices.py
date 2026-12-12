"""Result models for the notices tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


class NoticeTest(BaseModel):
    configured: dict[str, bool]
    results: dict[str, str]
    note: str
