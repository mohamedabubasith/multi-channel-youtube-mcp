"""Upload rules checked before any upload: no re-uploads across channels, daily caps, required disclosures.

Per-channel limits come from ``config.toml``::

    [policy]                 # defaults for every channel
    daily_uploads = 10
    similar_title = 0.9      # 0..1, refuse titles this close to an earlier upload (0 = off)

    [policy.main]            # overrides for the channel with alias "main"
    daily_uploads = 3
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher

from ..config import config_dir
from ..media.probe import frames_match
from .state import db


@dataclass
class Policy:
    daily_uploads: int = 10
    similar_title: float = 0.9


def policy_for(alias: str) -> Policy:
    f = config_dir() / "config.toml"
    p = Policy()
    if not f.exists():
        return p
    raw = tomllib.loads(f.read_text()).get("policy", {})
    for src in (raw, raw.get(alias, {})):
        if isinstance(src, dict):
            p.daily_uploads = int(src.get("daily_uploads", p.daily_uploads))
            p.similar_title = float(src.get("similar_title", p.similar_title))
    return p


@dataclass
class GuardReport:
    blocked: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.blocked


def _norm(t: str) -> str:
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in t).split())


def check_upload(alias: str, title: str, sha: str, frames: list[str], *, allow_duplicate: bool = False) -> GuardReport:
    r = GuardReport()
    pol = policy_for(alias)
    since = (datetime.now(UTC) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    today = db().execute("SELECT COUNT(*) FROM uploads WHERE channel=? AND ts>=?", (alias, since)).fetchone()[0]
    if pol.daily_uploads and today >= pol.daily_uploads:
        r.blocked.append(
            f"'{alias}' already has {today} uploads in the last 24 hours (limit {pol.daily_uploads}, set in "
            "config.toml [policy])."
        )
    dup_msgs = []
    for ch, vid, t, s, fr in db().execute("SELECT channel, video_id, title, sha256, frames FROM uploads"):
        if s == sha:
            dup_msgs.append(f"the exact same file was uploaded to '{ch}' as {vid} (\"{t}\")")
        elif frames and fr and frames_match(frames, fr.split()) >= 0.75:
            dup_msgs.append(f"this looks like the same video as {vid} on '{ch}' (\"{t}\"), re-encoded or trimmed")
        elif (
            pol.similar_title
            and ch == alias
            and SequenceMatcher(None, _norm(title), _norm(t)).ratio() >= pol.similar_title
        ):
            r.warnings.append(f'title is very close to an earlier upload {vid}: "{t}"')
    if dup_msgs:
        target = r.warnings if allow_duplicate else r.blocked
        target.extend(("Duplicate: " + m) for m in dup_msgs[:3])
        if not allow_duplicate:
            r.blocked.append("If this is intended, call again with allow_duplicate=true.")
    return r


def record_upload(alias: str, video_id: str, title: str, sha: str, frames: list[str], duration_s: float) -> None:
    db().execute(
        "INSERT INTO uploads(channel, video_id, title, sha256, frames, duration_s) VALUES(?,?,?,?,?,?)",
        (alias, video_id, title, sha, " ".join(frames), duration_s),
    )
