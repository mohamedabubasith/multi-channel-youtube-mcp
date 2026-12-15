"""Phase 3 tools against the fake API: analytics, captions, calendar, SEO score, bulk edits; resources and prompts."""

from datetime import UTC, datetime, timedelta

import pytest
from mcp.client import Client

from mcyt.config import Settings, parse_toolsets
from mcyt.server import build_server
from mcyt.tools.seo import score_metadata
from tests.conftest import CH, mine

pytestmark = pytest.mark.anyio


def _server():
    return build_server(Settings(toolsets=parse_toolsets("all")))


def _iso(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _uploads(*videos: tuple[str, str, str]) -> tuple[dict, dict]:
    """playlistItems + videos.list responses for (id, privacy, time) triples."""
    items = [{"contentDetails": {"videoId": v}} for v, _, _ in videos]
    full = [
        {
            "id": v,
            "snippet": {"title": f"T {v}", "publishedAt": t if p == "public" else _iso(-500)},
            "status": {"privacyStatus": p, **({"publishAt": t} if p == "private" else {})},
            "contentDetails": {"duration": "PT45S"},
        }
        for v, p, t in videos
    ]
    return {"items": items}, {"items": full}


async def test_analytics_overview_maps_columns_to_rows(channel, fake_api):
    fake_api(mine(), {"columnHeaders": [{"name": "views"}, {"name": "likes"}], "rows": [[120, 7]]})
    async with Client(_server()) as c:
        r = (
            await c.call_tool("yt_analytics_report", {"channel": "main", "report": "overview", "days": 7})
        ).structured_content
    assert r["columns"] == ["views", "likes"] and r["rows"] == [{"views": 120, "likes": 7}]


async def test_retention_needs_a_video(channel, fake_api):
    async with Client(_server()) as c:
        r = await c.call_tool("yt_analytics_report", {"channel": "main", "report": "retention"})
    assert r.is_error and "video_id" in r.content[0].text


async def test_captions_list(channel, fake_api):
    fake_api(mine(), {"items": [{"id": "cap1", "snippet": {"language": "ta", "name": "", "trackKind": "asr"}}]})
    async with Client(_server()) as c:
        r = (await c.call_tool("yt_captions_list", {"channel": "main", "video_id": "v1"})).structured_content
    assert r["tracks"][0]["language"] == "ta" and r["tracks"][0]["auto_generated"]


async def test_calendar_sorts_and_flags_clashes(channel, fake_api):
    fake_api(
        mine(),
        *_uploads(
            ("a", "private", _iso(30)),
            ("b", "private", _iso(30.5)),
            ("c", "public", _iso(-24)),
            ("d", "private", _iso(24 * 40)),
        ),
    )
    async with Client(_server()) as c:
        r = (await c.call_tool("yt_calendar", {"days_ahead": 7})).structured_content
    assert [s["video_id"] for s in r["slots"]] == ["c", "a", "b"]  # d is past the window
    assert len(r["clashes"]) == 1 and "30 min apart" in r["clashes"][0]
    assert r["slots"][0]["state"] == "published" and r["slots"][1]["state"] == "scheduled"


def test_seo_score_rewards_good_metadata_and_explains_failures():
    bad = score_metadata("WOW!!!", "", [])
    assert bad.grade == "D" and all(c.fix for c in bad.checks if not c.passed)
    good = score_metadata(
        "Why the Moon Has Phases, Explained Simply",
        "Why does the Moon change shape? The Moon has phases because sunlight hits it from different angles "
        "as it circles Earth. #space #moon",
        ["moon phases", "moon", "astronomy for kids"],
        duration_s=50,
        category_id="27",
        default_language="en",
        audio_language="en",
        localizations=1,
    )
    assert good.score == 100 and good.grade == "A"


def _item(vid: str, desc: str) -> dict:
    return {
        "id": vid,
        "snippet": {"title": f"T {vid}", "description": desc, "tags": ["x"], "categoryId": "22"},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False},
    }


async def test_bulk_plan_then_apply_many(channel, fake_api):
    footer = "Subscribe: youtube.com/@example"
    fake_api(mine(), {"items": [_item("v1", "one"), _item("v2", f"two\n\n{footer}"), _item("v3", "three")]})
    async with Client(_server()) as c:
        plan = (
            await c.call_tool(
                "yt_bulk_metadata_plan",
                {
                    "channel": "main",
                    "video_ids": ["v1", "v2", "v3", "v4"],
                    "operation": "append_description",
                    "text": footer,
                },
            )
        ).structured_content
        assert [p["target"] for p in plan["planned"]] == ["v1", "v3"] and plan["unchanged"] == ["v2", "v4 (not found)"]
        ids = [p["change_id"] for p in plan["planned"]]
        # v1: re-check matches, update ok. v3: someone edited it since, so it is skipped.
        fake_api({"items": [_item("v1", "one")]}, {"id": "v1"}, {"items": [_item("v3", "edited")]})
        done = (await c.call_tool("yt_changes_apply", {"change_ids": ids})).structured_content
    assert [a["target"] for a in done["applied"]] == ["v1"] and list(done["failed"]) == [ids[1]]
    assert done["units_used"] == 51


async def test_resources_and_prompts(channel):
    async with Client(_server()) as c:
        uris = {str(r.uri) for r in (await c.list_resources()).resources}
        prompts = {p.name for p in (await c.list_prompts()).prompts}
        body = (await c.read_resource("youtube://channels")).contents[0].text
    assert {"youtube://channels", "youtube://quota"} <= uris
    assert {"weekly_review", "triage_comments", "publish_short"} <= prompts
    assert CH in body


async def test_read_only_hides_the_publish_prompt(channel):
    async with Client(build_server(Settings(read_only=True))) as c:
        prompts = {p.name for p in (await c.list_prompts()).prompts}
    assert "publish_short" not in prompts and "weekly_review" in prompts


async def test_ypp_counts_shorts_by_youtubes_lower_case_value(channel, fake_api):
    """YouTube answers creatorContentType as `shorts` / `videoOnDemand` (checked against the real API, 2026-12-15)."""
    fake_api(
        mine(),
        {"items": [{"statistics": {"subscriberCount": "63"}}]},
        {
            "columnHeaders": [{"name": "creatorContentType"}, {"name": "estimatedMinutesWatched"}],
            "rows": [["shorts", 600], ["videoOnDemand", 120]],
        },
        {
            "columnHeaders": [{"name": "creatorContentType"}, {"name": "engagedViews"}],
            "rows": [["shorts", 3124], ["videoOnDemand", 77]],
        },
        {"items": []},
    )
    async with Client(_server()) as c:
        r = await c.call_tool("yt_ypp_progress", {"channel": "main"})
    assert not r.is_error, r.content[0].text
    d = r.structured_content
    assert d["shorts_views_90d"] == 3124
    assert d["public_watch_hours_365d"] == 2.0  # long-form only
