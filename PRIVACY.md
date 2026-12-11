# Privacy policy

Multi-Channel YouTube MCP is open-source software that you run yourself. It is not a hosted service.

- **What it accesses:** the YouTube channels you sign in with, through the YouTube Data, Analytics and Reporting
  APIs, using only the permissions you grant on Google's consent screen.
- **Where data goes:** only between the computer or server where you run it, Google's APIs, and the AI client you
  connect to it. The authors receive nothing: there is no telemetry, analytics or remote logging.
- **What is stored:** your sign-in tokens (in the OS keychain, or in private files on your own server), and a local
  database with the quota ledger, an audit log of changes, previews for undo, and upload fingerprints. All of it stays
  on your machine. Delete it at any time with `mcyt auth remove <alias>` or by deleting the config and data folders.
- **Optional notices:** if you configure Telegram or a webhook, the server sends short event messages (for example
  "video uploaded") to the destinations you chose.
- **Revoking access:** remove the app at <https://myaccount.google.com/permissions> at any time.

Use of information received from Google APIs follows the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including
the Limited Use requirements.

Contact: open an issue at <https://github.com/mohamedabubasith/multi-channel-youtube-mcp/issues>.
