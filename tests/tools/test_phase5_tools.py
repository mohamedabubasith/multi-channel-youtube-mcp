"""Phase 5: local media tools (need ffmpeg) and the generated tool reference."""

import shutil
import subprocess
from pathlib import Path

import pytest
from mcp.client import Client

from mcyt.cli import tools_markdown
from mcyt.config import Settings, parse_toolsets
from mcyt.server import build_server

pytestmark = pytest.mark.anyio
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture
def quiet_clip(tmp_path):
    out = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=360x640:rate=10:duration=4",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=4",
            "-af",
            "volume=-20dB",
            "-shortest",
            "-pix_fmt",
            "yuv420p",
            str(out),
        ],
        check=True,
    )
    return out


def _server():
    return build_server(Settings(toolsets=parse_toolsets("media")))


@needs_ffmpeg
async def test_probe_thumbnail_and_loudness_fix(quiet_clip):
    async with Client(_server()) as c:
        info = (await c.call_tool("yt_media_probe", {"file_path": str(quiet_clip)})).structured_content
        thumb = (
            await c.call_tool("yt_media_thumbnail", {"file_path": str(quiet_clip), "aspect": "16:9"})
        ).structured_content
        again = await c.call_tool("yt_media_thumbnail", {"file_path": str(quiet_clip)})
        loud = (await c.call_tool("yt_media_loudness", {"file_path": str(quiet_clip), "fix": True})).structured_content
        fixed = (await c.call_tool("yt_media_loudness", {"file_path": loud["fixed_file"]})).structured_content
    assert info["short_eligible"] and info["height"] == 640
    assert Path(thumb["image_path"]).name == "clip.thumb.jpg" and Path(thumb["image_path"]).stat().st_size > 0
    assert again.is_error and "overwrite" in again.content[0].text  # never replaces a file silently
    assert "too quiet" in loud["verdict"] and abs(fixed["integrated_lufs"] + 14) <= 1


async def test_tools_reference_is_up_to_date():
    doc = Path(__file__).parents[2] / "docs" / "TOOLS.md"
    assert doc.read_text() == await tools_markdown(), "Run: uv run mcyt tools --markdown > docs/TOOLS.md"
