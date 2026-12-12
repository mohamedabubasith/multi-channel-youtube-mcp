"""Small helpers shared by tool modules."""

from __future__ import annotations

import re

_DUR = re.compile(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


def iso_seconds(duration: str) -> int:
    """'PT1M5S' -> 65. Returns 0 for empty or live ('P0D')."""
    m = _DUR.fullmatch(duration or "")
    if not m:
        return 0
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def uploads_playlist(channel_id: str) -> str:
    """Every channel's uploads playlist id is its channel id with 'UC' replaced by 'UU'."""
    return "UU" + channel_id[2:]


def as_int(v: object) -> int:
    try:
        return int(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


# Fields YouTube lets us write, per resource and part. An update replaces the whole part, so every writable field of
# that part is always sent. Omitting a field can reset it or leave YouTube's current default in effect, so callers
# must send an explicit value for fields with policy meaning (e.g. paidProductPlacementDetails.hasPaidProductPlacement).
WRITABLE = {
    "videos": {
        "snippet": ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage"),
        "status": (
            "privacyStatus",
            "publishAt",
            "selfDeclaredMadeForKids",
            "containsSyntheticMedia",
            "embeddable",
            "license",
            "publicStatsViewable",
        ),
        "paidProductPlacementDetails": ("hasPaidProductPlacement",),
    },
    "playlists": {
        "snippet": ("title", "description", "defaultLanguage"),
        "status": ("privacyStatus",),
    },
    # channels.update replaces the whole part, so the banner (image) is sent back unchanged with the settings
    "channels": {"brandingSettings": ("channel", "image")},
}


def writable(resource: str, item: dict, parts: list[str]) -> dict:
    """The writable subset of a resource as returned by list(), for the given parts."""
    out: dict = {}
    for part in parts:
        src = item.get(part, {})
        if resource == "videos" and part == "status" and "selfDeclaredMadeForKids" not in src and "madeForKids" in src:
            src = {**src, "selfDeclaredMadeForKids": src["madeForKids"]}
        keep = {k: src[k] for k in WRITABLE[resource][part] if k in src}
        if part == "status" and keep.get("privacyStatus") != "private":
            keep.pop("publishAt", None)  # YouTube only accepts publishAt on private videos
        out[part] = keep
    return out
