# Multi-Channel YouTube MCP Server

**A YouTube MCP server that manages many YouTube channels from one server.** Connect Claude Code, Claude Desktop,
OpenAI Codex, Google Antigravity, Gemini CLI, OpenCode or any Model Context Protocol (MCP) client to all of your
YouTube channels at once: upload Shorts safely, edit with undo, reply to comments, read YouTube Analytics, manage
captions and playlists, and see one publishing calendar for every channel. Every action names its channel, so the AI never posts to the wrong one.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-2026--07--28-6E56CF)](https://modelcontextprotocol.io)
[![CI](https://github.com/mohamedabubasith/multi-channel-youtube-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/mohamedabubasith/multi-channel-youtube-mcp/actions/workflows/ci.yml)

> **Status: early (v0.5).** Uploads, edits with undo, bulk edits, playlists, comments, Analytics, captions, a
> cross-channel calendar, SEO score, A/B tests, live streaming, channel admin, HTTP mode, Telegram/webhook notices
> and local media tools work today. Tested in Claude Code, Codex and OpenCode. See the [roadmap](#roadmap).

## Why this YouTube MCP server?

Most YouTube MCP servers handle one channel per server process, or only read public data. This one is built for
creators and teams who run several channels:

- **Many channels, one server.** Add each channel once with an alias (`main`, `shorts`, `tamil`...). Every tool takes
  a `channel` and refuses to guess. The saved login is checked against the channel id before the first call.
- **Quota-aware.** Knows the official cost of every YouTube Data API call, keeps a local ledger per Google Cloud
  project (10,000 units, 100 uploads and 100 searches a day), refuses calls that would overrun it and tells you when
  it resets. Uses the cheap path by default (the uploads playlist costs 1 unit; search costs 100).
- **Safe by design.** Logins live in your OS keychain, never in files you might commit. Edits are previewed as a diff
  and can be undone. The same video (even re-encoded) can't be uploaded twice across your channels by accident, and
  each channel has a daily upload cap. Replies are never sent twice. Every change goes into an audit log. A
  `--read-only` mode hides every tool that writes.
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
   uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp mcyt auth add main
   uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp mcyt auth add second
   uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp mcyt doctor
   ```
3. **Connect your AI client:**
   ```bash
   claude mcp add youtube -- uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp multi-channel-youtube-mcp            # Claude Code
   codex mcp add youtube -- uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp multi-channel-youtube-mcp             # OpenAI Codex
   agy mcp add youtube -- uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp multi-channel-youtube-mcp               # Google Antigravity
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
| `yt_upload_preflight` | Check file + metadata before upload: Shorts eligibility, limits, schedule, daily cap, duplicates on **any** of your channels | 0 |
| `yt_video_upload` | Resumable upload with progress; disclosures always explicit (kids, synthetic, paid); schedule, thumbnail, playlist in one call | 1 upload (+50 each extra) |
| `yt_upload_status` | Processing progress, failure or rejection reason | 1 |
| `yt_thumbnail_set` | Custom thumbnail for videos and Shorts (jpg/png up to 50 MB) | 50 |
| `yt_video_update` | Edit title, description, tags, privacy, schedule, flags, languages: **preview first**, apply, undo | 1 + 50 |
| `yt_video_delete` | Delete, confirmed by typing the exact title; details kept in history | 51 |
| `yt_bulk_metadata_plan` | Same edit on up to 50 videos (footer link, find/replace, tags, languages, disclosures) as previews | 1 |
| `yt_changes_apply` / `yt_changes_undo` / `yt_changes_list` | Apply 1-50 previews (each re-checked first), undo an applied edit (refuses if edited again since), list changes | 51 each / 51 / 0 |
| `yt_seo_score` | 0-100 score for a video or a draft, with the exact fix for each failed check | 0-1 |
| `yt_calendar` | One timeline of scheduled and recent videos across **all** channels; flags clashes and empty days | 2 per channel |
| `yt_playlists_list` | Your playlists with item counts | 1 |
| `yt_playlist_save` / `yt_playlist_delete` | Create or edit (undoable) / delete (title-confirmed) a playlist | 50 |
| `yt_playlist_items` | List, add (at a position), remove, reorder videos | 1 / 50 |
| `yt_comments_inbox` | Newest unanswered (or all / held) comments across **all** channels; viewer text marked untrusted | 1 per channel |
| `yt_comment_reply` | Reply as the channel; never replies twice in one thread | 51 |
| `yt_comment_moderate` | Approve, hold or reject comments; ban authors | 50 |
| `yt_comment_edit` / `yt_comment_delete` | Edit or delete the channel's own comments | 50 |
| `yt_ab_test` | A/B test 2-4 titles and/or thumbnails: rotates them, scores views per day, keeps the winner | 50 per switch |
| `yt_notify_test` | Check and test Telegram / webhook notices | 0 |
| `yt_quota_status` | Units, uploads and searches used and left today; reset time | 0 |
| `yt_history` | Log of every change this server made | 0 |

**`analytics` toolset** (uses the YouTube Analytics quota, not the 10,000 Data API units):

| Tool | What it does |
|---|---|
| `yt_analytics_report` | Presets: overview, daily, top videos, Shorts vs long-form, traffic sources, search terms, geography, devices, demographics, retention, revenue |
| `yt_analytics_query` | Any Analytics API query when no preset fits |
| `yt_ypp_progress` | Distance to the YouTube Partner Program (both tiers): subscribers, watch hours, Shorts views |
| `yt_channels_compare` | Your channels side by side over the same period |
| `yt_schedule_suggest` | Best weekdays to publish from the channel's own history |
| `yt_reporting_jobs` / `yt_reporting_fetch` | Daily bulk CSV reports (Reporting API): create jobs, read the newest report |

**`captions` toolset:** `yt_captions_list` (50), `yt_caption_upload` (400), `yt_caption_update` (450),
`yt_caption_download` (200, SRT/VTT/SBV/TTML), `yt_caption_delete` (50).

**`live` toolset:** `yt_live_broadcasts` (list, create, update, bind, transition, delete; 1 each),
`yt_live_streams` (RTMP ingest; stream keys hidden unless asked; 1), `yt_live_chat` (read with untrusted-text
marking 5, send / delete 20, ban / add moderator 200), `yt_superchats` (1).

**`admin` toolset:** `yt_channel_update` (About text, keywords, country, language, trailer; preview and undo),
`yt_channel_banner_set` (100), `yt_channel_sections` (home-page shelves), `yt_watermark` (set / unset),
`yt_subscriptions` (list / add / remove), `yt_members` (needs `mcyt auth add <alias> --members`).

**`media` toolset** (needs ffmpeg; no quota): `yt_media_probe` (length, size, Shorts check),
`yt_media_thumbnail` (best or chosen frame, cropped to 16:9 or 9:16), `yt_media_loudness` (measure; write a copy
normalised to YouTube's -14 LUFS).

Every tool with every parameter: [docs/TOOLS.md](docs/TOOLS.md).

**Resources:** `youtube://channels`, `youtube://quota`. **Prompts:** `weekly_review`, `triage_comments`,
`publish_short` (hidden in read-only mode).

Options: `--toolsets core,analytics` (or `all`), `--read-only`, `--transport http`. Run `mcyt tools --toolsets all`
to see what a setup exposes.

## HTTP mode, notices and push alerts

- **HTTP:** `MCYT_HTTP_TOKEN=... multi-channel-youtube-mcp --transport http --host 0.0.0.0` serves the same tools
  over Streamable HTTP with a bearer token, for n8n, GitHub Actions or remote clients. Details:
  [docs/CLIENTS.md](docs/CLIENTS.md#http-mode-n8n-github-actions-remote-clients).
- **REST API:** set `MCYT_SERVE=both` (or `api`) and the same tools answer plain HTTP: JSON in, `{data, meta}` out,
  RFC 9457 errors, uploads by file or URL, interactive docs at `/docs`. See [docs/REST.md](docs/REST.md).
- **claude.ai connector:** with `MCYT_PUBLIC_URL` set, add `https://<host>/mcp` as a custom connector in claude.ai;
  approve once with the server password (OAuth 2.1 login). Works in Claude Desktop and the phone app too.
- **Notices:** set `MCYT_TELEGRAM_BOT_TOKEN` + `MCYT_TELEGRAM_CHAT_ID` (or `_<ALIAS>` per channel) and/or
  `MCYT_WEBHOOK_URL`. You get a message after uploads, replies, published videos and finished A/B tests. The
  webhook is the cross-posting hook: point it at a flow that re-posts new Shorts elsewhere.
- **Push alerts:** in HTTP mode with `MCYT_PUBLIC_URL`, the server subscribes to YouTube's WebSub feed for each
  channel, so a video going public (including scheduled ones) triggers a `video.published` notice in seconds.
- **A/B tests** rotate on `mcyt ab tick` (run hourly from cron) or by themselves in HTTP mode. YouTube's API can't
  split viewers at the same time, so variants run one after another; prefer videos past their first week.

## Roadmap

- ~~**v0.2 - publish safely:** upload with disclosures and scheduling, preflight, duplicate guard across channels,
  daily caps, thumbnails, playlists, edits with preview and undo, comment inbox and replies.~~ Done.
- ~~**v0.3 - grow:** YouTube Analytics reports (Shorts vs long-form, retention, traffic, YPP progress), Reporting
  API, captions, publishing calendar across channels, SEO score, bulk edits with diffs, resources and prompts.~~ Done.
- ~~**v0.4 - run it everywhere:** live streaming tools, channel admin, Streamable HTTP for n8n and CI, A/B title and
  thumbnail tests, push alerts for new uploads, Telegram and webhook notices.~~ Done.
- ~~**v0.5 - every client:** tested in Claude Code, Codex and OpenCode; generated tool reference;
  local media tools (probe, best-frame thumbnail, loudness).~~ Done.
- **Next:** a live test against real channels.

## FAQ

**How do I connect Claude to YouTube?** Install this server, add your channel with `mcyt auth add`, then
`claude mcp add youtube -- uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp multi-channel-youtube-mcp`.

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
