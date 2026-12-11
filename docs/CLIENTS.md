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

## Environment variables
| Variable | Meaning |
|---|---|
| `MCYT_TOOLSETS` | `core` (default), `analytics`, `captions`, `live`, `admin`, `media`, or `all` |
| `MCYT_READ_ONLY` | `1` hides every tool that changes anything |
| `MCYT_CONFIG_DIR` | Default `~/.config/multi-channel-youtube-mcp` |
| `MCYT_DATA_DIR` | Default `~/.local/share/multi-channel-youtube-mcp` (quota ledger, audit log) |
| `MCYT_CLIENT_SECRET` | Path to the OAuth client JSON |
| `MCYT_TOKEN_STORE` | `file` to store logins in 0600 files instead of the OS keychain (headless servers) |
