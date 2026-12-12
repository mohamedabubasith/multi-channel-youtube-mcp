"""REST API: token check, named endpoints, /api/tools, uploads (file and URL), RFC 9457 errors, OpenAPI."""

from __future__ import annotations

import io
import shutil
import subprocess

import pytest
from starlette.testclient import TestClient

from mcyt.config import Settings, data_dir
from mcyt.errors import AccountError, QuotaError, YtError
from mcyt.media import fetch
from mcyt.server import build_server
from mcyt.web.api.errors import classify
from mcyt.web.serve import build_app
from tests.conftest import mine

TOKEN = "t" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture
def api():
    server = build_server(Settings(toolsets=("core", "analytics")))
    app = build_app(server, host="0.0.0.0", token=TOKEN, public_url="", mode="both")  # noqa: S104
    with TestClient(app) as c:
        yield c


@pytest.fixture
def clip(tmp_path):
    out = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=360x640:rate=10:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=2",
            "-shortest",
            "-pix_fmt",
            "yuv420p",
            str(out),
        ],
        check=True,
    )
    return out


def _problem(r, status, code):
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == code and body["status"] == status and body["request_id"] == r.headers["x-request-id"]
    assert body["type"].endswith("#" + code) and body["instance"] == r.request.url.path
    return body


def test_token_required(api):
    _problem(api.get("/api/channels"), 401, "unauthorized")
    _problem(api.get("/api/channels", headers={"Authorization": "Bearer wrong"}), 401, "unauthorized")
    assert api.get("/docs").status_code == 200 and api.get("/openapi.json").status_code == 200


def test_named_get_returns_envelope(api, channel):
    r = api.get("/api/channels", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["data"]["channels"][0]["alias"] == "main"
    assert body["meta"]["tool"] == "yt_accounts_list" and body["meta"]["request_id"] == r.headers["x-request-id"]


def test_generic_tool_call_and_list(api, channel, fake_api):
    names = [t["name"] for t in api.get("/api/tools", headers=AUTH).json()["data"]]
    assert "yt_video_upload" in names and "yt_analytics_report" in names and "yt_live_chat" not in names
    fake_api(
        mine(),
        {"items": [{"id": "v1", "snippet": {"title": "T"}, "status": {}, "contentDetails": {}, "statistics": {}}]},
    )
    r = api.post("/api/tools/yt_video_get", headers=AUTH, json={"channel": "main", "video_ids": ["v1"]})
    assert r.status_code == 200, r.text
    _problem(api.post("/api/tools/yt_nope", headers=AUTH, json={}), 404, "not_found")


def test_validation_and_bad_body(api, channel):
    body = _problem(
        api.post("/api/tools/yt_video_get", headers=AUTH, json={"channel": "main"}), 422, "validation_failed"
    )
    assert body["errors"][0]["field"] == "video_ids"
    _problem(api.get("/api/channels/main/videos?max_results=lots", headers=AUTH), 422, "validation_failed")
    _problem(
        api.post("/api/tools/yt_video_get", headers={**AUTH, "Content-Type": "application/json"}, content=b"{nope"),
        400,
        "invalid_input",
    )


def test_list_inputs_from_query_and_path(api, channel, fake_api):
    fake_api(mine(), {"items": []})
    r = api.get("/api/channels/main/videos/a1,b2", headers=AUTH)
    assert r.status_code in (200, 400), r.text
    assert "a1%2Cb2" in fake_api.requests[-1]["uri"] or "a1,b2" in fake_api.requests[-1]["uri"]


def test_video_url_must_be_public_https(api, channel):
    base = {
        "title": "T",
        "privacy": "private",
        "made_for_kids": False,
        "synthetic_media": False,
        "paid_product_placement": False,
    }
    b = _problem(
        api.post("/api/channels/main/uploads", headers=AUTH, json={**base, "video_url": "https://127.0.0.1/x.mp4"}),
        400,
        "invalid_input",
    )
    assert "non-public" in b["detail"]
    _problem(
        api.post("/api/channels/main/uploads", headers=AUTH, json={**base, "video_url": "http://example.com/x.mp4"}),
        400,
        "invalid_input",
    )
    _problem(api.post("/api/channels/main/uploads", headers=AUTH, json=base), 400, "invalid_input")


@needs_ffmpeg
def test_multipart_upload_reports_real_privacy_and_cleans_up(api, channel, clip, fake_api):
    fake_api(mine())
    fake_api.queue.append(({"status": "200", "location": "https://upload.example/session"}, ""))
    fake_api({"id": "NEWVID", "status": {"privacyStatus": "private"}})
    form = {
        "title": "First",
        "privacy": "public",
        "made_for_kids": "false",
        "synthetic_media": "true",
        "paid_product_placement": "false",
        "tags": ["a", "b"],
    }
    with clip.open("rb") as f:
        r = api.post(
            "/api/channels/main/uploads/file", headers=AUTH, data=form, files={"video": ("clip.mp4", f, "video/mp4")}
        )
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["video_id"] == "NEWVID" and d["privacy"] == "private"
    assert any("Asked for 'public'" in w for w in d["warnings"])
    assert any("altered or synthetic content label = True" in w for w in d["warnings"])  # the answer had no label
    assert list((data_dir() / "incoming").iterdir()) == []


@needs_ffmpeg
def test_video_url_upload_downloads_then_deletes(api, channel, clip, fake_api, monkeypatch):
    def fake_download(url, allowed):
        fetch.check_url("https://93.184.216.34/clip.mp4")  # a public address passes the guard
        p = fetch.incoming_dir() / "dl.mp4"
        shutil.copy(clip, p)
        return p

    monkeypatch.setattr(fetch, "download", fake_download)
    fake_api(mine())
    fake_api.queue.append(({"status": "200", "location": "https://upload.example/session"}, ""))
    fake_api({"id": "URLVID", "status": {"privacyStatus": "unlisted"}})
    r = api.post(
        "/api/channels/main/uploads",
        headers=AUTH,
        json={
            "video_url": "https://cdn.example/clip.mp4",
            "title": "From URL",
            "privacy": "unlisted",
            "made_for_kids": False,
            "synthetic_media": False,
            "paid_product_placement": False,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["video_id"] == "URLVID"
    assert not (fetch.incoming_dir() / "dl.mp4").exists()


def test_error_codes():
    assert classify(QuotaError("x")).code == "quota_exceeded"
    assert classify(AccountError("x")).code == "channel_login"
    assert classify(YtError("Upload refused: dup")).code == "upload_refused"
    e = classify(YtError("YouTube API error 404 (videoNotFound): gone Next step: check the id"))
    assert e.code == "not_found" and e.next_step == "check the id"
    assert classify(YtError("YouTube API error 400 (invalidValue): bad")).code == "youtube_rejected"
    assert classify(RuntimeError("boom")).code == "internal" and "boom" not in classify(RuntimeError("boom")).detail


def test_openapi_refs_resolve(api):
    doc = api.get("/openapi.json").json()
    assert doc["openapi"].startswith("3.1") and "/api/channels/{channel}/uploads" in doc["paths"]
    up = doc["paths"]["/api/channels/{channel}/uploads/file"]["post"]["requestBody"]["content"]
    form = up["multipart/form-data"]["schema"]
    if "$ref" in form:
        form = doc["components"]["schemas"][form["$ref"].split("/")[-1]]
    assert "video" in form["properties"] and "title" in form["properties"]
    schemas = doc["components"]["schemas"]

    def walk(node):
        if isinstance(node, dict):
            ref = node.get("$ref")
            if ref:
                assert ref.removeprefix("#/components/schemas/") in schemas, ref
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    assert len([p for p in doc["paths"] if p.startswith("/api/tools/")]) > 30


def test_serve_modes(monkeypatch, channel):
    from mcyt.web.serve import serve_mode

    app = build_app(build_server(Settings()), host="0.0.0.0", token=TOKEN, public_url="", mode="api")  # noqa: S104
    with TestClient(app) as c:
        assert c.get("/api/channels", headers=AUTH).status_code == 200
        assert c.post("/mcp", headers=AUTH, json={}).status_code == 404  # MCP is off in 'api' mode
        assert c.get("/healthz").json()["serve"] == "api"
    monkeypatch.setenv("MCYT_SERVE", "everything")
    with pytest.raises(SystemExit, match="MCYT_SERVE"):
        serve_mode()
    monkeypatch.setenv("MCYT_SERVE", "Both")
    assert serve_mode() == "both"


@needs_ffmpeg
def test_upload_with_translation_and_caption_file(channel, clip, fake_api):
    server = build_server(Settings(toolsets=("core", "captions")))
    app = build_app(server, host="0.0.0.0", token=TOKEN, public_url="", mode="both")  # noqa: S104
    fake_api(mine())
    fake_api.queue.append(({"status": "200", "location": "https://upload.example/session"}, ""))
    fake_api({"id": "TVID", "status": {"privacyStatus": "public"}})
    fake_api({"id": "CAP1"})
    form = {
        "title": "தமிழ்",
        "privacy": "public",
        "made_for_kids": "false",
        "synthetic_media": "false",
        "paid_product_placement": "false",
        "default_language": "ta",
        "translation_language": "en",
        "translation_title": "English title",
        "translation_description": "English text",
        "tags": "news, world,maps",
    }
    with TestClient(app) as api, clip.open("rb") as f:
        r = api.post("/api/channels/main/uploads/file", headers=AUTH, data=form, files={"video": ("c.mp4", f)})
        assert r.status_code == 200, r.text
        insert = next(q for q in fake_api.requests if "uploadType=resumable" in q["uri"])
        assert "localizations" in insert["uri"] and '"en": {"title": "English title"' in insert["body"]
        assert '"tags": ["news", "world", "maps"]' in insert["body"]
        bad = api.post(
            "/api/channels/main/videos/TVID/captions",
            headers=AUTH,
            data={"language": "en"},
            files={"caption": ("c.mp4", b"x")},
        )
        assert bad.status_code == 400
        r = api.post(
            "/api/channels/main/videos/TVID/captions",
            headers=AUTH,
            data={"language": "en"},
            files={"caption": ("c.srt", b"1\n00:00:00,000 --> 00:00:01,000\nHi\n")},
        )
        assert r.status_code == 200, r.text
        assert r.json()["data"]["caption_id"] == "CAP1"
    assert list((data_dir() / "incoming").iterdir()) == []


def test_upload_name_without_extension_uses_content_type():
    import asyncio

    from starlette.datastructures import Headers, UploadFile

    from mcyt.web.api import uploads

    up = UploadFile(io.BytesIO(b"x"), filename="data", headers=Headers({"content-type": "image/jpeg"}))
    path = asyncio.run(uploads.save(up, "thumbnail_path"))
    assert path.suffix == ".jpg"
    path.unlink()
