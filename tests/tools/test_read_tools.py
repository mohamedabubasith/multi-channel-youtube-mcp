"""Call the read tools through a real in-memory MCP client against a fake YouTube API."""

import pytest
from mcp.client import Client

from mcyt.config import Settings
from mcyt.server import build_server
from tests.conftest import CH, mine

pytestmark = pytest.mark.anyio


def _video(vid, title, dur, privacy="public", views="10"):
    return {
        "id": vid,
        "snippet": {"title": title, "publishedAt": "2026-12-01T00:00:00Z"},
        "status": {"privacyStatus": privacy, "uploadStatus": "processed", "containsSyntheticMedia": True},
        "contentDetails": {"duration": dur},
        "statistics": {"viewCount": views, "likeCount": "2", "commentCount": "1"},
    }


async def test_videos_list_uses_uploads_playlist_and_filters(channel, fake_api):
    fake_api(
        mine(),
        {"items": [{"contentDetails": {"videoId": "a"}}, {"contentDetails": {"videoId": "b"}}], "nextPageToken": "N"},
        {"items": [_video("a", "Short one", "PT45S"), _video("b", "Long one", "PT12M", "private")]},
    )
    async with Client(build_server(Settings())) as c:
        r = await c.call_tool("yt_videos_list", {"channel": "main", "kind": "short"})
    assert not r.is_error
    data = r.structured_content
    assert [v["video_id"] for v in data["videos"]] == ["a"]
    assert data["videos"][0]["likely_short"] and data["videos"][0]["synthetic_media"]
    assert data["next_page_token"] == "N"


async def test_quota_is_charged(channel, fake_api):
    fake_api(mine(), {"items": [{"id": CH, "snippet": {"title": "T"}, "statistics": {"subscriberCount": "5"}}]})
    async with Client(build_server(Settings())) as c:
        await c.call_tool("yt_channel_get", {"channel": "main"})
        q = (await c.call_tool("yt_quota_status", {})).structured_content
    assert q["units"]["used"] == 2  # channel check + channels.list


async def test_unknown_channel_is_a_clear_tool_error(channel, fake_api):
    async with Client(build_server(Settings())) as c:
        r = await c.call_tool("yt_channel_get", {"channel": "nope"})
    assert r.is_error and "Known aliases: main" in r.content[0].text


async def test_token_for_wrong_channel_is_refused(channel, fake_api):
    fake_api(mine("UCsomeoneelse"))
    async with Client(build_server(Settings())) as c:
        r = await c.call_tool("yt_playlists_list", {"channel": "main"})
    assert r.is_error and "no longer points at channel" in r.content[0].text


async def test_youtube_error_becomes_actionable(channel, fake_api):
    fake_api(mine())
    fake_api({"error": {"code": 404, "message": "x", "errors": [{"reason": "playlistNotFound"}]}}, status="404")
    async with Client(build_server(Settings())) as c:
        r = await c.call_tool("yt_videos_list", {"channel": "main"})
    assert r.is_error and "Next step" in r.content[0].text
