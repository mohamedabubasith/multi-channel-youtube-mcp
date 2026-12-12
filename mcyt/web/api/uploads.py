"""Files sent in a multipart request: saved to the incoming folder with a size cap, deleted after the call."""

from __future__ import annotations

import mimetypes
import secrets
from pathlib import Path

from starlette.datastructures import UploadFile

from ...media.fetch import incoming_dir, max_bytes
from ...media.probe import CAPTION_EXT, IMAGE_EXT, VIDEO_EXT
from .errors import ApiError

CHUNK = 1024 * 1024
ALLOWED = {"file_path": VIDEO_EXT, "thumbnail_path": IMAGE_EXT, "image_path": IMAGE_EXT}
BY_FIELD = {"caption": CAPTION_EXT}  # form field name wins over the tool input (captions also go to file_path)


async def save(upload: UploadFile, tool_input: str, field: str = "") -> Path:
    allowed = BY_FIELD.get(field) or ALLOWED.get(tool_input, VIDEO_EXT | IMAGE_EXT)
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in allowed:  # n8n binaries can lack an extension: fall back to the content type
        ext = {".jpe": ".jpg", ".jpeg": ".jpg"}.get(g := mimetypes.guess_extension(upload.content_type or "") or "", g)
    if ext not in allowed:
        raise ApiError("invalid_input", f"'{upload.filename}' must be one of {', '.join(sorted(allowed))}.")
    path = incoming_dir() / f"{secrets.token_hex(8)}{ext}"
    limit, got = max_bytes(), 0
    try:
        with path.open("wb") as out:
            while chunk := await upload.read(CHUNK):
                got += len(chunk)
                if got > limit:
                    raise ApiError(
                        "invalid_input",
                        f"The file passed the {limit // 1024**2} MB limit.",
                        "Raise MCYT_MEDIA_MAX_MB on the server, or send a smaller file.",
                    )
                out.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path
