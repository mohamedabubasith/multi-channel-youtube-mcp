# Privacy policy

Multi-Channel YouTube MCP is open-source software that you run yourself. It is not a hosted service.

- **What it accesses:** the YouTube channels you sign in with, through the YouTube Data, Analytics and Reporting
  APIs, using only the permissions you grant on Google's consent screen.
- **Where data goes:** only between the computer or server where you run it, Google's APIs, and the AI client you
  connect to it. The authors receive nothing: there is no telemetry, analytics or remote logging.
- **What is stored locally:** your sign-in tokens (in the OS keychain, or in private files on your own server), and a
  local SQLite database with a quota ledger, an audit log of changes, previews for undo, upload fingerprints, and
  comment-reply mappings. All of it stays on your machine.
- **Deletion / retention:** you can delete stored data for a channel with `mcyt auth remove <alias>` (removes the local
  login and deletes locally stored data for that channel). You can also delete the config and data folders. Local
  YouTube-derived records are kept only as needed for the tool's operation and are pruned after 30 days where
  applicable.
- **Optional notices:** if you configure Telegram or a webhook, the server sends short event messages (for example
  "video uploaded") to the destinations you chose.
- **Revoking access:** you can revoke this app's access in your Google Account at
  <https://security.google.com/settings/security/permissions> (Google security settings) and/or
  <https://myaccount.google.com/permissions>. If you revoke access, remove the local channel data with
  `mcyt auth remove <alias>`.

Use of information received from Google APIs follows the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including
the Limited Use requirements. See also the [Google Privacy Policy](http://www.google.com/policies/privacy).

Contact: open an issue at <https://github.com/mohamedabubasith/multi-channel-youtube-mcp/issues>.
