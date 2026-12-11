# Connect an AI client

The server runs over stdio: `uvx multi-channel-youtube-mcp` (add `--toolsets core,analytics` or `--read-only` as you
like). Ready-made files are in [`examples/`](../examples/).

## Claude Code
```bash
claude mcp add youtube -- uvx multi-channel-youtube-mcp
# shared with a team: add --scope project (writes .mcp.json)
```

## Claude Desktop
`claude_desktop_config.json`:
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["multi-channel-youtube-mcp"] } } }
```

## OpenAI Codex CLI
`~/.codex/config.toml`:
```toml
[mcp_servers.youtube]
command = "uvx"
args = ["multi-channel-youtube-mcp"]
tool_timeout_sec = 300   # uploads take longer than the 60 s default
```

## Google Antigravity CLI (agy)
```bash
agy mcp add youtube -- uvx multi-channel-youtube-mcp
```
or `~/.gemini/config/mcp_config.json`:
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["multi-channel-youtube-mcp"], "timeoutSeconds": 300 } } }
```

## Gemini CLI
`~/.gemini/settings.json`:
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["multi-channel-youtube-mcp"], "timeout": 300000 } } }
```

## OpenCode
`opencode.json`:
```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": { "youtube": { "type": "local", "command": ["uvx", "multi-channel-youtube-mcp"] } }
}
```

## Cursor / VS Code
`.cursor/mcp.json` or `.vscode/mcp.json`:
```json
{ "mcpServers": { "youtube": { "command": "uvx", "args": ["multi-channel-youtube-mcp"] } } }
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
| `MCYT_PUBLIC_URL` | HTTP mode: public https address of this server, enables WebSub push alerts |
| `MCYT_TELEGRAM_BOT_TOKEN` | Optional: send notices through this Telegram bot |
| `MCYT_TELEGRAM_CHAT_ID` / `MCYT_TELEGRAM_CHAT_ID_<ALIAS>` | Chat for notices (default / per channel) |
| `MCYT_WEBHOOK_URL` | Optional: POST every notice as JSON here (e.g. an n8n flow that cross-posts to Instagram) |
| `MCYT_WEBHOOK_SECRET` | Optional: signs webhook bodies, header `X-Mcyt-Signature: sha256=<hmac>` |
