"""Reading and writing the user's own text files.

Two features touch real files on disk: a scratch can be backed by a file (Sijil
keeps only the path, the text stays in the file), and the Library imports
files and folders. Both need the same care, so it lives here once:

- The encoding is detected, remembered and written back the same way. A log
  saved by Notepad as UTF-16, or a Windows-1256 file of Arabic, must not come
  back from an edit as something else.
- Line endings likewise. Sijil holds `\n` only (`db.clean_text`); a file that
  had CRLF gets CRLF back.
- Binary files and runaway sizes are refused with a sentence, not a stack
  trace.
"""

from __future__ import annotations

import locale
import os
from pathlib import Path
from typing import Any

# Past this a file is not something to type into. CodeMirror copes with far
# more, but a 200 MB log pasted into SQLite on every keystroke would not.
MAX_BYTES = 20 * 1024 * 1024

# What a folder import picks up. Anything else in the folder - images, builds,
# the odd .exe - is skipped rather than read as mojibake.
TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".log", ".text", ".rst", ".csv", ".tsv", ".json",
    ".yaml", ".yml", ".ini", ".cfg", ".conf", ".toml", ".xml", ".sql", ".sh",
    ".bat", ".ps1", ".py", ".js", ".ts", ".kt", ".java", ".dart", ".env.example",
}
SKIP_DIRS = {"__pycache__", "node_modules", ".git", ".venv", "venv", "build", "dist"}


class FileProblem(ValueError):
    """A file Sijil cannot use, with the reason written for the user."""


def _ansi() -> str:
    # The Windows "ANSI" code page: cp1252 on an English machine, cp1256 on
    # an Arabic one. Old Notepad files are in whichever this machine uses.
    return locale.getpreferredencoding(False) or "cp1252"


def decode(raw: bytes) -> tuple[str, str]:
    """Bytes to text, and the encoding that worked."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace"), "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace"), "utf-16"
    if b"\x00" in raw[:8192]:
        raise FileProblem("That looks like a binary file, not text.")
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    ansi = _ansi()
    try:
        return raw.decode(ansi), ansi
    except (UnicodeDecodeError, LookupError):
        return raw.decode("utf-8", "replace"), "utf-8"


def read(path: str | Path) -> dict[str, Any]:
    """A text file as Sijil holds text: `\n` only, plus how to write it back."""
    target = Path(path)
    try:
        stat = target.stat()
    except OSError:
        raise FileProblem(f"{target.name} is no longer there.") from None
    if not target.is_file():
        raise FileProblem(f"{target.name} is not a file.")
    if stat.st_size > MAX_BYTES:
        raise FileProblem(f"{target.name} is {stat.st_size // (1024 * 1024)} MB - "
                          f"too large to open here (the limit is {MAX_BYTES // (1024 * 1024)} MB).")
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise FileProblem(f"{target.name} could not be read: {exc.strerror or exc}") from None
    text, encoding = decode(raw)
    eol = "\r\n" if "\r\n" in text else "\n"
    return {
        "text": text.replace("\r\n", "\n").replace("\r", "\n"),
        "encoding": encoding,
        "eol": eol,
        "mtime": stat.st_mtime,
        "size": stat.st_size,
        "path": str(target),
        "name": target.name,
    }


def write(path: str | Path, text: str, encoding: str = "utf-8", eol: str = "") -> dict[str, Any]:
    """Write `text` (held with `\n`) back in the file's own encoding and line
    endings. A new file gets UTF-8 and the platform's line ending."""
    target = Path(path)
    eol = eol or ("\r\n" if os.name == "nt" else "\n")
    data = text.replace("\r\n", "\n").replace("\n", eol)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # newline="" - the line endings are already the ones we want.
        with target.open("w", encoding=encoding, errors="strict", newline="") as fh:
            fh.write(data)
    except UnicodeEncodeError:
        # A character the file's old code page has no room for: saving as
        # UTF-8 keeps it, where the alternative is losing it silently.
        with target.open("w", encoding="utf-8", newline="") as fh:
            fh.write(data)
        encoding = "utf-8"
    except OSError as exc:
        raise FileProblem(f"{target.name} could not be saved: {exc.strerror or exc}") from None
    stat = target.stat()
    return {"mtime": stat.st_mtime, "size": stat.st_size, "encoding": encoding, "eol": eol}


def is_text_name(name: str) -> bool:
    low = name.lower()
    return any(low.endswith(s) for s in TEXT_SUFFIXES)


def walk(root: str | Path, limit: int = 2000) -> list[Path]:
    """The text files under a folder, in a stable order, hidden things skipped."""
    base = Path(root)
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames, key=str.lower):
            if not name.startswith(".") and is_text_name(name):
                found.append(Path(dirpath) / name)
                if len(found) >= limit:
                    return found
    return found
