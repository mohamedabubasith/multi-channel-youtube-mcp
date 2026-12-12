"""A/B tests of titles and thumbnails: show each variant for N days in turn, compare views per day from Analytics,
then keep the winner. YouTube's own "Test & compare" splits viewers at the same time; the API cannot, so this runs
variants one after another. Rotation happens on `tick`: run `mcyt ab tick` hourly from cron (the HTTP server does
it by itself)."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import Field

from .. import notify
from ..auth.clients import call
from ..auth.store import resolve
from ..errors import YtError
from ..media.probe import IMAGE_EXT, safe_path
from ..models.abtest import AbTest, AbTests, Variant
from ..safety import changes as ch
from ..safety.state import db
from ._registry import Runtime, tool
from ._util import writable
from .analytics import _query
from .changes import apply_change
from .publish import _set_thumbnail

ANALYTICS_LAG_DAYS = 3


def _now() -> datetime:  # tests move the clock
    return datetime.now(UTC)


def _load(test_id: str = "", status: tuple[str, ...] = ()) -> list[dict]:
    q, args = "SELECT * FROM ab_tests", []
    if test_id:
        q, args = q + " WHERE id=?", [test_id]
    elif status:
        q, args = q + f" WHERE status IN ({','.join('?' * len(status))})", list(status)
    cur = db().execute(q + " ORDER BY ts DESC", args)
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    for r in rows:
        r["variants"], r["windows"] = json.loads(r["variants"]), json.loads(r["windows"])
    if test_id and not rows:
        raise YtError(f"No A/B test with id '{test_id}'.")
    return rows


def _save(t: dict) -> None:
    db().execute(
        "UPDATE ab_tests SET windows=?, ended_at=?, status=?, winner=?, result=? WHERE id=?",
        (json.dumps(t["windows"]), t["ended_at"], t["status"], t["winner"], t["result"], t["id"]),
    )


async def _show(t: dict, idx: int) -> None:
    """Put variant idx live: title through the change log (undoable, stale-checked), thumbnail directly."""
    v = t["variants"][idx]
    if v["title"]:
        res = await call(
            t["channel"],
            "videos.list",
            lambda s: s.videos().list(part="snippet", id=t["video_id"]),
            Runtime.settings.limits,
        )
        if not res.get("items"):
            raise YtError(f"Video {t['video_id']} no longer exists.")
        before = writable("videos", res["items"][0], ["snippet"])
        after = json.loads(json.dumps(before))
        after["snippet"]["title"] = v["title"]
        if after != before:
            await apply_change(ch.plan(t["channel"], "videos", t["video_id"], "snippet", before, after))
    if v["thumbnail"]:
        await _set_thumbnail(t["channel"], t["video_id"], v["thumbnail"])


def _window_of(t: dict, d: date) -> int:
    """Which variant was live at noon UTC on day d (-1 = none: before the test or after it ended)."""
    noon = datetime(d.year, d.month, d.day, 12, tzinfo=UTC)
    if t["ended_at"] and noon >= datetime.fromisoformat(t["ended_at"]):
        return -1
    live = -1
    for w in t["windows"]:
        if datetime.fromisoformat(w["start"]) <= noon:
            live = w["variant"]
    return live


async def _scores(t: dict) -> list[Variant]:
    first = datetime.fromisoformat(t["windows"][0]["start"]).date()
    last = (_now() - timedelta(days=ANALYTICS_LAG_DAYS)).date()
    per = {i: [0, 0] for i in range(len(t["variants"]))}
    if last >= first:
        _, rows = await _query(
            t["channel"], first.isoformat(), last.isoformat(), "views", "day", f"video=={t['video_id']}", "day"
        )
        for r in rows:
            idx = _window_of(t, date.fromisoformat(r["day"]))
            if idx >= 0:
                per[idx][0] += 1
                per[idx][1] += int(r["views"])
    return [
        Variant(
            index=i,
            title=v["title"],
            thumbnail=v["thumbnail"],
            days_counted=per[i][0],
            views=per[i][1],
            views_per_day=round(per[i][1] / per[i][0], 1) if per[i][0] else 0.0,
        )
        for i, v in enumerate(t["variants"])
    ]


def _best(scores: list[Variant]) -> int:
    counted = [s for s in scores if s.days_counted]
    return max(counted, key=lambda s: s.views_per_day).index if counted else 0


async def _view(t: dict, note: str = "") -> AbTest:
    scores = await _scores(t)
    showing = t["windows"][-1]["variant"]
    nxt = ""
    if t["status"] == "running":
        nxt = (datetime.fromisoformat(t["windows"][-1]["start"]) + timedelta(days=t["days_each"])).isoformat()
    return AbTest(
        test_id=t["id"],
        channel=t["channel"],
        video_id=t["video_id"],
        status=t["status"],
        days_each=t["days_each"],
        showing=showing,
        next_switch=nxt,
        variants=scores,
        winner=t["winner"],
        note=note or t["result"],
    )


async def _finish(t: dict, winner: int, status: str) -> None:
    await _show(t, winner)
    t["windows"].append({"variant": winner, "start": _now().isoformat()})
    t.update(status=status, winner=winner, ended_at=t["ended_at"] or _now().isoformat())
    v = t["variants"][winner]
    t["result"] = f"Kept variant {winner}: {v['title'] or v['thumbnail']}"
    _save(t)
    await notify.send(
        "ab.finished",
        t["channel"],
        f"A/B test {t['id']} on {t['video_id']}: {t['result']}",
        {"test_id": t["id"], "video_id": t["video_id"], "winner": winner},
    )


async def tick() -> list[str]:
    """Advance every running test whose window is over; score tests whose Analytics data has arrived."""
    done = []
    for t in _load(status=("running", "scoring")):
        try:
            if t["status"] == "running":
                last = t["windows"][-1]
                if _now() < datetime.fromisoformat(last["start"]) + timedelta(days=t["days_each"]):
                    continue
                nxt = last["variant"] + 1
                if nxt < len(t["variants"]):
                    await _show(t, nxt)
                    t["windows"].append({"variant": nxt, "start": _now().isoformat()})
                    done.append(f"{t['id']}: now showing variant {nxt}")
                else:
                    t.update(status="scoring", ended_at=_now().isoformat())
                    done.append(f"{t['id']}: all variants shown; waiting {ANALYTICS_LAG_DAYS} days for Analytics")
                _save(t)
            elif (_now() - datetime.fromisoformat(t["ended_at"])).days >= ANALYTICS_LAG_DAYS:
                await _finish(t, _best(await _scores(t)), "done")
                done.append(f"{t['id']}: finished, {t['result']}")
        except YtError as e:
            done.append(f"{t['id']}: {e}")
    return done


@tool(title="A/B test titles and thumbnails", toolset="core", write=True, idempotent=False)
async def yt_ab_test(
    action: Annotated[
        Literal["start", "status", "stop", "tick"],
        Field(
            description=(
                "start: begin a test on video_id; status: one test (test_id) or all; stop: end now and keep `keep` "
                "(or the best so far); tick: rotate any test whose window is over (cron does this hourly)."
            )
        ),
    ],
    channel: Annotated[str, Field(description="start: alias or channel id.")] = "",
    video_id: Annotated[str, Field(description="start: the video to test.")] = "",
    titles: Annotated[
        list[str],
        Field(
            max_length=4,
            description="start: 2-4 titles; variant 0 goes live now. Empty = keep the title and test thumbnails only.",
        ),
    ] = [],  # noqa: B006
    thumbnails: Annotated[
        list[str],
        Field(max_length=4, description="start: 2-4 image paths, same order as titles. Empty = test titles only."),
    ] = [],  # noqa: B006
    days_each: Annotated[int, Field(ge=2, le=14, description="start: days each variant stays live.")] = 3,
    test_id: Annotated[str, Field(description="status / stop: the test id.")] = "",
    keep: Annotated[int, Field(ge=-1, le=3, description="stop: variant to keep; -1 = the best so far.")] = -1,
) -> AbTests:
    """Test 2-4 titles and/or thumbnails on one video. Each variant is live for days_each days in turn; views per
    day from YouTube Analytics decide the winner, which is then kept and announced. Variants run one after
    another, so trends (a video getting older, a holiday) affect the result: prefer videos past their first
    week. Each switch costs about 51 quota units for a title, 50 for a thumbnail."""
    if action == "tick":
        return AbTests(tests=[], note="; ".join(await tick()) or "Nothing to do.")
    if action == "status":
        return AbTests(tests=[await _view(t) for t in _load(test_id)])
    if action == "stop":
        t = _load(test_id)[0] if test_id else None
        if not t:
            raise YtError("stop needs test_id.")
        if t["status"] in ("done", "stopped"):
            raise YtError(f"Test {test_id} already {t['status']}.")
        if keep >= len(t["variants"]):
            raise YtError(f"keep must be below {len(t['variants'])}.")
        await _finish(t, keep if keep >= 0 else _best(await _scores(t)), "stopped")
        return AbTests(tests=[await _view(t)])
    n = max(len(titles), len(thumbnails))
    if not video_id or n < 2 or (titles and thumbnails and len(titles) != len(thumbnails)):
        raise YtError("start needs video_id and 2-4 titles and/or thumbnails (same count when both are given).")
    if any(len(x) > 100 for x in titles):
        raise YtError("Titles are limited to 100 characters.")
    acc = resolve(channel)
    if any(t["video_id"] == video_id for t in _load(status=("running", "scoring"))):
        raise YtError(f"{video_id} already has a test running.")
    for p in thumbnails:
        safe_path(p, IMAGE_EXT, "Thumbnail")  # fail now, not days later at the switch
    variants = [
        {"title": titles[i] if titles else "", "thumbnail": thumbnails[i] if thumbnails else ""} for i in range(n)
    ]
    t = {
        "id": secrets.token_hex(4),
        "channel": acc.alias,
        "video_id": video_id,
        "variants": variants,
        "days_each": days_each,
        "windows": [{"variant": 0, "start": _now().isoformat()}],
        "ended_at": "",
        "status": "running",
        "winner": -1,
        "result": "",
    }
    await _show(t, 0)
    db().execute(
        "INSERT INTO ab_tests(id, channel, video_id, variants, days_each, windows, status) VALUES(?,?,?,?,?,?,?)",
        (t["id"], acc.alias, video_id, json.dumps(variants), days_each, json.dumps(t["windows"]), "running"),
    )
    return AbTests(tests=[await _view(t, f"Started. Runs about {n * days_each + ANALYTICS_LAG_DAYS} days in all.")])
