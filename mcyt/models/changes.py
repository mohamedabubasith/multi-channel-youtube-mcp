"""Result models for the changes tools (shared by MCP and the REST API)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class FieldDiff(BaseModel):
    field: str
    before: Any
    after: Any


class ChangeView(BaseModel):
    change_id: str
    channel: str
    resource: str
    target: str
    status: str
    diff: list[FieldDiff]
    next_step: str


class ApplyResult(BaseModel):
    applied: list[ChangeView]
    failed: dict[str, str]
    units_used: int


class ChangeList(BaseModel):
    changes: list[ChangeView]
