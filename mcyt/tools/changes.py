"""Apply, undo and list previewed changes (made by tools such as yt_video_update and yt_playlist_save)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, Field

from ..auth.clients import call
from ..errors import YtError
from ..safety import changes as ch
from ._registry import Runtime, tool
from ._util import writable

ChangeId = Annotated[str, Field(description="The change_id returned by the preview.")]


class FieldDiff(BaseModel):
    field: str
    before: Any
    after: Any


class ChangeView(BaseModel):
    change_id: str
    channel: str
    resource: str
    target: str
    status: str
    diff: list[FieldDiff]
    next_step: str


def view(c: ch.Change, next_step: str) -> ChangeView:
    return ChangeView(change_id=c.id, channel=c.channel, resource=c.resource, target=c.target, status=c.status,
                      diff=[FieldDiff(**d) for d in ch.diff(c.before, c.after)], next_step=next_step)


async def _live(c: ch.Change) -> dict:
    parts = c.part.split(",")
    res = await call(c.channel, f"{c.resource}.list",
                     lambda s: getattr(s, c.resource)().list(part=c.part, id=c.target), Runtime.settings.limits)
    items = res.get("items", [])
    if not items:
        raise YtError(f"{c.resource[:-1].capitalize()} {c.target} no longer exists.")
    return writable(c.resource, items[0], parts)


async def _send(c: ch.Change, body: dict) -> None:
    await call(c.channel, f"{c.resource}.update",
               lambda s: getattr(s, c.resource)().update(part=c.part, body={"id": c.target, **body}),
               Runtime.settings.limits, write=True, target=c.target)


async def apply_change(c: ch.Change) -> ChangeView:
    if c.status != "planned":
        raise YtError(f"Change {c.id} is already {c.status}.")
    live = await _live(c)
    if live != c.before:
        ch.mark(c.id, "failed")
        raise YtError(f"{c.target} was changed on YouTube after this preview. Make a new preview so nothing is overwritten.")
    await _send(c, c.after)
    ch.mark(c.id, "applied")
    return view(ch.get(c.id), f"Applied. Undo with yt_changes_undo change_id={c.id}.")


class ApplyResult(BaseModel):
    applied: list[ChangeView]
    failed: dict[str, str]
    units_used: int


@tool(title="Apply previewed changes", write=True, idempotent=False)
async def yt_changes_apply(
    change_ids: Annotated[list[str], Field(min_length=1, max_length=50, description="change_id values from previews (yt_video_update, yt_bulk_metadata_plan...), 1-50.")],
) -> ApplyResult:
    """Apply one or more changes previewed earlier. Each is checked first: a video or playlist edited on YouTube
    since its preview is skipped, so nothing is overwritten. One failure does not stop the others. 51 quota units
    per change."""
    applied, failed = [], {}
    for cid in dict.fromkeys(i.strip() for i in change_ids):
        try:
            applied.append(await apply_change(ch.get(cid)))
        except YtError as e:
            failed[cid] = str(e)
    return ApplyResult(applied=applied, failed=failed, units_used=51 * len(applied))


@tool(title="Undo an applied change", write=True, idempotent=False)
async def yt_changes_undo(change_id: ChangeId) -> ChangeView:
    """Put back the values a change replaced (title, description, tags, privacy, schedule, flags...). Refuses if the
    item was edited again since, so newer work is not lost. 50 quota units plus 1 to re-check."""
    c = ch.get(change_id)
    if c.status != "applied":
        raise YtError(f"Only applied changes can be undone; {c.id} is {c.status}.")
    live = await _live(c)
    if live != c.after:
        raise YtError(f"{c.target} was edited again after this change; undo would overwrite that. Edit it directly instead.")
    await _send(c, c.before)
    ch.mark(c.id, "undone")
    return view(ch.get(c.id), "Undone: the earlier values are back.")


class ChangeList(BaseModel):
    changes: list[ChangeView]


@tool(title="List recent changes", open_world=False)
async def yt_changes_list(
    channel: Annotated[str, Field(description="Alias to filter by; empty for all channels.")] = "",
    limit: Annotated[int, Field(ge=1, le=100, description="How many, newest first.")] = 20,
) -> ChangeList:
    """List previewed, applied, undone and failed changes with their diffs, newest first. No quota."""
    return ChangeList(changes=[view(c, "") for c in ch.recent(channel.strip().lower(), limit)])
