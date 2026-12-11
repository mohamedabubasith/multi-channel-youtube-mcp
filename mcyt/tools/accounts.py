"""Accounts: which channels this server can act for."""

from __future__ import annotations

from pydantic import BaseModel

from ..auth.store import load_accounts, load_token
from ._registry import tool


class AccountInfo(BaseModel):
    alias: str
    channel_id: str
    title: str
    signed_in: bool
    analytics_access: bool
    revenue_access: bool


class AccountsList(BaseModel):
    channels: list[AccountInfo]
    how_to_add: str


@tool(title="List channels", open_world=False)
async def yt_accounts_list() -> AccountsList:
    """List every YouTube channel this server can act for, with its alias. Call this first: every other tool
    needs a `channel` value, and the server never guesses which channel you mean."""
    out = []
    for acc in load_accounts().values():
        out.append(
            AccountInfo(
                alias=acc.alias,
                channel_id=acc.channel_id,
                title=acc.title,
                signed_in=bool(load_token(acc.alias)),
                analytics_access=any(s.endswith("yt-analytics.readonly") for s in acc.scopes),
                revenue_access=any(s.endswith("yt-analytics-monetary.readonly") for s in acc.scopes),
            )
        )
    return AccountsList(
        channels=out,
        how_to_add="Adding a channel needs a browser sign-in, so the person runs `mcyt auth add <alias>` in a "
        "terminal (add --revenue for revenue reports). Removing: `mcyt auth remove <alias>`.",
    )
