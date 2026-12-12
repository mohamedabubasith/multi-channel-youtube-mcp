import shutil
import subprocess

import pytest

from mcyt.errors import YtError
from mcyt.media.probe import VIDEO_EXT, frame_hashes, frames_match, probe, safe_path, sha256
from mcyt.safety.guards import check_upload, record_upload

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def _make(path, size="360x640", extra=()):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size={size}:rate=10:duration=4",
            *extra,
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )
    return path


@needs_ffmpeg
def test_reencoded_copy_matches_frames(tmp_path):
    a = _make(tmp_path / "a.mp4")
    b = _make(tmp_path / "b.mp4", size="720x1280", extra=("-crf", "35"))
    fa, fb = frame_hashes(a, probe(a).duration_s), frame_hashes(b, probe(b).duration_s)
    assert len(fa) == 8 and sha256(a) != sha256(b)
    assert frames_match(fa, fb) >= 0.75


def test_guard_blocks_same_file_and_daily_cap(tmp_path, monkeypatch):
    record_upload("main", "V1", "Title one", "abc", [], 10)
    r = check_upload("second", "Different", "abc", [])
    assert not r.ok and any("exact same file" in m for m in r.blocked)
    assert check_upload("second", "Different", "abc", [], allow_duplicate=True).ok
    cfg = tmp_path / "cfg"
    cfg.mkdir(exist_ok=True)
    (cfg / "config.toml").write_text("[policy]\ndaily_uploads = 1\n")
    monkeypatch.setenv("MCYT_CONFIG_DIR", str(cfg))
    r = check_upload("main", "Another", "zzz", [])
    assert not r.ok and "limit 1" in r.blocked[0]


def test_similar_title_warns():
    record_upload("main", "V1", "Why the sky is blue", "h1", [], 10)
    r = check_upload("main", "Why the sky is blue!", "h2", [])
    assert r.ok and r.warnings


def test_safe_path(tmp_path, monkeypatch):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x")
    assert safe_path(str(f), VIDEO_EXT, "Video") == f.resolve()
    with pytest.raises(YtError):
        safe_path(str(tmp_path / "missing.mp4"), VIDEO_EXT, "Video")
    (tmp_path / "secret.txt").write_text("x")
    with pytest.raises(YtError):
        safe_path(str(tmp_path / "secret.txt"), VIDEO_EXT, "Video")
    monkeypatch.setenv("MCYT_MEDIA_DIRS", str(tmp_path / "elsewhere"))
    with pytest.raises(YtError, match="outside"):
        safe_path(str(f), VIDEO_EXT, "Video")
