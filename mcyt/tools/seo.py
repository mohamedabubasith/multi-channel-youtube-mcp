"""Metadata quality: an SEO score with exact fixes, and bulk metadata edits previewed as diffs."""

from __future__ import annotations

import json
import re
from typing import Annotated, Literal

from pydantic import Field

from ..auth.clients import call
from ..auth.store import resolve
from ..errors import YtError
from ..models.seo import BulkPlan, Check, SeoScore
from ..safety import changes as ch
from ._registry import Channel, Runtime, tool
from ._util import iso_seconds, writable
from .changes import view

HASHTAG = re.compile(r"(?<!\w)#[\w஀-௿]+")
CHAPTER = re.compile(r"^\s*\(?0?0:00\)?\s", re.M)


def score_metadata(
    title: str,
    description: str,
    tags: list[str],
    *,
    duration_s: int = 0,
    category_id: str = "",
    default_language: str = "",
    audio_language: str = "",
    localizations: int = 0,
) -> SeoScore:
    """Pure scoring (no API): 100 points over checks that matter for search and suggested videos."""
    short = 0 < duration_s <= 180
    words = [w for w in re.findall(r"\w+", title.lower()) if len(w) > 3]
    tag_text = " ".join(tags).lower()
    hashtags = HASHTAG.findall(title + " " + description)
    tag_chars = sum(len(t) for t in tags) + max(len(tags) - 1, 0)
    rules: list[tuple[str, bool, int, str]] = [
        (
            "title length 20-70 characters",
            20 <= len(title) <= 70,
            15,
            f"Title is {len(title)} characters; aim for 20-70 so it is not cut off in search.",
        ),
        (
            "title not shouting",
            not (title.isupper() and len(title) > 10) and title.count("!") <= 1,
            5,
            "Avoid ALL CAPS and repeated '!' - they read as clickbait.",
        ),
        (
            "description has substance",
            len(description) >= (100 if short else 250),
            15,
            "Write at least 100 characters (Shorts) or 250 (long videos) describing what the viewer gets.",
        ),
        (
            "description opens with the topic",
            bool(words) and any(w in description[:160].lower() for w in words),
            10,
            "Repeat the main words of the title in the first 160 characters of the description (shown in search).",
        ),
        (
            "1-5 hashtags",
            1 <= len(hashtags) <= 5,
            10,
            f"Found {len(hashtags)} hashtags; use 1-5 (over 15 and YouTube ignores them all).",
        ),
        (
            "tags present",
            3 <= len(tags) and tag_chars <= 500,
            10,
            f"{len(tags)} tags / {tag_chars} characters: add 3-15 specific tags, under 500 characters in total.",
        ),
        (
            "tags match the title",
            bool(words) and any(w in tag_text for w in words),
            5,
            "Include the title's main keyword as a tag.",
        ),
        (
            "category chosen",
            bool(category_id) and category_id != "22",
            5,
            "Pick the category that fits (22 'People & Blogs' is the default most videos never change).",
        ),
        (
            "languages set",
            bool(default_language) and bool(audio_language),
            10,
            "Set both the metadata language and the spoken (audio) language so YouTube shows it to the right viewers.",
        ),
        (
            "chapters on long videos",
            short or duration_s < 600 or bool(CHAPTER.search(description)),
            10,
            "Add chapters: timestamps in the description starting with 0:00 (videos over 10 minutes).",
        ),
        (
            "translated titles",
            localizations > 0,
            5,
            "Add a translated title/description for a second audience (yt_bulk_metadata_plan can help).",
        ),
    ]
    checks = [Check(check=n, passed=ok, points=p if ok else 0, fix="" if ok else fix) for n, ok, p, fix in rules]
    score = sum(c.points for c in checks)
    grade = "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 50 else "D"
    return SeoScore(score=score, grade=grade, checks=checks, target="")


@tool(title="SEO score for a video or draft")
async def yt_seo_score(
    channel: Channel,
    video_id: Annotated[
        str, Field(description="Score this existing video (1 quota unit). Empty = score the draft fields below.")
    ] = "",
    title: Annotated[str, Field(description="Draft title (when no video_id).")] = "",
    description: Annotated[str, Field(description="Draft description.")] = "",
    tags: Annotated[list[str], Field(description="Draft tags.")] = [],  # noqa: B006
    duration_s: Annotated[int, Field(ge=0, description="Draft length in seconds (0 = unknown).")] = 0,
) -> SeoScore:
    """Score a video's (or a draft's) title, description, hashtags, tags, category, languages, chapters and
    translations from 0 to 100, with the exact fix for every failed check. Use before upload or to fix old videos."""
    resolve(channel)
    if video_id:
        res = await call(
            channel,
            "videos.list",
            lambda s: s.videos().list(part="snippet,contentDetails,localizations", id=video_id),
            Runtime.settings.limits,
        )
        if not res.get("items"):
            raise YtError(f"Video {video_id} not found.")
        v = res["items"][0]
        sn = v["snippet"]
        out = score_metadata(
            sn.get("title", ""),
            sn.get("description", ""),
            sn.get("tags", []),
            duration_s=iso_seconds(v.get("contentDetails", {}).get("duration", "")),
            category_id=sn.get("categoryId", ""),
            default_language=sn.get("defaultLanguage", ""),
            audio_language=sn.get("defaultAudioLanguage", ""),
            localizations=len(v.get("localizations", {})),
        )
        out.target = video_id
        return out
    if not title:
        raise YtError("Give a video_id or at least a draft title.")
    out = score_metadata(title, description, tags, duration_s=duration_s)
    out.target = "draft"
    return out


Operation = Literal[
    "append_description",
    "prepend_description",
    "replace_text",
    "add_tags",
    "remove_tags",
    "set_category",
    "set_languages",
    "set_synthetic_media",
    "set_made_for_kids",
]


@tool(title="Bulk edit videos (preview)", write=True)
async def yt_bulk_metadata_plan(
    channel: Channel,
    video_ids: Annotated[
        list[str], Field(min_length=1, max_length=50, description="Videos to edit, 1-50 (get ids from yt_videos_list).")
    ],
    operation: Annotated[
        Operation,
        Field(
            description=(
                "append_description / prepend_description: add `text`; replace_text: replace `find` with `text` in titles "
                "and descriptions; add_tags / remove_tags: `values`; set_category: `text` = category id; set_languages: "
                "`text` = metadata language, `values[0]` = audio language; set_synthetic_media / set_made_for_kids: "
                "`text` = 'yes' or 'no'."
            )
        ),
    ],
    text: Annotated[str, Field(description="Text or value for the operation.")] = "",
    find: Annotated[str, Field(description="For replace_text: the exact text to find.")] = "",
    values: Annotated[list[str], Field(description="For add_tags / remove_tags / set_languages.")] = [],  # noqa: B006
) -> BulkPlan:
    """Plan the same metadata edit on up to 50 videos at once (add a footer link, fix a typo everywhere, add tags,
    set languages or disclosures). Returns a preview diff per video and change ids; nothing changes on YouTube
    until you pass the ids to yt_changes_apply. Each applied change can be undone. 1 quota unit to plan."""
    acc = resolve(channel)
    parts = ["snippet", "status"]
    res = await call(
        channel,
        "videos.list",
        lambda s: s.videos().list(part=",".join(parts), id=",".join(video_ids)),
        Runtime.settings.limits,
    )
    planned, unchanged = [], []
    for item in res.get("items", []):
        before = writable("videos", item, parts)
        after = json.loads(json.dumps(before))
        sn, st = after["snippet"], after["status"]
        if operation in ("append_description", "prepend_description") and text in sn.get("description", ""):
            pass  # already there: re-running the same plan must not add it twice
        elif operation == "append_description":
            sn["description"] = (sn.get("description", "").rstrip() + "\n\n" + text).strip()
        elif operation == "prepend_description":
            sn["description"] = (text + "\n\n" + sn.get("description", "")).strip()
        elif operation == "replace_text":
            if not find:
                raise YtError("replace_text needs `find`.")
            sn["title"] = sn.get("title", "").replace(find, text)
            sn["description"] = sn.get("description", "").replace(find, text)
        elif operation == "add_tags":
            sn["tags"] = list(dict.fromkeys([*sn.get("tags", []), *values]))
        elif operation == "remove_tags":
            drop = {v.lower() for v in values}
            sn["tags"] = [t for t in sn.get("tags", []) if t.lower() not in drop]
        elif operation == "set_category":
            sn["categoryId"] = text
        elif operation == "set_languages":
            if text:
                sn["defaultLanguage"] = text
            if values:
                sn["defaultAudioLanguage"] = values[0]
        elif operation in ("set_synthetic_media", "set_made_for_kids"):
            if text not in ("yes", "no"):
                raise YtError(f"{operation} needs text 'yes' or 'no'.")
            key = "containsSyntheticMedia" if operation == "set_synthetic_media" else "selfDeclaredMadeForKids"
            st[key] = text == "yes"
        if len(sn.get("title", "")) > 100:
            raise YtError(f"{item['id']}: the new title would exceed 100 characters.")
        if after == before:
            unchanged.append(item["id"])
            continue
        c = ch.plan(acc.alias, "videos", item["id"], ",".join(parts), before, after)
        planned.append(view(c, ""))
    missing = sorted(set(video_ids) - {i["id"] for i in res.get("items", [])})
    unchanged += [f"{m} (not found)" for m in missing]
    ids = [p.change_id for p in planned]
    return BulkPlan(
        channel=acc.alias,
        operation=operation,
        planned=planned,
        unchanged=unchanged,
        next_step=(
            f"Review the diffs, then yt_changes_apply change_ids={ids} ({50 * len(ids)} units)."
            if ids
            else "Nothing to change."
        ),
    )
