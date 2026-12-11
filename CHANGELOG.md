# Changelog

## 0.1.0 (unreleased)
- One MCP server for many YouTube channels: aliases, OS-keychain logins, channel-id check before the first call.
- `mcyt` CLI: `auth add|list|remove`, `doctor`, `quota`, `tools`, `serve`.
- Tools: `yt_accounts_list`, `yt_channel_get`, `yt_videos_list`, `yt_video_get`, `yt_playlists_list`,
  `yt_quota_status`, `yt_history`.
- Quota ledger with official costs and separate upload/search buckets; audit log; toolsets; read-only mode.
- Contract tests keep every tool schema portable across Claude, Codex, Gemini, OpenCode and Antigravity.
