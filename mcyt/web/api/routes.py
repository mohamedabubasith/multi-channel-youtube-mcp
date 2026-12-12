"""The named REST endpoints. Each one is a method + path that runs one tool; path parameters become tool inputs.

GET reads the other inputs from the query string, POST/PUT from a JSON body. A route with `files` takes
multipart/form-data instead: each file field is saved on the server and fills the named tool input. Every loaded
tool is also reachable as `POST /api/tools/{name}` with a JSON body.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    tool: str
    summary: str
    tag: str
    files: dict[str, str] = field(default_factory=dict)  # form file field -> tool input (a saved file path)
    required_files: tuple[str, ...] = ()


ROUTES: list[Route] = [
    Route("GET", "/api/channels", "yt_accounts_list", "List channels", "channels"),
    Route("GET", "/api/channels/{channel}", "yt_channel_get", "Channel details", "channels"),
    Route("GET", "/api/channels/{channel}/videos", "yt_videos_list", "List videos", "videos"),
    Route(
        "GET",
        "/api/channels/{channel}/videos/{video_ids}",
        "yt_video_get",
        "Get videos by id (comma-separate several)",
        "videos",
    ),
    Route(
        "POST",
        "/api/channels/{channel}/uploads",
        "yt_video_upload",
        "Upload a video from a video_url or a server path",
        "uploads",
    ),
    Route(
        "POST",
        "/api/channels/{channel}/uploads/file",
        "yt_video_upload",
        "Upload a video file (multipart)",
        "uploads",
        files={"video": "file_path", "thumbnail": "thumbnail_path"},
        required_files=("video",),
    ),
    Route(
        "POST",
        "/api/channels/{channel}/uploads/check",
        "yt_upload_preflight",
        "Check a video (video_url or server path) before upload, no quota",
        "uploads",
    ),
    Route(
        "POST",
        "/api/channels/{channel}/uploads/check/file",
        "yt_upload_preflight",
        "Check a video file (multipart) before upload, no quota",
        "uploads",
        files={"video": "file_path"},
        required_files=("video",),
    ),
    Route(
        "GET",
        "/api/channels/{channel}/videos/{video_id}/status",
        "yt_upload_status",
        "Upload processing status",
        "uploads",
    ),
    Route(
        "PUT",
        "/api/channels/{channel}/videos/{video_id}/thumbnail",
        "yt_thumbnail_set",
        "Set a custom thumbnail (multipart image)",
        "uploads",
        files={"image": "image_path"},
        required_files=("image",),
    ),
    Route(
        "POST",
        "/api/channels/{channel}/videos/{video_id}/captions",
        "yt_caption_upload",
        "Add a caption track (multipart .srt/.vtt)",
        "uploads",
        files={"caption": "file_path"},
        required_files=("caption",),
    ),
    Route("GET", "/api/comments/inbox", "yt_comments_inbox", "Comment inbox (all channels)", "comments"),
    Route(
        "POST",
        "/api/channels/{channel}/comments/{thread_id}/reply",
        "yt_comment_reply",
        "Reply to a comment",
        "comments",
    ),
    Route("GET", "/api/channels/{channel}/analytics", "yt_analytics_report", "Analytics report", "analytics"),
    Route("GET", "/api/calendar", "yt_calendar", "Publishing calendar (all channels)", "channels"),
    Route("GET", "/api/quota", "yt_quota_status", "Quota status", "account"),
    Route("POST", "/api/changes/apply", "yt_changes_apply", "Apply previewed changes", "changes"),
]
