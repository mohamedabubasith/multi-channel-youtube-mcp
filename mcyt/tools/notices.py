"""Check the optional notices (Telegram, webhook) without uploading anything."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from .. import notify
from ._registry import tool


class NoticeTest(BaseModel):
    configured: dict[str, bool]
    results: dict[str, str]
    note: str


@tool(title="Send a test notice", write=True, idempotent=False)
async def yt_notify_test(
    channel: Annotated[str, Field(description="Alias whose Telegram chat to use; empty = the default chat.")] = "",
) -> NoticeTest:
    """Show which notices are set up (Telegram, webhook for cross-posting) and send a test message to each.
    Notices are sent after uploads, replies, published videos and finished A/B tests. Set up only through
    environment variables (see the README); no YouTube quota."""
    alias = channel.strip().lower()
    conf = notify.configured(alias)
    res = await notify.send("test", alias, "Test notice from multi-channel-youtube-mcp.", {"test": True})
    note = "" if any(conf.values()) else ("Nothing configured. Set MCYT_TELEGRAM_BOT_TOKEN and MCYT_TELEGRAM_CHAT_ID, "
                                          "and/or MCYT_WEBHOOK_URL, in the server's environment.")
    return NoticeTest(configured=conf, results=res, note=note)
