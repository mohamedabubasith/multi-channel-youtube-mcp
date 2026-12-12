# REST API

The HTTP server can also answer plain REST calls: JSON in, JSON out, one token header. It runs the same tool code as
the MCP endpoint, so inputs, checks, quota, duplicate blocking, previews and notices are identical.

## Turn it on

```bash
export MCYT_HTTP_TOKEN=$(openssl rand -hex 32)
export MCYT_SERVE=both          # mcp (default) | api | both
multi-channel-youtube-mcp --transport http --host 0.0.0.0 --port 8765 --toolsets all
```

| `MCYT_SERVE` | Serves |
|---|---|
| `mcp` (default) | `/mcp` for AI clients (and the claude.ai login when OAuth is on) |
| `api` | `/api/*`, `/docs`, `/openapi.json` only |
| `both` | everything |

`/healthz` is always on and needs no token. Only the toolsets the server loads (`--toolsets`, `MCYT_TOOLSETS`) and
its read-only mode apply to the API too.

Interactive docs with a "Try it out" button: `https://<host>/docs`. The OpenAPI 3.1 document: `/openapi.json`.

## Calling it

Every request sends `Authorization: Bearer <MCYT_HTTP_TOKEN>` (tokens from the claude.ai login also work).

```bash
H="Authorization: Bearer $MCYT_HTTP_TOKEN"
curl -H "$H" https://<host>/api/channels
curl -H "$H" "https://<host>/api/channels/main/videos?max_results=10&kind=short"
curl -H "$H" https://<host>/api/channels/main/videos/VIDEO_ID/status
```

### Uploading

From a URL (the server downloads it; https and public addresses only):

```bash
curl -H "$H" -H "Content-Type: application/json" https://<host>/api/channels/main/uploads -d '{
  "video_url": "https://example.com/clip.mp4", "title": "My Short", "privacy": "private",
  "made_for_kids": false, "synthetic_media": false, "paid_product_placement": false }'
```

A file from your computer (multipart form; lists repeat the field):

```bash
curl -H "$H" https://<host>/api/channels/main/uploads/file \
  -F video=@clip.mp4 -F title="My Short" -F privacy=private \
  -F made_for_kids=false -F synthetic_media=false -F paid_product_placement=false \
  -F tags=shorts -F tags=tips -F thumbnail=@cover.jpg
```

In n8n: the *HTTP Request* node, method POST, body *Form-Data*, a field of type *n8n Binary File* named `video`.
A large upload keeps the request open until YouTube accepts the file: raise the node's timeout.
The size cap for sent and downloaded files is `MCYT_MEDIA_MAX_MB` (default 2048).

A caption file (needs the `captions` toolset):

```bash
curl -H "$H" https://<host>/api/channels/main/videos/VIDEO_ID/captions \
  -F caption=@en.srt -F language=en -F name=English
```

### Every tool

`POST /api/tools/<tool_name>` with the tool's inputs as a JSON object runs any loaded tool;
`GET /api/tools` lists them. Inputs are the same as in [TOOLS.md](TOOLS.md).

## Responses

Success:

```json
{ "data": { "...": "the tool's result" },
  "meta": { "tool": "yt_videos_list", "request_id": "r_8f2c41a09b1e", "duration_ms": 412, "next_page_token": "" } }
```

Errors follow [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) (`application/problem+json`) with three extra fields:

```json
{ "type": "https://github.com/mohamedabubasith/multi-channel-youtube-mcp/blob/main/docs/REST.md#quota_exceeded",
  "title": "Quota exceeded", "status": 429,
  "detail": "YouTube API error 403 (quotaExceeded): The request cannot be completed because you have exceeded your quota.",
  "instance": "/api/channels/main/uploads", "code": "quota_exceeded",
  "next_step": "The Google Cloud project's daily YouTube quota is used up. It resets at midnight Pacific time.",
  "request_id": "r_91ab03c4d5e6", "errors": [] }
```

Every response carries an `X-Request-Id` header; the same id is in the server log.

## Error codes

| HTTP | `code` | Meaning |
|---|---|---|
| 400 | <a id="invalid_input"></a>`invalid_input` | A value the tool can't use, or a body that is not JSON |
| 400 | <a id="youtube_rejected"></a>`youtube_rejected` | YouTube refused the request; `detail` has its reason |
| 400 | <a id="upload_refused"></a>`upload_refused` | The pre-upload check blocked it (duplicate, limits, file) |
| 401 | <a id="unauthorized"></a>`unauthorized` | Missing or wrong bearer token |
| 403 | <a id="channel_login"></a>`channel_login` | The channel's Google login is missing, revoked or expired |
| 404 | <a id="not_found"></a>`not_found` | Unknown endpoint, tool, channel or video |
| 422 | <a id="validation_failed"></a>`validation_failed` | Inputs don't match the schema; `errors` lists each field |
| 429 | <a id="quota_exceeded"></a>`quota_exceeded` | The project's daily YouTube quota is used up |
| 500 | <a id="internal"></a>`internal` | A bug; report the `request_id` |
