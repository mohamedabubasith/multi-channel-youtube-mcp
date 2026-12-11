"""Errors that tell the AI (and the person) what went wrong and what to do next."""

from __future__ import annotations

import json

from mcp.server.mcpserver.exceptions import ToolError


class YtError(ToolError):
    """A tool failure with a clear message. Raised as an MCP tool error (isError=true), not a crash."""


class QuotaError(YtError):
    pass


class AccountError(YtError):
    pass


_HINTS = {
    "quotaExceeded": "The Google Cloud project's daily YouTube quota is used up. It resets at midnight Pacific time.",
    "dailyLimitExceeded": "The Google Cloud project's daily YouTube quota is used up. It resets at midnight Pacific time.",
    "uploadLimitExceeded": "This channel hit YouTube's own upload limit for today. Try again tomorrow.",
    "insufficientPermissions": "The saved token lacks a needed scope. Run `mcyt auth add {alias}` again and approve all requested access.",
    "forbidden": "This Google account is not allowed to do that on this channel (owner or manager rights needed).",
    "channelNotFound": "Channel not found. Check the alias with yt_accounts_list.",
    "videoNotFound": "Video not found on this channel. Check the id with yt_videos_list.",
    "playlistNotFound": "Playlist not found. Check the id with yt_playlists_list.",
    "commentsDisabled": "Comments are turned off for this video.",
    "invalidValue": "A value was rejected by YouTube. Check the field named in the message.",
}


def from_http_error(err: Exception, alias: str = "") -> YtError:
    """Turn a googleapiclient HttpError (or auth error) into a YtError with a next step."""
    status = getattr(getattr(err, "resp", None), "status", None)
    reason, message = "", str(err)
    content = getattr(err, "content", b"") or b""
    try:
        body = json.loads(content.decode() if isinstance(content, bytes) else content)
        e = body.get("error", {})
        message = e.get("message", message)
        errs = e.get("errors") or []
        if errs:
            reason = errs[0].get("reason", "")
    except (ValueError, AttributeError):
        pass
    if "invalid_grant" in str(err):
        return AccountError(
            f"The saved login for '{alias}' was revoked or expired. Run `mcyt auth add {alias}` to sign in again. "
            "If this happens every 7 days, set the OAuth consent screen to 'In production' in Google Cloud."
        )
    hint = _HINTS.get(reason, "").format(alias=alias or "<alias>")
    cls = QuotaError if reason in ("quotaExceeded", "dailyLimitExceeded") else YtError
    parts = [f"YouTube API error{f' {status}' if status else ''}{f' ({reason})' if reason else ''}: {message}"]
    if hint:
        parts.append(f"Next step: {hint}")
    return cls(" ".join(parts))
