# Connect an AI client

The server runs over stdio: `uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp multi-channel-youtube-mcp` (add `--toolsets core,analytics` or `--read-only` as you
like). Ready-made files are in [`examples/`](../examples/). Every tool is listed in [TOOLS.md](TOOLS.md).

## Tested clients

Smoke test (2026-12-11, v0.5.0, `--toolsets all`): the client lists the tools, calls `yt_accounts_list`,
`yt_media_probe` and `yt_quota_status` (which must come back as a readable error without a Google client).

| Client | Version | Result |
|---|---|---|
| Claude Code | 2.1.317 | Pass: 54 tools, all three calls |
| OpenAI Codex CLI | 0.156.1 | Pass: 54 tools, all three calls |
| OpenCode | 1.19.6 | Pass: 54 tools, all three calls |
| Google Antigravity CLI | 1.5.29 | Server added and started; headless runs need an allow rule (below) before tools run |
| Gemini CLI | 0.70.0 | Not testable: Google ended Gemini CLI for personal accounts (moved to Antigravity). Schemas are checked for Gemini by the contract test |

## Claude Code
```bash
claude mcp add youtube -- uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp multi-channel-youtube-mcp
# shared with a team: add --scope project (writes .mcp.json)
```

## Claude Desktop
`claude_desktop_config.json`:
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["--from", "git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp", "multi-channel-youtube-mcp"] } } }
```

## OpenAI Codex CLI
`~/.codex/config.toml`:
```toml
[mcp_servers.youtube]
command = "uvx"
args = ["--from", "git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp", "multi-channel-youtube-mcp"]
tool_timeout_sec = 300   # uploads take longer than the 60 s default
```

## Google Antigravity CLI (agy)
```bash
agy mcp add youtube -- uvx --from git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp multi-channel-youtube-mcp
```
Headless runs (`agy -p`) cannot ask before a tool runs, so allow the server in `settings.json` first:
`"permissions": { "allow": ["mcp(youtube)"] }`.

Or edit `~/.gemini/config/mcp_config.json`:
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["--from", "git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp", "multi-channel-youtube-mcp"], "timeoutSeconds": 300 } } }
```

## Gemini CLI
`~/.gemini/settings.json` (headless `gemini -p` also needs `--skip-trust` outside a trusted folder):
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["--from", "git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp", "multi-channel-youtube-mcp"], "timeout": 300000 } } }
```

## OpenCode
`opencode.json`:
```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": { "youtube": { "type": "local", "command": ["uvx", "--from", "git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp", "multi-channel-youtube-mcp"] } }
}
```

## Cursor / VS Code
`.cursor/mcp.json` or `.vscode/mcp.json`:
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["--from", "git+https://github.com/mohamedabubasith/multi-channel-youtube-mcp", "multi-channel-youtube-mcp"] } } }
```

## HTTP mode (n8n, GitHub Actions, remote clients)
One server process can also serve over Streamable HTTP (stateless, JSON responses):
```bash
export MCYT_HTTP_TOKEN=$(openssl rand -hex 32)          # required unless bound to 127.0.0.1
multi-channel-youtube-mcp --transport http --host 0.0.0.0 --port 8765 --toolsets all
```
Clients send `Authorization: Bearer $MCYT_HTTP_TOKEN` to `http://<host>:8765/mcp`. `GET /healthz` needs no token.
Put it behind HTTPS (a reverse proxy or tunnel) before exposing it to the internet.

- **n8n:** the *MCP Client* node, transport *HTTP Streamable*, URL `.../mcp`, auth *Bearer*.
- **Claude Code:** `claude mcp add --transport http youtube https://<host>/mcp --header "Authorization: Bearer <token>"`.

### claude.ai, Claude Desktop and phone (OAuth login)
With `MCYT_PUBLIC_URL` set to the server's https address, the server also speaks OAuth 2.1 (dynamic client
registration, PKCE, refresh tokens), so it can be added as a **custom connector**:
1. claude.ai > Settings > Connectors > *Add custom connector*, URL `https://<host>/mcp`.
2. A page on your server opens: type the server password (`MCYT_OAUTH_PASSWORD`, or `MCYT_HTTP_TOKEN` if unset)
   and press *Approve*.
3. The connector then works in claude.ai, Claude Desktop and the Claude phone app.

Only these redirect addresses may register: the claude.ai/claude.com callbacks and loopback (`http://127.0.0.1`,
`http://localhost`). Add other https prefixes with `MCYT_OAUTH_REDIRECTS` (comma list). The static bearer token
keeps working for n8n and CLI clients. `MCYT_OAUTH=0` turns the login off.

In HTTP mode the server also rotates A/B tests hourly and, when `MCYT_PUBLIC_URL` is set to its public address,
subscribes to YouTube's push feed (WebSub) for every channel, so new videos trigger a notice without polling.

## Environment variables
| Variable | Meaning |
|---|---|
| `MCYT_TOOLSETS` | `core` (default), `analytics`, `captions`, `live`, `admin`, or `all` |
| `MCYT_READ_ONLY` | `1` hides every tool that changes anything |
| `MCYT_CONFIG_DIR` | Default `~/.config/multi-channel-youtube-mcp` |
| `MCYT_DATA_DIR` | Default `~/.local/share/multi-channel-youtube-mcp` (quota ledger, audit log) |
| `MCYT_CLIENT_SECRET` | Path to the OAuth client JSON |
| `MCYT_TOKEN_STORE` | `file` to store logins in 0600 files instead of the OS keychain (headless servers) |
| `MCYT_HTTP_TOKEN` | Bearer token for HTTP mode (24+ random characters) |
| `MCYT_PUBLIC_URL` | HTTP mode: public https address of this server, enables WebSub push alerts and OAuth login |
| `MCYT_OAUTH_PASSWORD` | Password typed on the connector login page (12+ characters; default `MCYT_HTTP_TOKEN`) |
| `MCYT_OAUTH_REDIRECTS` | Extra allowed OAuth redirect prefixes (https only), comma separated |
| `MCYT_OAUTH` | `0` turns the OAuth login off |
| `MCYT_SERVE` | HTTP mode: `mcp` (default), `api` (REST only) or `both`; see [REST.md](REST.md) |
| `MCYT_MEDIA_MAX_MB` | Size cap for videos sent to the REST API or downloaded from `video_url` (default 2048) |
| `MCYT_TELEGRAM_BOT_TOKEN` | Optional: send notices through this Telegram bot |
| `MCYT_TELEGRAM_CHAT_ID` / `MCYT_TELEGRAM_CHAT_ID_<ALIAS>` | Chat for notices (default / per channel) |
| `MCYT_WEBHOOK_URL` | Optional: POST every notice as JSON here (e.g. an n8n flow that cross-posts to Instagram) |
| `MCYT_WEBHOOK_SECRET` | Optional: signs webhook bodies, header `X-Mcyt-Signature: sha256=<hmac>` |
