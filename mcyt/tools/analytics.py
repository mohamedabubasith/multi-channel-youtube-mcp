"""YouTube Analytics: ready-made reports, raw queries, Partner Program progress, channel comparison, best weekdays.

The Analytics API has its own quota (separate from the 10,000 Data API units), so these reports do not use the
daily Data API budget, except where noted (titles for top videos, subscriber counts: 1 unit each).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field

from ..auth.clients import call
from ..auth.store import load_accounts, resolve
from ..errors import YtError
from ..models.analytics import (
    ChannelStats,
    Comparison,
    Report,
    ReportData,
    ReportingItem,
    ReportingList,
    ScheduleAdvice,
    Threshold,
    Weekday,
    YppProgress,
)
from ._registry import Channel, Runtime, tool
from ._util import as_int
from .videos import yt_videos_list

Days = Annotated[
    int,
    Field(
        ge=1,
        le=3650,
        description="How many days back from yesterday (Analytics data is processed with a 48-72 hour delay; the API truncates the end date to the last fully processed day).",
    ),
]

PRESETS: dict[str, dict[str, Any]] = {
    "overview": {
        "metrics": "views,engagedViews,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
        "subscribersGained,subscribersLost,likes,comments,shares"
    },
    "daily": {
        "metrics": "views,estimatedMinutesWatched,subscribersGained,subscribersLost",
        "dimensions": "day",
        "sort": "day",
    },
    "top_videos": {
        "metrics": "views,estimatedMinutesWatched,averageViewPercentage,likes,subscribersGained",
        "dimensions": "video",
        "sort": "-views",
        "max": 25,
    },
    "shorts_vs_long": {
        "metrics": "views,engagedViews,estimatedMinutesWatched,averageViewDuration,likes," "subscribersGained",
        "dimensions": "creatorContentType",
    },
    "traffic_sources": {
        "metrics": "views,estimatedMinutesWatched",
        "dimensions": "insightTrafficSourceType",
        "sort": "-views",
    },
    "search_terms": {
        "metrics": "views",
        "dimensions": "insightTrafficSourceDetail",
        "filters": "insightTrafficSourceType==YT_SEARCH",
        "sort": "-views",
        "max": 25,
    },
    "geography": {"metrics": "views,estimatedMinutesWatched", "dimensions": "country", "sort": "-views", "max": 25},
    "devices": {"metrics": "views,estimatedMinutesWatched", "dimensions": "deviceType", "sort": "-views"},
    "demographics": {"metrics": "viewerPercentage", "dimensions": "ageGroup,gender", "sort": "ageGroup"},
    "retention": {
        "metrics": "audienceWatchRatio,relativeRetentionPerformance",
        "dimensions": "elapsedVideoTimeRatio",
        "needs_video": True,
    },
    "revenue": {
        "metrics": "estimatedRevenue,estimatedAdRevenue,grossRevenue,cpm,playbackBasedCpm,monetizedPlaybacks",
        "dimensions": "day",
        "sort": "day",
        "monetary": True,
    },
}
Preset = Literal[
    "overview",
    "daily",
    "top_videos",
    "shorts_vs_long",
    "traffic_sources",
    "search_terms",
    "geography",
    "devices",
    "demographics",
    "retention",
    "revenue",
]


def _range(days: int) -> tuple[str, str]:
    end = date.today() - timedelta(days=1)
    return (end - timedelta(days=days - 1)).isoformat(), end.isoformat()


async def _query(
    channel: str,
    start: str,
    end: str,
    metrics: str,
    dimensions: str = "",
    filters: str = "",
    sort: str = "",
    max_results: int = 0,
) -> tuple[list[str], list[dict]]:
    kw: dict[str, Any] = {"ids": "channel==MINE", "startDate": start, "endDate": end, "metrics": metrics}
    if dimensions:
        kw["dimensions"] = dimensions
    if filters:
        kw["filters"] = filters
    if sort:
        kw["sort"] = sort
    if max_results:
        kw["maxResults"] = max_results
    res = await call(
        channel, "reports.query", lambda s: s.reports().query(**kw), Runtime.settings.limits, api="youtubeAnalytics"
    )
    cols = [h["name"] for h in res.get("columnHeaders", [])]
    return cols, [dict(zip(cols, r, strict=False)) for r in res.get("rows", []) or []]


@tool(title="Analytics report", toolset="analytics")
async def yt_analytics_report(
    channel: Channel,
    report: Annotated[
        Preset,
        Field(
            description=(
                "overview = totals; daily = per day; top_videos; shorts_vs_long (by content type); traffic_sources; "
                "search_terms (YouTube search queries); geography; devices; demographics (age/gender %); "
                "retention (needs video_id: audience kept along the video); revenue (needs `mcyt auth add <alias> --revenue`)."
            )
        ),
    ],
    days: Days = 28,
    video_id: Annotated[str, Field(description="Limit to one video (required for 'retention').")] = "",
) -> Report:
    """Ready-made YouTube Analytics reports for one channel over the last N days: totals, daily trend, top videos
    (with titles), Shorts vs long-form, traffic sources, search terms, countries, devices, age/gender, audience
    retention for a video, or revenue. Uses the Analytics API quota, not the Data API's 10,000 units."""
    p = PRESETS[report]
    if p.get("needs_video") and not video_id:
        raise YtError("The retention report needs video_id.")
    acc = resolve(channel)
    if p.get("monetary") and not any(s.endswith("yt-analytics-monetary.readonly") for s in acc.scopes):
        raise YtError(
            f"Revenue needs extra access: run `mcyt auth add {acc.alias} --revenue` (channel must be monetised)."
        )
    start, end = _range(days)
    filters = p.get("filters", "")
    if video_id:
        filters = ";".join(f for f in (filters, f"video=={video_id}") if f)
    cols, rows = await _query(
        channel, start, end, p["metrics"], p.get("dimensions", ""), filters, p.get("sort", ""), p.get("max", 0)
    )
    note = ""
    if report == "top_videos" and rows:
        ids = [r["video"] for r in rows]
        res = await call(
            channel, "videos.list", lambda s: s.videos().list(part="snippet", id=",".join(ids)), Runtime.settings.limits
        )
        titles = {v["id"]: v["snippet"]["title"] for v in res.get("items", [])}
        for r in rows:
            r["title"] = titles.get(r["video"], "")
        cols.append("title")
        note = "Titles cost 1 Data API unit."
    if report == "shorts_vs_long":
        note = "creatorContentType: shorts, videoOnDemand (long-form), liveStream, story. engagedViews excludes very short plays."
    if report == "retention":
        note = "audienceWatchRatio = share of viewers still watching at that point (can exceed 1 with rewatches)."
    return Report(channel=acc.alias, report=report, start_date=start, end_date=end, columns=cols, rows=rows, note=note)


@tool(title="Analytics custom query", toolset="analytics")
async def yt_analytics_query(
    channel: Channel,
    metrics: Annotated[str, Field(description="Comma list, e.g. 'views,estimatedMinutesWatched,subscribersGained'.")],
    start_date: Annotated[str, Field(description="YYYY-MM-DD.")],
    end_date: Annotated[str, Field(description="YYYY-MM-DD.")],
    dimensions: Annotated[
        str, Field(description="Comma list, e.g. 'day', 'video', 'country', 'creatorContentType'.")
    ] = "",
    filters: Annotated[str, Field(description="e.g. 'video==abc123;country==IN'.")] = "",
    sort: Annotated[str, Field(description="e.g. '-views'.")] = "",
    max_results: Annotated[int, Field(ge=0, le=200, description="0 = API default.")] = 0,
) -> Report:
    """Run any YouTube Analytics API reports.query for one channel when no preset fits. See Google's 'Channel
    reports' docs for valid metric/dimension combinations; invalid ones return a clear error."""
    acc = resolve(channel)
    cols, rows = await _query(channel, start_date, end_date, metrics, dimensions, filters, sort, max_results)
    return Report(
        channel=acc.alias, report="custom", start_date=start_date, end_date=end_date, columns=cols, rows=rows, note=""
    )


@tool(title="Partner Program progress", toolset="analytics")
async def yt_ypp_progress(channel: Channel) -> YppProgress:
    """How close a channel is to the YouTube Partner Program: subscribers, long-form watch hours in the last 365 days,
    Shorts views in the last 90 days and recent uploads, against both the full and the early (fan funding) tiers.
    Uses Analytics API metrics (engagedViews for Shorts; estimatedMinutesWatched for watch hours) as close estimates;
    public view/watch-time metrics can include co-views while YPP eligibility is based on engaged/qualified metrics,
    so results may overstate progress when co-viewing is significant. ~3 Data API units."""
    acc = resolve(channel)
    ch = await call(
        channel, "channels.list", lambda s: s.channels().list(part="statistics", mine=True), Runtime.settings.limits
    )
    subs = as_int((ch.get("items") or [{}])[0].get("statistics", {}).get("subscriberCount"))
    s365, e = _range(365)
    _, rows = await _query(channel, s365, e, "estimatedMinutesWatched", "creatorContentType")
    hours = sum(r["estimatedMinutesWatched"] for r in rows if str(r.get("creatorContentType")).lower() != "shorts") / 60
    s90, _ = _range(90)
    _, rows90 = await _query(channel, s90, e, "engagedViews", "creatorContentType")
    shorts = int(sum(r["engagedViews"] for r in rows90 if str(r.get("creatorContentType")).lower() == "shorts"))
    page = await yt_videos_list(channel=channel, max_results=50)
    cutoff = (date.today() - timedelta(days=90)).isoformat()
    uploads = sum(1 for v in page.videos if v.published_at[:10] >= cutoff)

    def t(name: str, need: float, have: float, fmt: str = "{:,.0f}") -> Threshold:
        return Threshold(name=name, needed=fmt.format(need), have=fmt.format(have), met=have >= need)

    full = [
        t("subscribers", 1000, subs),
        t("watch hours (365d, estimate)", 4000, hours),
        t("or Shorts engaged views (90d)", 10_000_000, shorts),
    ]
    early = [
        t("subscribers", 500, subs),
        t("public uploads (90d)", 3, uploads),
        t("watch hours (365d, estimate)", 3000, hours),
        t("or Shorts engaged views (90d)", 3_000_000, shorts),
    ]
    return YppProgress(
        channel=acc.alias,
        subscribers=subs,
        public_watch_hours_365d=round(hours, 1),
        shorts_views_90d=shorts,
        uploads_90d=uploads,
        full_ypp=full,
        early_ypp=early,
        note="Estimates only (not an eligibility decision). Full YPP: 1,000 subs AND (4,000 watch hours in 365 days OR "
        "10M engaged Shorts views in 90 days). Early: 500 subs, 3 uploads, AND (3,000 watch hours in 365 days OR 3M "
        "engaged Shorts views in 90 days). Public view/watch-time metrics can include co-views; YPP eligibility is based on "
        "engaged/qualified metrics. Thresholds can differ by country; check YouTube Studio > Earn.",
    )


@tool(title="Compare channels", toolset="analytics")
async def yt_channels_compare(
    channels: Annotated[list[str], Field(description="Aliases to compare; empty = every channel.")] = [],  # noqa: B006
    days: Days = 28,
) -> Comparison:
    """Side-by-side totals for several of your channels over the same period: views, engaged views, watch hours,
    average % viewed, net subscribers, likes, comments and current subscriber count. 1 Data API unit per channel."""
    aliases = [resolve(c).alias for c in channels] if channels else sorted(load_accounts())
    start, end = _range(days)
    out = []
    for a in aliases:
        _, rows = await _query(
            a,
            start,
            end,
            "views,engagedViews,estimatedMinutesWatched,averageViewPercentage,"
            "subscribersGained,subscribersLost,likes,comments",
        )
        r = rows[0] if rows else {}
        ch = await call(
            a, "channels.list", lambda s: s.channels().list(part="statistics", mine=True), Runtime.settings.limits
        )
        st = (ch.get("items") or [{}])[0].get("statistics", {})
        out.append(
            ChannelStats(
                channel=a,
                subscribers=as_int(st.get("subscriberCount")),
                views=int(r.get("views", 0)),
                engaged_views=int(r.get("engagedViews", 0)),
                watch_hours=round(r.get("estimatedMinutesWatched", 0) / 60, 1),
                avg_view_percentage=round(float(r.get("averageViewPercentage", 0)), 1),
                subscribers_net=int(r.get("subscribersGained", 0) - r.get("subscribersLost", 0)),
                likes=int(r.get("likes", 0)),
                comments=int(r.get("comments", 0)),
            )
        )
    out.sort(key=lambda c: -c.views)
    return Comparison(start_date=start, end_date=end, channels=out)


@tool(title="Best weekdays to publish", toolset="analytics")
async def yt_schedule_suggest(channel: Channel, days: Days = 90) -> ScheduleAdvice:
    """Rank weekdays by the channel's average daily views and net subscribers over the last N days, to pick publish
    days. YouTube's API has no hour-of-day data; for hours, check Studio > Analytics > Audience > 'When your viewers
    are on YouTube'."""
    acc = resolve(channel)
    start, end = _range(days)
    _, rows = await _query(channel, start, end, "views,subscribersGained,subscribersLost", "day", sort="day")
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    agg: dict[int, list[tuple[float, float]]] = {}
    for r in rows:
        wd = date.fromisoformat(r["day"]).weekday()
        agg.setdefault(wd, []).append((r["views"], r["subscribersGained"] - r["subscribersLost"]))
    ranked = sorted(
        (
            Weekday(
                weekday=names[wd],
                avg_views=round(sum(v for v, _ in xs) / len(xs), 1),
                avg_subscribers_net=round(sum(s for _, s in xs) / len(xs), 2),
            )
            for wd, xs in agg.items()
        ),
        key=lambda w: -w.avg_views,
    )
    return ScheduleAdvice(
        channel=acc.alias,
        best_weekdays=ranked,
        note="Views by calendar day include older videos; use it as a guide, not a rule.",
    )


# --- Reporting API (bulk daily CSV reports) -------------------------------------------------------------------------


@tool(title="Bulk report jobs", toolset="analytics", write=True)
async def yt_reporting_jobs(
    channel: Channel,
    action: Annotated[
        Literal["types", "list", "create"],
        Field(description="types = report types you can schedule; list = your jobs; create = start a job."),
    ] = "list",
    report_type_id: Annotated[
        str, Field(description="For create: a report type id from action=types, e.g. 'channel_basic_a2'.")
    ] = "",
) -> ReportingList:
    """YouTube Reporting API: schedule daily bulk CSV reports (every video, every day, many dimensions) for a
    channel. Create a job once; Google then produces one report per day, first available after about 24-48 hours.
    Read them with yt_reporting_fetch. No Data API quota."""
    acc = resolve(channel)
    lim = Runtime.settings.limits
    if action == "types":
        res = await call(channel, "reportTypes.list", lambda s: s.reportTypes().list(), lim, api="youtubereporting")
        items = [ReportingItem(id=t["id"], name=t.get("name", ""), detail="") for t in res.get("reportTypes", [])]
        return ReportingList(channel=acc.alias, action=action, items=items, note="")
    if action == "create":
        if not report_type_id:
            raise YtError("action=create needs report_type_id (see action=types).")
        r = await call(
            channel,
            "jobs.create",
            lambda s: s.jobs().create(body={"reportTypeId": report_type_id, "name": f"mcyt {report_type_id}"}),
            lim,
            api="youtubereporting",
            write=True,
            target=report_type_id,
        )
        return ReportingList(
            channel=acc.alias,
            action=action,
            note="First report in about 24-48 hours.",
            items=[ReportingItem(id=r["id"], name=r.get("name", ""), detail=report_type_id)],
        )
    res = await call(channel, "jobs.list", lambda s: s.jobs().list(), lim, api="youtubereporting")
    items = [
        ReportingItem(id=j["id"], name=j.get("name", ""), detail=j.get("reportTypeId", "")) for j in res.get("jobs", [])
    ]
    return ReportingList(channel=acc.alias, action=action, items=items, note="")


@tool(title="Read a bulk report", toolset="analytics")
async def yt_reporting_fetch(
    channel: Channel,
    job_id: Annotated[str, Field(description="Job id from yt_reporting_jobs.")],
    max_rows: Annotated[int, Field(ge=1, le=1000, description="Rows to return.")] = 100,
) -> ReportData:
    """Download the newest report produced by a Reporting API job and return its columns and first rows."""
    import csv
    import io

    acc = resolve(channel)
    lim = Runtime.settings.limits
    res = await call(
        channel, "jobs.reports.list", lambda s: s.jobs().reports().list(jobId=job_id), lim, api="youtubereporting"
    )
    reports = sorted(res.get("reports", []), key=lambda r: r.get("startTime", ""), reverse=True)
    if not reports:
        raise YtError("No report yet for this job. Google makes the first one about 24-48 hours after the job starts.")
    newest = reports[0]

    def make(s):
        req = s.media().download_media(resourceName=" ")
        req.uri = newest["downloadUrl"]
        return req

    raw = await call(channel, "media.download", make, lim, api="youtubereporting")
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    table = list(csv.reader(io.StringIO(text)))
    cols, body = (table[0], table[1:]) if table else ([], [])
    return ReportData(
        channel=acc.alias,
        job_id=job_id,
        report_date=newest.get("startTime", "")[:10],
        columns=cols,
        rows=body[:max_rows],
        total_rows=len(body),
        note=f"{len(reports)} reports available.",
    )
