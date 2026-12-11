"""Signing a channel in: Google's installed-app (loopback) OAuth flow, run from the `mcyt auth add` command."""

from __future__ import annotations

import json

from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from ..config import client_secret_path
from ..errors import AccountError
from .store import Account, add_account, validate_alias

SCOPES_BASE = [
    "https://www.googleapis.com/auth/youtube",  # manage the channel (includes upload)
    "https://www.googleapis.com/auth/youtube.force-ssl",  # comments, captions
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
SCOPE_MONETARY = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"
SCOPE_MEMBERS = "https://www.googleapis.com/auth/youtube.channel-memberships.creator"


def project_id() -> str:
    """The OAuth client id (public, not a secret) identifies the Google Cloud project for the quota ledger."""
    p = client_secret_path()
    if not p.exists():
        raise AccountError(
            f"No Google OAuth client found at {p}. Create a 'Desktop app' OAuth client in Google Cloud, download it "
            "and save it there (or set MCYT_CLIENT_SECRET). See docs/SETUP_GOOGLE.md."
        )
    raw = json.loads(p.read_text())
    return (raw.get("installed") or raw.get("web") or {}).get("client_id", "unknown")


def sign_in(alias: str, *, monetary: bool = False, members: bool = False, open_browser: bool = True) -> Account:
    """Open the browser, let the user pick the channel, save the token, return the account."""
    alias = validate_alias(alias)
    project_id()  # clear error if the client secret is missing
    scopes = SCOPES_BASE + ([SCOPE_MONETARY] if monetary else []) + ([SCOPE_MEMBERS] if members else [])
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path()), scopes=scopes)
    creds = flow.run_local_server(
        port=0,
        open_browser=open_browser,
        prompt="consent",  # always return a refresh token
        access_type="offline",
        authorization_prompt_message=f"Sign in and pick the channel for '{alias}' in your browser: {{url}}",
        success_message="Signed in. You can close this tab and go back to the terminal.",
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    items = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
    if not items:
        raise AccountError("This Google account has no YouTube channel. Pick a channel on the consent screen.")
    ch = items[0]
    acc = Account(alias=alias, channel_id=ch["id"], title=ch["snippet"]["title"], scopes=list(creds.scopes or scopes))
    add_account(acc, creds.to_json())
    return acc
