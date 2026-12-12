"""Result models for the quota tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel


class Bucket(BaseModel):
    used: int
    limit: int
    left: int


class QuotaStatus(BaseModel):
    day_pacific: str
    resets_at: str
    units: Bucket
    uploads: Bucket
    searches: Bucket
    note: str


class AuditEntry(BaseModel):
    ts: str
    channel: str
    method: str
    target: str
    units: int
    ok: bool
    detail: str


class History(BaseModel):
    entries: list[AuditEntry]
