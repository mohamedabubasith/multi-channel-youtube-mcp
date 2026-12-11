"""Shared test setup: a throwaway config/data dir, file token store, and a fake YouTube API (no network)."""

from __future__ import annotations

import json

import pytest
from googleapiclient.discovery import build
from googleapiclient.http import HttpMockSequence

from mcyt.auth import clients
from mcyt.auth.store import Account, add_account

CH = "UCtest000000000000000001"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MCYT_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("MCYT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MCYT_TOKEN_STORE", "file")
    for k in ("MCYT_TOOLSETS", "MCYT_READ_ONLY", "MCYT_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    clients._services.clear()
    clients._verified.clear()
    yield
    clients.service_factory = None


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def channel():
    add_account(Account(alias="main", channel_id=CH, title="Test Channel"), json.dumps({"token": "x"}))
    return "main"


@pytest.fixture
def fake_api():
    """Queue JSON responses (in call order); every request is served from the queue."""
    queue: list[tuple[dict, str]] = []
    requests: list[dict] = []

    class Recording(HttpMockSequence):
        def request(self, uri, method="GET", body=None, headers=None, *args, **kwargs):
            requests.append({"uri": uri, "method": method, "body": body})
            return super().request(uri, method, body, headers, *args, **kwargs)

    def respond(*bodies: dict, status: str = "200") -> None:
        for b in bodies:
            queue.append(({"status": status}, json.dumps(b)))

    def factory(acc, api, version):
        return build(api, version, http=Recording(queue), static_discovery=True)

    clients.service_factory = factory
    respond.queue = queue
    respond.requests = requests
    return respond


def mine(channel_id: str = CH) -> dict:
    """The response of the one-time channel check (channels.list mine=true, part=id)."""
    return {"items": [{"id": channel_id}]}
