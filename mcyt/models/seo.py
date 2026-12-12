"""Result models for the seo tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel

from .changes import ChangeView


class Check(BaseModel):
    check: str
    passed: bool
    points: int
    fix: str


class SeoScore(BaseModel):
    score: int
    grade: str
    checks: list[Check]
    target: str


class BulkPlan(BaseModel):
    channel: str
    operation: str
    planned: list[ChangeView]
    unchanged: list[str]
    next_step: str
