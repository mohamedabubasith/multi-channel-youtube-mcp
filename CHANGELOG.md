# Changelog

## 0.3.0 (unreleased)
- `analytics` toolset: `yt_analytics_report` (11 presets incl. Shorts vs long-form, retention, search terms,
  revenue), `yt_analytics_query`, `yt_ypp_progress`, `yt_channels_compare`, `yt_schedule_suggest`,
  `yt_reporting_jobs`, `yt_reporting_fetch`.
- `captions` toolset: list, upload, update, download, delete caption tracks.
- `yt_calendar`: scheduled and recent videos across all channels, with clashes and empty days.
- `yt_seo_score` and `yt_bulk_metadata_plan` (one edit on up to 50 videos, previewed; skips videos that already
  have the text).
- `yt_changes_apply` now takes `change_ids` (1-50); each is re-checked and one failure does not stop the rest.
  **Breaking:** the old `change_id` argument is gone.
- Resources `youtube://channels`, `youtube://quota`; prompts `weekly_review`, `triage_comments`, `publish_short`.
- The channel-id check now runs before the first call to any Google API, not only the Data API.

## 0.2.0 (unreleased)
- Upload: `yt_upload_preflight`, `yt_video_upload` (resumable, progress, scheduling, explicit made-for-kids /
  synthetic-media / paid-placement disclosures, thumbnail and playlist in one call), `yt_upload_status`,
  `yt_thumbnail_set` (Shorts too).
- Guards: duplicate check across all channels (exact file hash + perceptual frame hashes, so re-encodes are caught),
  daily upload cap per channel (`[policy]` in config.toml), similar-title warning, metadata limits, `MCYT_MEDIA_DIRS`.
- Edits with preview, apply and undo: `yt_video_update`, `yt_changes_apply`, `yt_changes_undo`, `yt_changes_list`;
  refuses to overwrite edits made on YouTube since the preview.
- `yt_video_delete` (title-confirmed, snapshot kept), playlists: `yt_playlist_save`, `yt_playlist_delete`,
  `yt_playlist_items`.
- Comments: `yt_comments_inbox` across all channels with untrusted-text marking, `yt_comment_reply` (never twice),
  `yt_comment_moderate`, `yt_comment_edit`, `yt_comment_delete`.

## 0.1.0 (unreleased)
- One MCP server for many YouTube channels: aliases, OS-keychain logins, channel-id check before the first call.
- `mcyt` CLI: `auth add|list|remove`, `doctor`, `quota`, `tools`, `serve`.
- Tools: `yt_accounts_list`, `yt_channel_get`, `yt_videos_list`, `yt_video_get`, `yt_playlists_list`,
  `yt_quota_status`, `yt_history`.
- Quota ledger with official costs and separate upload/search buckets; audit log; toolsets; read-only mode.
- Contract tests keep every tool schema portable across Claude, Codex, Gemini, OpenCode and Antigravity.
