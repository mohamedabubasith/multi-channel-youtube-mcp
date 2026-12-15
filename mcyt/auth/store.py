"""Channel registry (alias -> channel id) and token storage.

- ``accounts.json`` in the config dir holds only non-secret data: alias, channel id, title, scopes.
- Tokens go to the OS keychain (macOS Keychain, Windows Credential Locker, Secret Service on Linux) through
  ``keyring``. Where no keychain exists (CI, headless Linux), set ``MCYT_TOKEN_STORE=file`` and tokens are written
  to ``<config dir>/tokens/<alias>.json`` with 0600 permissions.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import keyring

from ..config import APP, config_dir
from ..errors import AccountError

ALIAS_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


@dataclass
class Account:
    alias: str
    channel_id: str
    title: str = ""
    scopes: list[str] = field(default_factory=list)
    added_at: str = ""


def _registry_path() -> Path:
    return config_dir() / "accounts.json"


def load_accounts() -> dict[str, Account]:
    p = _registry_path()
    if not p.exists():
        return {}
    raw = json.loads(p.read_text())
    return {a: Account(**v) for a, v in raw.get("accounts", {}).items()}


def _save_accounts(accounts: dict[str, Account]) -> None:
    p = _registry_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"accounts": {a: asdict(v) for a, v in sorted(accounts.items())}}, indent=2))
    tmp.replace(p)


def validate_alias(alias: str) -> str:
    alias = alias.strip().lower()
    if not ALIAS_RE.match(alias):
        raise AccountError(
            "Alias must be 1-32 characters: lowercase letters, digits, '-' or '_' (e.g. 'main', 'shorts-en')."
        )
    return alias


def resolve(channel: str) -> Account:
    """Find an account by alias or by channel id (UC...). Never guesses."""
    accounts = load_accounts()
    if not accounts:
        raise AccountError("No channels added yet. Run `mcyt auth add <alias>` in a terminal to sign in a channel.")
    key = channel.strip()
    if key.lower() in accounts:
        return accounts[key.lower()]
    for acc in accounts.values():
        if acc.channel_id == key:
            return acc
    raise AccountError(f"Unknown channel '{channel}'. Known aliases: {', '.join(sorted(accounts))}.")


def add_account(acc: Account, token_json: str) -> None:
    accounts = load_accounts()
    for other in accounts.values():
        if other.channel_id == acc.channel_id and other.alias != acc.alias:
            raise AccountError(f"Channel {acc.channel_id} is already added as '{other.alias}'.")
    acc.added_at = acc.added_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    save_token(acc.alias, token_json)
    accounts[acc.alias] = acc
    _save_accounts(accounts)


def revoke_token(token_json: str) -> None:
    """Best-effort programmatic revocation with Google (per OAuth revocation)."""
    import urllib.parse
    import urllib.request

    try:
        data = json.loads(token_json)
    except Exception:
        return
    token = data.get("refresh_token") or data.get("token")
    if not token:
        return
    body = urllib.parse.urlencode({"token": token}).encode()
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/revoke",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10):  # nosec - fixed Google revocation endpoint
            pass
    except Exception:
        # Token may already be invalid/revoked; local deletion still proceeds.
        return


def remove_account(alias: str, *, revoke: bool = False) -> bool:
    """Forget a channel here and delete its local data. revoke=True also cancels the login at Google, which signs
    out every machine sharing it (`mcyt auth export`/`import` copies one login to the server)."""
    accounts = load_accounts()
    if alias not in accounts:
        return False
    token = load_token(alias)
    if revoke and token:
        revoke_token(token)
    del accounts[alias]
    _save_accounts(accounts)
    delete_token(alias)
    try:
        from ..safety.state import purge_channel

        purge_channel(alias)
    except Exception:
        # Local auth removal should still succeed even if local DB cleanup fails.
        pass
    return True


# --- tokens -----------------------------------------------------------------------------------------------------


def _file_mode() -> bool:
    return os.environ.get("MCYT_TOKEN_STORE", "").lower() == "file"


def _token_file(alias: str) -> Path:
    return config_dir() / "tokens" / f"{alias}.json"


def save_token(alias: str, token_json: str) -> None:
    if _file_mode():
        f = _token_file(alias)
        f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(token_json)
        return
    keyring.set_password(APP, alias, token_json)


def load_token(alias: str) -> str | None:
    if _file_mode():
        f = _token_file(alias)
        return f.read_text() if f.exists() else None
    return keyring.get_password(APP, alias)


def delete_token(alias: str) -> None:
    if _file_mode():
        _token_file(alias).unlink(missing_ok=True)
        return
    try:
        keyring.delete_password(APP, alias)
    except keyring.errors.PasswordDeleteError:
        pass


# --- moving logins to a server -----------------------------------------------------------------------------------


def export_bundle() -> str:
    """One line holding the OAuth client and every channel's login, to paste into `mcyt auth import` on a server.
    It is a secret: whoever has it can act as your channels."""
    import base64

    from ..config import client_secret_path

    accounts = load_accounts()
    if not accounts:
        raise AccountError("No channels to export. Run `mcyt auth add <alias>` first.")
    tokens = {a: load_token(a) for a in accounts}
    missing = [a for a, t in tokens.items() if not t]
    if missing:
        raise AccountError(f"No saved login for: {', '.join(missing)}. Run `mcyt auth add` for them first.")
    cs = client_secret_path()
    body = {
        "v": 1,
        "client_secret": cs.read_text() if cs.exists() else "",
        "accounts": [asdict(a) for a in accounts.values()],
        "tokens": tokens,
    }
    import textwrap
    import zlib

    data = "mcyt2:" + base64.b64encode(zlib.compress(json.dumps(body).encode(), 9)).decode()
    return "\n".join(textwrap.wrap(data, 76))  # short lines: terminals cut single lines at 4096 characters


def import_bundle(line: str) -> list[str]:
    """Save the logins from an export (line breaks and spaces in the pasted text are ignored)."""
    import base64
    import zlib

    from ..config import client_secret_path

    line = "".join(line.split())  # pasted text may carry line breaks and spaces
    if line[:6] not in ("mcyt1:", "mcyt2:"):
        raise AccountError("That is not an export from `mcyt auth export` (it should start with 'mcyt2:').")
    raw = base64.b64decode(line[6:])
    body = json.loads(zlib.decompress(raw) if line.startswith("mcyt2:") else raw)
    if body.get("client_secret"):
        cs = client_secret_path()
        cs.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(cs, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(body["client_secret"])
    accounts = load_accounts()
    for raw in body["accounts"]:
        acc = Account(**raw)
        save_token(acc.alias, body["tokens"][acc.alias])
        accounts[acc.alias] = acc
    _save_accounts(accounts)
    return sorted(a["alias"] for a in body["accounts"])
