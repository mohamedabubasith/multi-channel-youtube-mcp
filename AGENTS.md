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
- How it is used: one hosted server (n8n uploads through its REST API) plus the owner's laptop. Logins move with
  `mcyt auth export`/`import`, so both share one Google refresh token. Never revoke tokens by default: it signs the
  server out. Never break existing tool names, parameters or results; n8n flows depend on them.
- The API project has not passed YouTube's audit yet, so YouTube forces uploads to private. Keep that reason in the
  upload privacy warning.
- The `uploads` table is the duplicate-upload guard (`mcyt/safety/guards.py`). Never prune or expire it.
- Analytics dimension values are lower camel case (`shorts`, `videoOnDemand`), not the upper case in some docs.
  Check a claim against a real API answer before changing code that reads it.
