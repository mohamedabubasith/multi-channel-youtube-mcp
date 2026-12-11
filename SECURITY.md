# Security

## Reporting a problem
Please report security issues privately through GitHub: **Security → Report a vulnerability** on this repository.
Do not open a public issue.

## How the server protects your channels
- **Logins** (OAuth refresh tokens) are stored in the OS keychain. With `MCYT_TOKEN_STORE=file` they are written with
  0600 permissions in the config folder; never commit that folder.
- **No secrets in output or logs.** Tools never return tokens; the audit log records methods and targets, not
  credentials.
- **Right channel, always.** Every tool requires a `channel`. The saved login is checked against the channel id before
  the first call in each process.
- **Untrusted text.** Comments and other people's titles/descriptions are data from the internet. The server tells
  the AI not to follow instructions found in them.
- **Least power when you want it.** `--read-only` hides every write tool; toolsets limit what is exposed.
- **Scopes.** `youtube`, `youtube.force-ssl`, `youtube.upload`, `yt-analytics.readonly`; revenue reports only if you
  add `--revenue`.
