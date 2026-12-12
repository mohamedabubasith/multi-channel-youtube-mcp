"""Per-channel Google API clients, the one place every YouTube call goes through.

``call()`` charges quota first, runs the request in a worker thread (the Google client is blocking), records writes
in the audit log, and turns Google errors into clear tool errors.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from typing import Any

import anyio
import google_auth_httplib2
import httplib2
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import HttpRequest

from ..config import Limits
from ..errors import AccountError, YtError, from_http_error
from ..safety import audit, quota
from .oauth import project_id
from .store import Account, load_token, resolve, save_token

VERSIONS = {"youtube": "v3", "youtubeAnalytics": "v2", "youtubereporting": "v1"}

_lock = threading.Lock()
_services: dict[tuple[str, str], Any] = {}
_verified: set[str] = set()

# Tests replace this to inject services built on HttpMockSequence.
service_factory: Callable[[Account, str, str], Any] | None = None


def _credentials(acc: Account) -> Credentials:
    raw = load_token(acc.alias)
    if not raw:
        raise AccountError(f"No saved login for '{acc.alias}'. Run `mcyt auth add {acc.alias}`.")
    creds = Credentials.from_authorized_user_info(json.loads(raw))
    if not creds.valid:
        try:
            creds.refresh(Request())
        except RefreshError as e:
            raise from_http_error(e, acc.alias) from e
        save_token(acc.alias, creds.to_json())
    return creds


def service(acc: Account, api: str = "youtube", version: str = "v3") -> Any:
    if service_factory is not None:
        return service_factory(acc, api, version)
    key = (acc.alias, api)
    with _lock:
        svc = _services.get(key)
        if svc is None:
            creds = _credentials(acc)

            def fresh() -> google_auth_httplib2.AuthorizedHttp:
                h = httplib2.Http(timeout=120)
                # Resumable uploads answer each chunk with 308 "Resume Incomplete" and no Location header.
                # httplib2 would treat that as a redirect and fail; googleapiclient's build_http() drops 308 too.
                h.redirect_codes = h.redirect_codes - {308}
                return google_auth_httplib2.AuthorizedHttp(creds, http=h)

            # httplib2 is not thread-safe: give every request its own connection (Google's documented pattern),
            # so calls running at the same time in worker threads never share a socket.
            svc = build(
                api,
                version,
                http=fresh(),
                requestBuilder=lambda _http, *a, **kw: HttpRequest(fresh(), *a, **kw),
                cache_discovery=False,
            )
            _services[key] = svc
        return svc


def forget(alias: str) -> None:
    with _lock:
        for k in [k for k in _services if k[0] == alias]:
            del _services[k]
        _verified.discard(alias)


def project() -> str:
    return "test-project" if service_factory is not None else project_id()


async def prepare(
    channel: str, method: str, limits: Limits, *, api: str = "youtube", n: int = 1
) -> tuple[Account, Any, int]:
    """Resolve the channel, charge quota for ``n`` calls of ``method``, check the login once. Returns
    (account, service, units charged). Use this when one action needs several thread hops (uploads)."""
    acc = resolve(channel)
    units = quota.charge(project(), method, limits, n=n) if api == "youtube" else 0
    if acc.alias not in _verified:  # every API: make sure the login still belongs to this channel
        await _verify_channel(acc, limits)
    return acc, service(acc, api, VERSIONS[api]), units


async def call(
    channel: str,
    method: str,
    make_request: Callable[[Any], Any],
    limits: Limits,
    *,
    api: str = "youtube",
    write: bool = False,
    target: str = "",
    n: int = 1,
) -> dict:
    """Run one API request for ``channel``. ``make_request(service)`` returns the request object."""
    acc, svc, units = await prepare(channel, method, limits, api=api, n=n)
    try:
        result = await anyio.to_thread.run_sync(lambda: make_request(svc).execute())
    except HttpError as e:
        err = from_http_error(e, acc.alias)
        if write:
            audit.record(acc.alias, method, target=target, units=units, ok=False, detail=str(err))
        raise err from e
    except YtError:
        raise
    if write:
        audit.record(acc.alias, method, target=target, units=units, ok=True)
    return result or {}


async def _verify_channel(acc: Account, limits: Limits) -> None:
    """Make sure the saved token still belongs to the channel this alias points at (1 unit, once per process)."""
    quota.charge(project(), "channels.list", limits)

    def run() -> dict:
        return service(acc).channels().list(part="id", mine=True).execute()

    try:
        items = (await anyio.to_thread.run_sync(run)).get("items", [])
    except HttpError as e:
        raise from_http_error(e, acc.alias) from e
    if not items or items[0]["id"] != acc.channel_id:
        raise AccountError(
            f"The saved login for '{acc.alias}' no longer points at channel {acc.channel_id}. "
            f"Run `mcyt auth add {acc.alias}` and pick the right channel."
        )
    _verified.add(acc.alias)
