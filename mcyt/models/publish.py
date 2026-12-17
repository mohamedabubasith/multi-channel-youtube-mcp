"""Result models for the publish tools (shared by MCP and the REST API)."""

from __future__ import annotations

from pydantic import BaseModel, Field

# YouTube API Services Terms of Service 9.1: display this with the upload action. The tool call has no literal
# upload button, so it is returned in the result as well as shown in the tool description.
UPLOAD_CERTIFICATION = (
    "By clicking 'upload,' you certify that the content you are uploading complies with the YouTube Terms of "
    "Service (including the YouTube Community Guidelines) at https://www.youtube.com/t/terms. "
    "Please be sure not to violate others' copyright or privacy rights."
)


class Check(BaseModel):
    ok: bool
    blocked: list[str]
    warnings: list[str]
    file: str
    size_mb: float
    duration_s: float
    width: int
    height: int
    video_codec: str
    audio_codec: str
    will_be_short: bool
    sha256: str
    quota_note: str


class UploadResult(BaseModel):
    video_id: str
    url: str
    studio_url: str
    privacy: str
    publish_at: str
    will_be_short: bool
    thumbnail_set: bool
    added_to_playlist: bool
    warnings: list[str]
    certification_notice: str = Field(default=UPLOAD_CERTIFICATION, description="Required upload certification.")
    next_step: str


class UploadStatus(BaseModel):
    video_id: str
    upload_status: str
    processing_status: str
    processing_percent: int
    time_left_s: int
    failure_reason: str
    rejection_reason: str
    privacy: str
    publish_at: str
    url: str


class ThumbResult(BaseModel):
    video_id: str
    thumbnail_set: bool
    note: str
