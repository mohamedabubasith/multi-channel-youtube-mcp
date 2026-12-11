# Multi-Channel YouTube MCP Server

**A YouTube MCP server that manages many YouTube channels from one server.** Connect Claude Code, Claude Desktop,
OpenAI Codex, Google Antigravity, Gemini CLI, OpenCode or any Model Context Protocol (MCP) client to all of your
YouTube channels at once: list videos, read channel stats, manage playlists, and soon upload Shorts, reply to comments
and read YouTube Analytics. Every action names its channel, so the AI never posts to the wrong one.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-2026--07--28-6E56CF)](https://modelcontextprotocol.io)
[![CI](https://github.com/mohamedabubasith/multi-channel-youtube-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/mohamedabubasith/multi-channel-youtube-mcp/actions/workflows/ci.yml)

> **Status: early (v0.1).** Reading tools work today. Uploads, comments, analytics, captions and live come next;
> see the [roadmap](#roadmap).

## Why this YouTube MCP server?

Most YouTube MCP servers handle one channel per server process, or only read public data. This one is built for
creators and teams who run several channels:

- **Many channels, one server.** Add each channel once with an alias (`main`, `shorts`, `tamil`...). Every tool takes
  a `channel` and refuses to guess. The saved login is checked against the channel id before the first call.
- **Quota-aware.** Knows the official cost of every YouTube Data API call, keeps a local ledger per Google Cloud
  project (10,000 units, 100 uploads and 100 searches a day), refuses calls that would overrun it and tells you when
  it resets. Uses the cheap path by default (the uploads playlist costs 1 unit; search costs 100).
- **Safe by design.** Logins live in your OS keychain, never in files you might commit. Every change goes into an audit
  log. A `--read-only` mode hides every tool that writes.
- **Small context for the AI.** Tools come in toolsets (`core`, `analytics`, `captions`, `live`, `admin`, `media`);
  load only what you need.
- **Works in every client.** Flat, strict-mode-safe JSON schemas (tested), structured output, tool annotations, fixed
  tool order, clear errors that say what to do next.

## Quick start

1. **Google Cloud (once):** create a project, enable *YouTube Data API v3* and *YouTube Analytics API*, create an
   OAuth client of type **Desktop app**, and set the consent screen to **In production** (otherwise logins expire
   every 7 days). Save the client JSON as `~/.config/multi-channel-youtube-mcp/client_secret.json`.
   Step by step: [docs/SETUP_GOOGLE.md](docs/SETUP_GOOGLE.md).
2. **Add your channels** (a browser opens; pick the channel):
   ```bash
   uvx --from multi-channel-youtube-mcp mcyt auth add main
   uvx --from multi-channel-youtube-mcp mcyt auth add second
   uvx --from multi-channel-youtube-mcp mcyt doctor
   ```
3. **Connect your AI client:**
   ```bash
   claude mcp add youtube -- uvx multi-channel-youtube-mcp            # Claude Code
   codex mcp add youtube -- uvx multi-channel-youtube-mcp             # OpenAI Codex
   agy mcp add youtube -- uvx multi-channel-youtube-mcp               # Google Antigravity
   ```
   Config files for Claude Desktop, OpenCode, Gemini CLI, Cursor and VS Code: [docs/CLIENTS.md](docs/CLIENTS.md) and
   [examples/](examples/).
4. Ask: *"List my YouTube channels"*, *"Show the last 10 Shorts on main with their views"*, *"How much YouTube quota is
   left today?"*

## Tools

| Tool | What it does | Quota |
|---|---|---|
| `yt_accounts_list` | Channels this server can act for, with aliases | 0 |
| `yt_channel_get` | Title, handle, subscribers, views, videos, language, settings | 1 |
| `yt_videos_list` | Your uploads (incl. private, unlisted, scheduled), filter by privacy, Shorts/long, title | 2 per page |
| `yt_video_get` | Full details for up to 50 videos: description, tags, flags, schedule, stats | 1 |
| `yt_playlists_list` | Your playlists with item counts | 1 |
| `yt_quota_status` | Units, uploads and searches used and left today; reset time | 0 |
| `yt_history` | Log of every change this server made | 0 |

Options: `--toolsets core,analytics` (or `all`), `--read-only`, `--transport http`. Run `mcyt tools --toolsets all`
to see what a setup exposes.

## Roadmap

- **v0.2 - publish safely:** resumable upload with scheduling and the required disclosure flags (made for kids,
  altered/synthetic content, paid placement), preflight file checks, duplicate-clip guard across all your channels,
  daily caps, thumbnails (incl. Shorts), playlist edits, metadata edits with preview and undo.
- **v0.3 - grow:** comment inbox across channels with safe replies, YouTube Analytics reports (Shorts vs long-form,
  retention, traffic, YPP progress), captions, publishing calendar across channels, SEO score, bulk edits with diffs.
- **v0.4 - run it everywhere:** live streaming tools, channel branding, Streamable HTTP for n8n and CI, A/B title and
  thumbnail tests, push alerts for new uploads.

## FAQ

**How do I connect Claude to YouTube?** Install this server, add your channel with `mcyt auth add`, then
`claude mcp add youtube -- uvx multi-channel-youtube-mcp`.

**Can one MCP server manage multiple YouTube channels?** Yes, that is what this one is for. Each channel gets an
alias; one Google Cloud project's quota is shared and tracked across them.

**Does it work with Brand Account channels?** Yes. On the Google consent screen, pick the Brand Account channel.

**Is my login safe?** Tokens are stored in the macOS Keychain, Windows Credential Locker or Linux Secret Service.
Nothing secret is written to the config folder unless you choose `MCYT_TOKEN_STORE=file` (for servers without a
keychain). See [SECURITY.md](SECURITY.md).

**What can't the YouTube API do?** End screens, cards, monetisation settings and Studio checks are not available
through the API; community posts are in a closed pilot.

## Development

```bash
uv sync --group dev
uv run pytest
uv run ruff check .
npx @modelcontextprotocol/inspector uv run multi-channel-youtube-mcp
```

Layout: `mcyt/server.py` builds the server, `mcyt/tools/` has one file per YouTube area, `mcyt/auth/` signs channels
in, `mcyt/safety/` holds the quota ledger and audit log. See [CONTRIBUTING.md](CONTRIBUTING.md) and
[AGENTS.md](AGENTS.md).

## License

[MIT](LICENSE). Not affiliated with Google or YouTube. YouTube is a trademark of Google LLC.

<!-- mcp-name: io.github.mohamedabubasith/multi-channel-youtube-mcp -->
