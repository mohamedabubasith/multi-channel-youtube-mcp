# Notes for AI coding agents working on this repo

- Python 3.11+, `uv`. Run `uv run pytest` and `uv run ruff check .` before every commit.
- MCP SDK: `mcp` 2.x. The server class is `MCPServer` (`from mcp.server.mcpserver import MCPServer`); FastMCP is gone.
- Layout: `mcyt/server.py` (builds the server), `mcyt/tools/<area>.py` (one file per YouTube area), `mcyt/auth/`
  (sign-in, keychain, API clients), `mcyt/safety/` (quota ledger, audit log, SQLite), `mcyt/errors.py`.
- A new tool: decorate with `@tool(title=..., toolset=..., write=...)` from `mcyt/tools/_registry.py`, import the
  module in `server.py`, return a pydantic model, take `channel: Channel` first, and route every API call through
  `auth.clients.call()` (it charges quota, checks the channel, audits writes and maps errors).
- Schema rules (enforced by `tests/contract`): name `yt_<area>_<verb>` ≤ 40 chars; no `X | None` parameters (use
  defaults); no `$ref`/`anyOf`/`format`; a description a new teammate can act on, including the quota cost.
- Never commit tokens, client secrets, chat ids, channel ids of real users, or personal paths.
