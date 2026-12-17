"""Shapes every REST response uses.

Success: ``{"data": <the tool's result>, "meta": {...}}``.
Error: RFC 9457 Problem Details (``application/problem+json``) with three extra fields: ``code``, ``next_step`` and
``request_id``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ErrorCode = Literal[
    "invalid_input",  # 400: a value the tool can't use
    "youtube_rejected",  # 400: YouTube refused the request
    "upload_refused",  # 400: preflight blocked the upload (duplicate, limits, file)
    "unauthorized",  # 401: missing or wrong token
    "channel_login",  # 403: the channel's saved Google login is missing, revoked or expired
    "not_found",  # 404: unknown endpoint, tool, channel or video
    "validation_failed",  # 422: the inputs don't match the schema
    "quota_exceeded",  # 429: the project's daily YouTube quota is used up
    "internal",  # 500: a bug; the request_id is in the server log
]

# Developer Policies III.E: derived scores may not be presented as YouTube data. Section III.L only allows extra
# metrics for audited developers with an approved quota-extension request, which this client does not have.
DERIVED_METRIC_NOTE = (
    "These views/day, A/B winner and SEO score figures are this product's own calculations, not YouTube metrics."
)

STATUS: dict[str, int] = {
    "invalid_input": 400,
    "youtube_rejected": 400,
    "upload_refused": 400,
    "unauthorized": 401,
    "channel_login": 403,
    "not_found": 404,
    "validation_failed": 422,
    "quota_exceeded": 429,
    "internal": 500,
}


class Meta(BaseModel):
    tool: str = Field(description="The tool that ran (same name as the MCP tool).")
    request_id: str = Field(description="Quote this when reporting a problem; it is in the server log.")
    duration_ms: int
    next_page_token: str = Field("", description="Pass back as page_token for the next page; empty = last page.")


class Envelope(BaseModel):
    data: Any = Field(description="The tool's result.")
    meta: Meta


class Problem(BaseModel):
    """RFC 9457 Problem Details."""

    type: str = Field(description="URI that names the error code.")
    title: str
    status: int
    detail: str = Field(description="What went wrong, in plain words.")
    instance: str = Field(description="The request path.")
    code: ErrorCode
    next_step: str = Field("", description="What to do about it, when known.")
    request_id: str
    errors: list[dict[str, Any]] = Field(default_factory=list, description="Per-field problems (validation_failed).")
