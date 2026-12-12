"""Images on disk: the Media tab's store, its thumbnails and the screenshot inbox.

An image is kept once, named by the SHA-256 of its bytes, in `media/` beside
the database. The `media` table holds what the user said about it and where it
belongs; two rows (two projects) can share one file. Text stays in SQLite,
pictures do not: a launch backup of a notebook full of screenshots would copy
every one of them, every launch.

Deleting a row never deletes a file straight away. `prune()` moves a file no
row points at into `media/trash/`, and only a file that has sat there for a
month is removed - so restoring last week's backup still finds its pictures.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import os
import shutil
import time
from pathlib import Path
from typing import Any, Optional

from .config import MEDIA_DIR

THUMB_DIR = MEDIA_DIR / "thumbs"
TRASH_DIR = MEDIA_DIR / "trash"
THUMB_EDGE = 720
TRASH_DAYS = 30
SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
# What Pillow calls a format -> the suffix the file is stored under. BMP and
# anything else is re-encoded as PNG: the webview shows it, Claude reads it.
_KEEP = {"PNG": ".png", "JPEG": ".jpg", "GIF": ".gif", "WEBP": ".webp"}
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


class MediaProblem(ValueError):
    """Something the user can fix, worded for them."""


def _dirs() -> None:
    for folder in (MEDIA_DIR, THUMB_DIR, TRASH_DIR):
        folder.mkdir(parents=True, exist_ok=True)


def store(data: bytes) -> dict[str, Any]:
    """Keep these bytes as an image and say what they are.

    Returns `{sha, ext, width, height, bytes}`. Storing the same picture twice
    is free: the name is its hash, and a file already there is left alone.
    """
    from PIL import Image, UnidentifiedImageError

    if not data:
        raise MediaProblem("That is not an image.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            fmt = (image.format or "").upper()
            if fmt not in _KEEP:
                out = io.BytesIO()
                image.convert("RGBA" if "A" in image.getbands() else "RGB").save(out, "PNG")
                data, fmt = out.getvalue(), "PNG"
    except (UnidentifiedImageError, OSError) as exc:
        raise MediaProblem("That is not an image Sijil can read.") from exc
    ext = _KEEP[fmt]
    sha = hashlib.sha256(data).hexdigest()
    _dirs()
    target = MEDIA_DIR / f"{sha}{ext}"
    if not target.is_file():
        binned = TRASH_DIR / target.name
        if binned.is_file():
            shutil.move(str(binned), str(target))
        else:
            tmp = target.with_suffix(ext + ".part")
            tmp.write_bytes(data)
            os.replace(tmp, target)
    return {"sha": sha, "ext": ext, "width": width, "height": height, "bytes": len(data)}


def store_base64(text: str) -> dict[str, Any]:
    """An image sent as base64, with or without a `data:` prefix."""
    if "," in text[:80] and text.startswith("data:"):
        text = text.split(",", 1)[1]
    try:
        return store(base64.b64decode(text, validate=False))
    except (binascii.Error, ValueError) as exc:
        if isinstance(exc, MediaProblem):
            raise
        raise MediaProblem("That is not an image.") from exc


def store_file(path: str) -> dict[str, Any]:
    source = Path(path)
    if not source.is_file():
        raise MediaProblem(f"{source.name} is no longer there.")
    if source.suffix.lower() not in SUFFIXES:
        raise MediaProblem(f"{source.name} is not an image.")
    return store(source.read_bytes())


def file_for(sha: str, ext: str) -> Optional[Path]:
    """The stored file - brought back from the trash if a restore needs it."""
    target = MEDIA_DIR / f"{sha}{ext}"
    if target.is_file():
        return target
    binned = TRASH_DIR / target.name
    if binned.is_file():
        _dirs()
        shutil.move(str(binned), str(target))
        return target
    return None


def thumb_for(sha: str, ext: str) -> Optional[Path]:
    """A small WebP for the grid, made the first time it is asked for.

    A 4K screenshot decodes in a tenth of a second; a grid of a hundred of
    them, at full size, is what made the first draft stutter.
    """
    thumb = THUMB_DIR / f"{sha}.webp"
    if thumb.is_file():
        return thumb
    source = file_for(sha, ext)
    if source is None:
        return None
    from PIL import Image

    try:
        with Image.open(source) as image:
            image.seek(0)
            image.thumbnail((THUMB_EDGE, THUMB_EDGE))
            _dirs()
            tmp = thumb.with_suffix(".part")
            image.convert("RGBA" if "A" in image.getbands() else "RGB").save(
                tmp, "WEBP", quality=82, method=4)
            os.replace(tmp, thumb)
    except OSError:
        return source
    return thumb


def prune(referenced: set[str]) -> dict[str, int]:
    """Move files no row points at into the trash; empty the trash of old ones.

    Runs at launch, before anything can be filed, so a file written a moment
    ago by a sync that has not inserted its row yet is never caught.
    """
    if not MEDIA_DIR.is_dir():
        return {"binned": 0, "removed": 0}
    _dirs()
    binned = removed = 0
    for path in MEDIA_DIR.iterdir():
        if not path.is_file():
            continue
        if path.suffix == ".part" or path.stem not in referenced:
            target = TRASH_DIR / path.name
            shutil.move(str(path), str(target))
            # The month in the trash counts from now. A move keeps the file's
            # own date, and a picture stored long ago would be binned and
            # deleted at the same launch.
            os.utime(target)
            binned += 1
    for thumb in THUMB_DIR.iterdir():
        if thumb.stem not in referenced:
            thumb.unlink(missing_ok=True)
    cutoff = time.time() - TRASH_DAYS * 86400
    for path in TRASH_DIR.iterdir():
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return {"binned": binned, "removed": removed}


# ── the screenshot inbox ────────────────────────────────────────────────────
def screenshots_dir(setting: str = "") -> Optional[Path]:
    """Where Windows saves a Win+Shift+S or PrtScn capture.

    The Snipping Tool writes to Pictures\\Screenshots; with OneDrive backing up
    Pictures, that folder moves under OneDrive. A setting overrides both.
    """
    candidates = [Path(setting).expanduser()] if setting.strip() else []
    home = Path.home()
    candidates += [home / "Pictures" / "Screenshots",
                   home / "OneDrive" / "Pictures" / "Screenshots"]
    for env in ("OneDrive", "OneDriveConsumer"):
        if os.environ.get(env):
            candidates.append(Path(os.environ[env]) / "Pictures" / "Screenshots")
    return next((c for c in candidates if c.is_dir()), None)


def recent_screenshots(folder: Path, since: float, limit: int = 60) -> list[dict[str, Any]]:
    """The newest images in the folder, newer than `since`, newest first."""
    found = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return []
    for entry in entries:
        if not entry.is_file() or Path(entry.name).suffix.lower() not in SUFFIXES:
            continue
        try:
            stat = entry.stat()
        except OSError:
            continue
        if stat.st_mtime <= since:
            continue
        found.append({"path": entry.path, "name": entry.name,
                      "at": stat.st_mtime, "bytes": stat.st_size})
    found.sort(key=lambda f: -f["at"])
    return found[:limit]


_SHA_CACHE: dict[tuple[str, float, int], str] = {}


def file_sha(entry: dict[str, Any]) -> str:
    """A screenshot's hash, so one already filed by dragging it in (or in any
    other way that kept the bytes) leaves the inbox. Cached per file version:
    the inbox is asked for every time the tab opens."""
    key = (entry["path"], entry["at"], entry["bytes"])
    if key not in _SHA_CACHE:
        try:
            _SHA_CACHE[key] = hashlib.sha256(Path(entry["path"]).read_bytes()).hexdigest()
        except OSError:
            return ""
    return _SHA_CACHE[key]


def grab_clipboard() -> Optional[bytes]:
    """The image on the clipboard as PNG bytes, or a copied image file's bytes.

    Read here rather than in the page for the same reason as text: WebView2
    would ask for clipboard permission on every launch.
    """
    try:
        from PIL import Image, ImageGrab

        got = ImageGrab.grabclipboard()
    except Exception:  # noqa: BLE001 - an odd clipboard format is just "nothing"
        return None
    if isinstance(got, Image.Image):
        out = io.BytesIO()
        got.save(out, "PNG")
        return out.getvalue()
    if isinstance(got, list):
        for name in got:
            path = Path(str(name))
            if path.is_file() and path.suffix.lower() in SUFFIXES:
                return path.read_bytes()
    return None
