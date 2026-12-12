"""Optional notices after events (upload done, reply sent, video published, A/B winner): a Telegram message and/or
a JSON POST to your own webhook (for example an n8n flow that cross-posts a new Short to Instagram).

Off unless configured, and configured only through environment variables, so no secret lands in a config file:
  MCYT_TELEGRAM_BOT_TOKEN              bot token from @BotFather
  MCYT_TELEGRAM_CHAT_ID                default chat
  MCYT_TELEGRAM_CHAT_ID_<ALIAS>        per-channel chat (alias upper-cased, '-' as '_')
  MCYT_WEBHOOK_URL                     receives {"event", "channel", "text", "data"} as JSON
  MCYT_WEBHOOK_SECRET                  optional: adds X-Mcyt-Signature: sha256=<HMAC of the body>
A failing notice never fails the YouTube action; it is logged instead.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import urllib.request

import anyio

log = logging.getLogger(__name__)
EVENTS = ("video.uploaded", "video.published", "comment.replied", "ab.finished", "test")


def _chat(channel: str) -> str:
    key = "MCYT_TELEGRAM_CHAT_ID_" + channel.upper().replace("-", "_")
    return os.environ.get(key) or os.environ.get("MCYT_TELEGRAM_CHAT_ID", "")


def configured(channel: str = "") -> dict[str, bool]:
    return {
        "telegram": bool(os.environ.get("MCYT_TELEGRAM_BOT_TOKEN") and _chat(channel)),
        "webhook": bool(os.environ.get("MCYT_WEBHOOK_URL")),
    }


def _post(url: str, body: bytes, headers: dict[str, str]) -> None:
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - URL comes from the owner's env, https expected
        r.read()


def send_sync(event: str, channel: str, text: str, data: dict | None = None) -> dict[str, str]:
    """Send to every configured target; returns {target: 'sent' | 'error: ...'} (never raises)."""
    out: dict[str, str] = {}
    token, chat = os.environ.get("MCYT_TELEGRAM_BOT_TOKEN", ""), _chat(channel)
    if token and chat:
        try:
            _post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json.dumps({"chat_id": chat, "text": text, "disable_web_page_preview": False}).encode(),
                {},
            )
            out["telegram"] = "sent"
        except Exception as e:  # noqa: BLE001
            out["telegram"] = f"error: {type(e).__name__}"  # never echo the URL: it holds the token
    url = os.environ.get("MCYT_WEBHOOK_URL", "")
    if url:
        body = json.dumps({"event": event, "channel": channel, "text": text, "data": data or {}}).encode()
        headers = {"X-Mcyt-Event": event}
        if secret := os.environ.get("MCYT_WEBHOOK_SECRET"):
            headers["X-Mcyt-Signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        try:
            _post(url, body, headers)
            out["webhook"] = "sent"
        except Exception as e:  # noqa: BLE001
            out["webhook"] = f"error: {type(e).__name__}"
    for k, v in out.items():
        if v != "sent":
            log.warning("notice %s for %s failed: %s", k, event, v)
    return out


async def send(event: str, channel: str, text: str, data: dict | None = None) -> dict[str, str]:
    if not any(configured(channel).values()):
        return {}
    return await anyio.to_thread.run_sync(send_sync, event, channel, text, data)
