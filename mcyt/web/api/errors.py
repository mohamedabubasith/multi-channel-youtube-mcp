"""Turn any failure into an RFC 9457 problem response with a fixed error code and HTTP status."""

from __future__ import annotations

import logging
import re

from pydantic import ValidationError
from starlette.responses import JSONResponse

from ...errors import AccountError, QuotaError, YtError
from ...models.common import STATUS, Problem

log = logging.getLogger(__name__)
TYPE_BASE = "https://github.com/mohamedabubasith/multi-channel-youtube-mcp/blob/main/docs/REST.md#"
TITLES = {
    "invalid_input": "Invalid input",
    "youtube_rejected": "YouTube rejected the request",
    "upload_refused": "Upload refused",
    "unauthorized": "Unauthorized",
    "channel_login": "Channel login needed",
    "not_found": "Not found",
    "validation_failed": "Validation failed",
    "quota_exceeded": "Quota exceeded",
    "internal": "Internal error",
}


class ApiError(Exception):
    def __init__(self, code: str, detail: str, next_step: str = "", errors: list | None = None) -> None:
        super().__init__(detail)
        self.code, self.detail, self.next_step, self.errors = code, detail, next_step, errors or []


def classify(exc: BaseException) -> ApiError:
    if isinstance(exc, ApiError):
        return exc
    if isinstance(exc, ValidationError):
        errs = [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        return ApiError("validation_failed", f"{len(errs)} input problem(s).", errors=errs)
    if isinstance(exc, YtError):
        text = str(exc)
        detail, _, next_step = text.partition(" Next step: ")
        if isinstance(exc, QuotaError):
            code = "quota_exceeded"
        elif isinstance(exc, AccountError):
            code = "channel_login"
        elif text.startswith("Upload refused"):
            code = "upload_refused"
        elif text.startswith("YouTube API error"):
            code = "not_found" if re.match(r"YouTube API error 404\b", text) else "youtube_rejected"
        elif "not found" in text.lower():
            code = "not_found"
        else:
            code = "invalid_input"
        return ApiError(code, detail.strip(), next_step.strip())
    return ApiError("internal", "Something went wrong on the server.", "Report the request_id.")


def problem(exc: BaseException, *, path: str, request_id: str) -> JSONResponse:
    err = classify(exc)
    if err.code == "internal":
        log.exception("request %s failed", request_id, exc_info=exc)
    body = Problem(
        type=TYPE_BASE + err.code,
        title=TITLES[err.code],
        status=STATUS[err.code],
        detail=err.detail,
        instance=path,
        code=err.code,
        next_step=err.next_step,
        request_id=request_id,
        errors=err.errors,
    )
    headers = {"WWW-Authenticate": "Bearer"} if err.code == "unauthorized" else None
    return JSONResponse(
        body.model_dump(), status_code=body.status, media_type="application/problem+json", headers=headers
    )
