"""WebSub (PubSubHubbub) push alerts: YouTube's hub calls us when a channel publishes a video, instead of polling.

Used by the HTTP server when MCYT_PUBLIC_URL is set (the address the internet can reach, e.g. a tunnel). The hub
signs each push with a secret we choose per process (HMAC-SHA1); unsigned or wrongly signed pushes are dropped.
New public videos become a `video.published` notice (Telegram / webhook: the cross-posting hook).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta

from ..auth.store import load_accounts
from ..safety.state import db

HUB = "https://pubsubhubbub.appspot.com/subscribe"
LEASE_S = 10 * 24 * 3600  # the hub's maximum; we renew every 4 days
MAX_BODY = 1024 * 1024
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
SECRET = secrets.token_hex(16)  # new per process; renewing re-registers it with the hub


def topic(channel_id: str) -> str:
    return f"https://www.youtube.com/xml/feeds/videos.xml?channel_id={channel_id}"


def _ours() -> dict[str, str]:
    """channel id -> alias for every signed-in channel."""
    return {a.channel_id: a.alias for a in load_accounts().values()}


def subscribe_all(callback: str, mode: str = "subscribe") -> dict[str, str]:
    out = {}
    for cid, alias in _ours().items():
        form = urllib.parse.urlencode(
            {
                "hub.callback": callback,
                "hub.topic": topic(cid),
                "hub.mode": mode,
                "hub.verify": "async",
                "hub.secret": SECRET,
                "hub.lease_seconds": LEASE_S,
            }
        ).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(HUB, data=form), timeout=15) as r:
                out[alias] = f"accepted ({r.status})"
        except Exception as e:  # noqa: BLE001
            out[alias] = f"error: {e}"
    return out


def verify_get(params: dict[str, str]) -> str | None:
    """The hub's subscription check: echo the challenge only for our own channels' feeds."""
    t = params.get("hub.topic", "")
    if params.get("hub.mode") in ("subscribe", "unsubscribe") and any(t == topic(c) for c in _ours()):
        return params.get("hub.challenge", "")
    return None


def signed(body: bytes, header: str) -> bool:
    algo, _, sig = header.partition("=")
    if algo != "sha1" or not sig:
        return False
    return hmac.compare_digest(hmac.new(SECRET.encode(), body, hashlib.sha1).hexdigest(), sig)


def new_videos(body: bytes, now: datetime | None = None) -> list[dict]:
    """Entries for our channels that were published in the last 2 days and not seen before (edits re-send old
    videos, so those are skipped)."""
    now = now or datetime.now(UTC)
    ours = _ours()
    out = []
    for e in ET.fromstring(body).findall("a:entry", NS):  # noqa: S314 - body is HMAC-verified and size-capped
        vid, cid = e.findtext("yt:videoId", "", NS), e.findtext("yt:channelId", "", NS)
        published = e.findtext("a:published", "", NS)
        if not vid or cid not in ours or not published:
            continue
        if now - datetime.fromisoformat(published.replace("Z", "+00:00")) > timedelta(days=2):
            continue
        if db().execute("INSERT OR IGNORE INTO websub_seen(video_id, channel) VALUES(?,?)", (vid, ours[cid])).rowcount:
            out.append(
                {
                    "channel": ours[cid],
                    "video_id": vid,
                    "title": e.findtext("a:title", "", NS),
                    "published": published,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
            )
    return out
