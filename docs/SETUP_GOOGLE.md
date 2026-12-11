# Google Cloud setup (once)

You need one Google Cloud project and one OAuth client. All your channels sign in through the same client and share
its daily quota.

1. Open <https://console.cloud.google.com/> and create a project (for example `youtube-mcp`).
2. **APIs & Services → Library**, enable:
   - YouTube Data API v3 (required)
   - YouTube Analytics API (for analytics tools)
   - YouTube Reporting API (optional, for bulk reports)
3. **APIs & Services → OAuth consent screen** (Google Auth Platform):
   - User type: **External**. App name: anything. Add your email as support and developer contact.
   - **Publishing status: In production.** In "Testing", Google expires refresh tokens after 7 days and every channel
     would need to sign in again each week. An unverified app in production works for your own accounts; you will see
     an "unverified app" warning once per sign-in. Click *Advanced → Go to (app)*.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**, type **Desktop app**. Download the JSON.
5. Save it as `~/.config/multi-channel-youtube-mcp/client_secret.json` (or point `MCYT_CLIENT_SECRET` at it).
6. Add each channel:
   ```bash
   mcyt auth add main            # add --revenue to also allow revenue reports
   mcyt doctor
   ```
   In the browser, choose the Google account, then **the channel** (Brand Account channels are listed there).

## Quota

- 10,000 units a day per project; list calls cost 1, most writes 50, captions 200-450.
- Uploads (`videos.insert`) and searches (`search.list`) each have their own 100-a-day limit.
- Resets at midnight Pacific time. `mcyt quota` or the `yt_quota_status` tool shows what is left.
- Need more? Request an increase in the Cloud console (YouTube API Services audit).
