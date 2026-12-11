"""HTTP mode: the same server over Streamable HTTP (stateless, JSON responses) for n8n, GitHub Actions or a remote
client, protected by a bearer token. Also serves the WebSub callback and runs the hourly A/B tick."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import logging
import os
import threading
import time

from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from . import notify, websub

log = logging.getLogger(__name__)
LOOPBACK = ("127.0.0.1", "localhost", "::1")


def _loopback(host: str) -> bool:
    try:
        return host in LOOPBACK or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class BearerAuth:
    """ASGI wrapper: every path except /healthz and /websub needs `Authorization: Bearer <MCYT_HTTP_TOKEN>`."""

    def __init__(self, app, token: str) -> None:
        self.app, self.expected = app, f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope["path"] not in ("/healthz", "/websub"):
            got = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):
                await JSONResponse({"error": "missing or wrong bearer token"}, status_code=401,
                                   headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
                return
        await self.app(scope, receive, send)


def build_app(server: MCPServer, *, host: str, token: str, public_url: str, provider=None):
    @server.custom_route("/healthz", ["GET"])
    async def healthz(_: Request) -> Response:
        return JSONResponse({"ok": True})

    if public_url:
        @server.custom_route("/websub", ["GET", "POST"])
        async def websub_cb(req: Request) -> Response:
            if req.method == "GET":
                challenge = websub.verify_get(dict(req.query_params))
                return PlainTextResponse(challenge) if challenge is not None else Response(status_code=404)
            body = await req.body()
            if len(body) > websub.MAX_BODY or not websub.signed(body, req.headers.get("x-hub-signature", "")):
                return Response(status_code=202)  # the hub ignores the status; just drop it
            for v in websub.new_videos(body):
                await notify.send("video.published", v["channel"], f"Published: {v['title']}\n{v['url']}", v)
            return Response(status_code=204)

    if provider:  # the SDK checks tokens on /mcp (OAuth or the static token); /login approves new connectors
        from .connector import register_routes

        register_routes(server, provider)
    app = server.streamable_http_app(stateless_http=True, json_response=True, host=host)
    return BearerAuth(app, token) if token and not provider else app


def oauth_provider():
    """OAuth login for claude.ai-style connectors: on when MCYT_PUBLIC_URL (https) and MCYT_HTTP_TOKEN are set.
    The login password is MCYT_OAUTH_PASSWORD, or the HTTP token when that is unset."""
    url, token = os.environ.get("MCYT_PUBLIC_URL", ""), os.environ.get("MCYT_HTTP_TOKEN", "")
    if not (url.startswith("https://") and token) or os.environ.get("MCYT_OAUTH", "1") == "0":
        return None
    password = os.environ.get("MCYT_OAUTH_PASSWORD") or token
    if len(password) < 12:
        raise SystemExit("MCYT_OAUTH_PASSWORD is too short: use at least 12 characters.")
    from .connector import Provider

    return Provider(url, password, token)


def _background(public_url: str) -> None:
    """Hourly: rotate A/B tests. Every 4 days (and at start): renew WebSub subscriptions."""
    from .tools.abtest import tick

    last_sub = 0.0
    while True:
        if public_url and time.time() - last_sub > 4 * 24 * 3600:
            log.info("websub: %s", websub.subscribe_all(public_url.rstrip("/") + "/websub"))
            last_sub = time.time()
        try:
            for line in asyncio.run(tick()):
                log.info("ab tick: %s", line)
        except Exception:  # noqa: BLE001
            log.exception("ab tick failed")
        time.sleep(3600)


def serve(server: MCPServer, host: str, port: int, provider=None) -> None:
    import uvicorn

    token = os.environ.get("MCYT_HTTP_TOKEN", "")
    if not token and not _loopback(host):
        raise SystemExit(f"Refusing to listen on {host} without a token: set MCYT_HTTP_TOKEN (e.g. `openssl rand -hex 32`).")
    if token and len(token) < 24:
        raise SystemExit("MCYT_HTTP_TOKEN is too short: use at least 24 random characters.")
    public_url = os.environ.get("MCYT_PUBLIC_URL", "")
    app = build_app(server, host=host, token=token, public_url=public_url, provider=provider)
    threading.Thread(target=_background, args=(public_url,), daemon=True, name="mcyt-background").start()
    uvicorn.run(app, host=host, port=port, log_level="info")
