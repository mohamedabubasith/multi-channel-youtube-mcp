"""Paths and settings.

Everything lives outside the repo, under the user's config and data folders:

- config dir (``MCYT_CONFIG_DIR``, default ``~/.config/multi-channel-youtube-mcp``):
  ``client_secret.json`` (Google OAuth client), ``accounts.json`` (alias -> channel), ``config.toml`` (optional).
- data dir (``MCYT_DATA_DIR``, default ``~/.local/share/multi-channel-youtube-mcp``): ``state.db`` (quota ledger, audit log).

Tokens are kept in the OS keychain, never in these folders (see ``accounts/store.py``).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

APP = "multi-channel-youtube-mcp"

ALL_TOOLSETS = ("core", "analytics", "captions", "live", "admin", "media")
DEFAULT_TOOLSETS = ("core",)


def config_dir() -> Path:
    return Path(os.environ.get("MCYT_CONFIG_DIR", Path.home() / ".config" / APP)).expanduser()


def data_dir() -> Path:
    return Path(os.environ.get("MCYT_DATA_DIR", Path.home() / ".local" / "share" / APP)).expanduser()


def client_secret_path() -> Path:
    return Path(os.environ.get("MCYT_CLIENT_SECRET", config_dir() / "client_secret.json")).expanduser()


@dataclass
class Limits:
    """Daily YouTube Data API limits for one Google Cloud project (defaults = Google's defaults)."""

    units: int = 10_000
    uploads: int = 100  # videos.insert has its own bucket of 100 calls a day
    searches: int = 100  # search.list has its own bucket of 100 calls a day


@dataclass
class Settings:
    toolsets: tuple[str, ...] = DEFAULT_TOOLSETS
    read_only: bool = False
    limits: Limits = field(default_factory=Limits)


def parse_toolsets(value: str | None) -> tuple[str, ...]:
    if not value:
        return DEFAULT_TOOLSETS
    names = [v.strip().lower() for v in value.split(",") if v.strip()]
    if "all" in names:
        return ALL_TOOLSETS
    unknown = [n for n in names if n not in ALL_TOOLSETS]
    if unknown:
        raise ValueError(f"Unknown toolset(s): {', '.join(unknown)}. Choose from: {', '.join(ALL_TOOLSETS)}, all")
    return tuple(dict.fromkeys(names))


def load_settings(toolsets: str | None = None, read_only: bool | None = None) -> Settings:
    """Settings from config.toml, then environment, then explicit arguments (last wins)."""
    s = Settings()
    f = config_dir() / "config.toml"
    if f.exists():
        raw = tomllib.loads(f.read_text())
        srv = raw.get("server", {})
        if "toolsets" in srv:
            s.toolsets = parse_toolsets(",".join(srv["toolsets"]))
        s.read_only = bool(srv.get("read_only", s.read_only))
        lim = raw.get("limits", {})
        s.limits = Limits(
            units=int(lim.get("units", s.limits.units)),
            uploads=int(lim.get("uploads", s.limits.uploads)),
            searches=int(lim.get("searches", s.limits.searches)),
        )
    if os.environ.get("MCYT_TOOLSETS"):
        s.toolsets = parse_toolsets(os.environ["MCYT_TOOLSETS"])
    if os.environ.get("MCYT_READ_ONLY"):
        s.read_only = os.environ["MCYT_READ_ONLY"].lower() in ("1", "true", "yes")
    if toolsets:
        s.toolsets = parse_toolsets(toolsets)
    if read_only is not None:
        s.read_only = read_only
    return s
