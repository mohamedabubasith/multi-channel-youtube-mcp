"""HTTP mode: MCP over Streamable HTTP (stateless, JSON responses) and/or the REST API, chosen with MCYT_SERVE,
protected by a bearer token. Also serves the WebSub callback and runs the hourly A/B tick."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import logging
import os
import threading
import time

from fastapi import FastAPI
from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from .. import notify
from . import websub
from .api.app import create_api

log = logging.getLogger(__name__)
LOOPBACK = ("127.0.0.1", "localhost", "::1")
MODES = ("mcp", "api", "both")


def _loopback(host: str) -> bool:
    try:
        return host in LOOPBACK or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class BearerAuth:
    """ASGI wrapper for the MCP app when there is no OAuth: every request needs `Authorization: Bearer <token>`."""

    def __init__(self, app, token: str) -> None:
        self.app, self.expected = app, f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            got = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):
                await JSONResponse(
                    {"error": "missing or wrong bearer token"}, status_code=401, headers={"WWW-Authenticate": "Bearer"}
                )(scope, receive, send)
                return
        await self.app(scope, receive, send)


def serve_mode() -> str:
    """MCYT_SERVE: `mcp` (default) serves /mcp for AI clients, `api` the REST API, `both` serves both."""
    mode = os.environ.get("MCYT_SERVE", "mcp").strip().lower()
    if mode not in MODES:
        raise SystemExit(f"MCYT_SERVE must be one of {', '.join(MODES)}; got '{mode}'.")
    return mode


def build_app(server: MCPServer, *, host: str, token: str, public_url: str, provider=None, mode: str = "mcp"):
    """One ASGI app: FastAPI at the root (/healthz, /websub, and the REST API when enabled), with the MCP app
    (/mcp, and the claude.ai login when OAuth is on) mounted underneath when enabled."""
    if mode in ("api", "both"):
        app = create_api(server, token=token, provider=provider, public_url=public_url)
    else:
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict:
        return {"ok": True, "serve": mode}

    if public_url:

        @app.api_route("/websub", methods=["GET", "POST"], include_in_schema=False)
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

    if mode in ("mcp", "both"):
        if provider:  # the SDK checks tokens on /mcp (OAuth or the static token); /login approves new connectors
            from .oauth import register_routes

            register_routes(server, provider)
        mcp_app = server.streamable_http_app(stateless_http=True, json_response=True, host=host)
        app.router.lifespan_context = lambda _: mcp_app.router.lifespan_context(mcp_app)
        app.mount("/", BearerAuth(mcp_app, token) if token and not provider else mcp_app)
    return app


def oauth_provider():
    """OAuth login for claude.ai-style connectors: on when MCYT_PUBLIC_URL (https) and MCYT_HTTP_TOKEN are set.
    The login password is MCYT_OAUTH_PASSWORD, or the HTTP token when that is unset."""
    url, token = os.environ.get("MCYT_PUBLIC_URL", ""), os.environ.get("MCYT_HTTP_TOKEN", "")
    if not (url.startswith("https://") and token) or os.environ.get("MCYT_OAUTH", "1") == "0":
        return None
    password = os.environ.get("MCYT_OAUTH_PASSWORD") or token
    if len(password) < 12:
        raise SystemExit("MCYT_OAUTH_PASSWORD is too short: use at least 12 characters.")
    from .oauth import Provider

    return Provider(url, password, token)


def _background(public_url: str) -> None:
    """Hourly: rotate A/B tests. Every 4 days (and at start): renew WebSub subscriptions."""
    from ..tools.abtest import tick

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
        raise SystemExit(
            f"Refusing to listen on {host} without a token: set MCYT_HTTP_TOKEN (e.g. `openssl rand -hex 32`)."
        )
    if token and len(token) < 24:
        raise SystemExit("MCYT_HTTP_TOKEN is too short: use at least 24 random characters.")
    public_url = os.environ.get("MCYT_PUBLIC_URL", "")
    mode = serve_mode()
    # Timestamped app logs (upload steps, errors) next to uvicorn's access lines in the container log.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
    app = build_app(server, host=host, token=token, public_url=public_url, provider=provider, mode=mode)
    log.info("serving: %s", mode)
    threading.Thread(target=_background, args=(public_url,), daemon=True, name="mcyt-background").start()
    uvicorn.run(app, host=host, port=port, log_level="info")
