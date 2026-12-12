"""Claude Code's session scratchpads: files worth keeping before Windows clears them.

Claude Code gives every session a scratchpad,
`%TEMP%\\claude\\<project folder>\\<session id>\\scratchpad`, and `%TEMP%` is
emptied in time. `<project folder>` was once the same mangled working directory
as the session log's folder under `~/.claude/projects`, which `session_links`
maps to a Sijil project; then a hash of it (`ccf0c526519903a8`), which
nothing says how to read. So its sessions say whose it is: a session's log, or
what the notebook filed of it, sits under the Claude folder (`_claude_folder`).

Since Claude Code 2.1.33x (December 2026) a scratchpad is
`%TEMP%\\claude\\s\\<12 digits>\\scratchpad`, one folder for every session of
every project: the digits are the session id's SHA-256 (lower-cased; the first
eight bytes, big-endian, mod 10^12), read off Claude Code's own code
(`pad_number`). Sijil turns them back into a session id by hashing the ids it
knows (`session_of`), and from there finds the Claude folder as above. Both
layouts have the scratchpad at the same depth, so every path rule holds for
both; `session` is always the session id, never the digits.

The top of a scratchpad is what is *offered*: what Claude wrote for the user
(a report, a script, a screenshot, a spreadsheet) sits there, and only those
count as new, are skipped, kept all at once or kept automatically. Below it
Claude clones repositories, unpacks APKs and installs packages - tens of
thousands of files on a real machine - so the folders are *browsed*, never
walked up front: `children()` reads one folder when the user opens it, and
`tally()` counts a scratchpad in the background, capped. Any file at any
depth can be read, opened or kept; so can a folder, all of it.

Nothing here writes to a scratchpad. Keeping a file copies it, as it is, into
the data folder's `scratchpad` folder (keeping its place in the scratchpad) -
the Scratchpad tab then shows that copy once the original is gone. Keeping a
folder, or a whole session, copies everything in it, every level
(`keep_tree`), and is one row: the files below it are kept through it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from . import textfile
from .config import PAD_DIR
from .media import SUFFIXES as IMAGE_SUFFIXES
from .sessions import projects_dir

_SKIP_NAMES = {"desktop.ini", "thumbs.db"}
# Code Claude writes that the Library's import list leaves out - read here,
# coloured by the reader (`editor/languages.ts`), not imported there.
_MORE_TEXT = {".mjs", ".cjs", ".jsx", ".tsx", ".css", ".scss", ".html", ".htm", ".svg",
              ".jsonl", ".go", ".c", ".h", ".cpp", ".hpp", ".cc", ".cs", ".rs", ".rb",
              ".php", ".lua", ".psm1", ".psd1", ".cmd", ".diff", ".patch", ".properties",
              ".gradle", ".kts", ".swift", ".vue", ".graphql", ".gql", ".dockerfile", ".env"}
# Text files known by their whole name - `Path(".env").suffix` is empty.
_TEXT_NAMES = {".env", "dockerfile", "makefile", ".gitignore", ".editorconfig", "procfile"}

# A folder opened in the list shows this many entries, then "+N more".
PAGE = 300
# A folder's own count stops here: node_modules does not need an exact one.
COUNT_CAP = 1000
# What `tally()` reads of one scratchpad before it says "10,000+".
TALLY_CAP = 10_000
TALLY_SECONDS = 2.0


def root() -> Path:
    override = os.environ.get("SIJIL_PAD_DIR")
    return Path(override) if override else Path(tempfile.gettempdir()) / "claude"


def _kind(name: str, is_dir: bool, size: int) -> str:
    if is_dir:
        return "dir"
    suffix = os.path.splitext(name)[1].lower()
    if suffix in IMAGE_SUFFIXES:
        return "image"
    if ((textfile.is_text_name(name) or suffix in _MORE_TEXT or name.lower() in _TEXT_NAMES)
            and size <= textfile.MAX_BYTES):
        return "text"
    return "file"


def kind_of(path: Path, size: int = 0) -> str:
    """`image`, `text` (read in the reader - no bigger than the editor takes),
    `dir`, or `file`: anything else, opened in its own app."""
    return _kind(path.name, path.is_dir(), size)


def _count(path: str, cap: int = COUNT_CAP) -> int:
    """How many things a folder holds, one level down only - stopping at `cap`."""
    n = 0
    try:
        with os.scandir(path) as entries:
            for _ in entries:
                n += 1
                if n >= cap:
                    break
    except OSError:
        return 0
    return n


def _is_link(entry: os.DirEntry) -> bool:
    """A symlink or a junction - shown, but never walked into by `tally()`:
    it can lead out of the scratchpad, or round in a circle."""
    try:
        return entry.is_symlink() or bool(getattr(entry, "is_junction", lambda: False)())
    except OSError:
        return True


# A hashed folder under `root()` -> its Claude folder: one working directory
# each, for good, so once known it is not looked for again.
_HASHED: dict[str, str] = {}

# The folder under `root()` that holds one numbered scratchpad per session
# (Claude Code's `s`, since 2.1.33x), and what a number there looks like.
SHORT = "s"
_NUMBER = re.compile(r"^\d{12}$")
# Number -> session id, for every session id seen; numbers that matched none
# yet, and when the ids were last looked for again.
_NUMBERS: dict[str, str] = {}
_UNKNOWN: set[str] = set()
_LOOKED = 0.0
_LOOK_EVERY = 30.0


def pad_number(session_id: str) -> str:
    """The folder Claude Code names a session's scratchpad after under `s`."""
    digest = hashlib.sha256(session_id.lower().encode("utf-8")).digest()
    return str(int.from_bytes(digest[:8], "big") % 10**12).zfill(12)


def is_short(top: str, name: str) -> bool:
    return top.lower() == SHORT and bool(_NUMBER.match(name))


# Session id -> the Claude folder its log is in, read off `~/.claude/projects`
# at most every `_LOOK_EVERY` seconds: a lookup per session cost a `stat`
# of every linked folder - hundreds of thousands for one listing (3.14).
_LOGS: dict[str, str] = {}
_LOGS_AT = -_LOOK_EVERY


def _log_folders() -> dict[str, str]:
    global _LOGS, _LOGS_AT
    if time.monotonic() - _LOGS_AT < _LOOK_EVERY:
        return _LOGS
    found: dict[str, str] = {}
    try:
        for folder in os.scandir(projects_dir()):
            if folder.is_dir():
                with os.scandir(folder.path) as entries:
                    found.update((e.name[:-6], folder.name) for e in entries if e.name.endswith(".jsonl"))
    except OSError:
        pass
    _LOGS, _LOGS_AT = found, time.monotonic()
    return found


def _known_ids(filed: dict[str, str]) -> set[str]:
    """Every session id there is a trace of: filed by the notebook, a log in
    `~/.claude/projects`, or a session running now (its log may not exist yet)."""
    ids = set(filed) | set(_log_folders())
    try:
        for path in (projects_dir().parent / "sessions").glob("*.json"):
            try:
                sid = str((json.loads(path.read_text(encoding="utf-8")) or {}).get("sessionId") or "")
            except (OSError, ValueError, AttributeError):
                continue
            if sid:
                ids.add(sid)
    except OSError:
        pass
    return ids


def session_of(number: str, filed: Optional[dict[str, str]] = None) -> str:
    """The session id a numbered scratchpad belongs to; the number itself when
    no session Sijil can see hashes to it. Without `filed` only what was
    learned already is used - `split()` must stay a reading of the path."""
    global _LOOKED
    found = _NUMBERS.get(number)
    if found or filed is None:
        return found or number
    if number in _UNKNOWN and time.monotonic() - _LOOKED < _LOOK_EVERY:
        return number
    _LOOKED = time.monotonic()
    for sid in _known_ids(filed):
        _NUMBERS.setdefault(pad_number(sid), sid)
    if number in _NUMBERS:
        _UNKNOWN.discard(number)
        return _NUMBERS[number]
    _UNKNOWN.add(number)
    return number


def _claude_folder(top: str, sessions: Iterable[str], folders: dict[str, Optional[int]],
                   filed: dict[str, str]) -> Optional[str]:
    """The Claude folder, of those given, that a folder directly under `root()`
    belongs to: its own name in the older layout. In the hashed one, the folder
    of a session in it - as filed (its log may be gone: Claude Code deletes them
    after 30 days) or, for one too new to be filed, from where its log is."""
    names = {name.lower(): name for name in folders}
    key = top.lower()
    short = key == SHORT
    if key in names and not short:
        return names[key]
    known = _HASHED.get(key)
    if known and not short:
        return names.get(known.lower())
    ids = list(sessions)
    found = next((filed[sid] for sid in ids if filed.get(sid, "").lower() in names), None)
    if found is None:
        logs = _log_folders()
        found = next((names[logs[sid].lower()] for sid in ids
                      if logs.get(sid, "").lower() in names), None)
    if found is not None and not short:
        _HASHED[key] = found
    return found


def pads(folders: dict[str, Optional[int]], filed: Optional[dict[str, str]] = None) -> list[dict[str, Any]]:
    """Every session scratchpad under the Claude folders given: where it is,
    whose it is. `folders` maps a Claude folder name (the mangled cwd) to the
    Sijil project it feeds; `filed`, a session id to the Claude folder it was
    filed from."""
    base = root()
    out: list[dict[str, Any]] = []
    if not base.is_dir():
        return out
    wanted = {name.lower(): pid for name, pid in folders.items()}
    try:
        tops = list(os.scandir(base))
    except OSError:
        return out
    for top in tops:
        if not top.is_dir():
            continue
        try:
            sessions = list(os.scandir(top.path))
        except OSError:
            continue
        if top.name.lower() == SHORT:
            # One folder for every session of every project: each its own.
            for session in sessions:
                pad = Path(session.path) / "scratchpad"
                if not (is_short(top.name, session.name) and session.is_dir() and pad.is_dir()):
                    continue
                sid = session_of(session.name, filed or {})
                folder = _claude_folder(top.name, [sid], folders, filed or {})
                if folder is not None:
                    out.append({"path": str(pad), "folder": folder, "session": sid,
                                "project_id": wanted[folder.lower()]})
            continue
        folder = _claude_folder(top.name, (s.name for s in sessions), folders, filed or {})
        if folder is None:
            continue
        for session in sessions:
            pad = Path(session.path) / "scratchpad"
            if session.is_dir() and pad.is_dir():
                out.append({"path": str(pad), "folder": folder, "session": session.name,
                            "project_id": wanted[folder.lower()]})
    return out


def files(folders: dict[str, Optional[int]], filed: Optional[dict[str, str]] = None) -> list[dict[str, Any]]:
    """The top-level files (and folders) of every scratchpad under the Claude
    folders given. Newest first."""
    out: list[dict[str, Any]] = []
    for pad in pads(folders, filed):
        try:
            entries = list(os.scandir(pad["path"]))
        except OSError:
            continue
        for entry in entries:
            if entry.name.lower() in _SKIP_NAMES:
                continue
            try:
                is_dir = entry.is_dir()
                stat = entry.stat()
            except OSError:
                continue
            out.append({"path": entry.path, "name": entry.name, "rel": entry.name, "deep": False,
                        "kind": _kind(entry.name, is_dir, stat.st_size),
                        "bytes": 0 if is_dir else stat.st_size, "mtime": stat.st_mtime,
                        "entries": _count(entry.path) if is_dir else 0,
                        "link": _is_link(entry),
                        "session": pad["session"], "folder": pad["folder"],
                        "project_id": pad["project_id"]})
    out.sort(key=lambda f: f["mtime"], reverse=True)
    return out


def split(path: str) -> Optional[tuple[str, str, str]]:
    """`(Claude folder, session, path inside the scratchpad)` for a path in
    some scratchpad, read from the path as written - it may be gone already.
    The inner path uses `/`. None for anything else. A numbered scratchpad's
    session is its session id once `pads()` has learned it, else the number."""
    if not path:
        return None
    parts = Path(os.path.normpath(path)).parts
    base = Path(os.path.normpath(str(root()))).parts
    n = len(base)
    if len(parts) < n + 4 or [p.lower() for p in parts[:n]] != [p.lower() for p in base]:
        return None
    rest = parts[n:]
    if rest[2].lower() != "scratchpad":
        return None
    session = session_of(rest[1]) if is_short(rest[0], rest[1]) else rest[1]
    return rest[0], session, "/".join(rest[3:])


def inside(path: str) -> bool:
    """Is this something in a scratchpad - at its top or anywhere below? The
    one gate every route that lists, reads, opens or keeps one goes through.

    The real path decides: a `..`, or a link or junction that leads out of the
    scratchpads' root, is refused - the path as written and the place it
    really leads to must both be in a scratchpad."""
    if not path or ".." in Path(path).parts or split(path) is None:
        return False
    try:
        target = Path(path).resolve(strict=True)
        base = root().resolve()
    except (OSError, RuntimeError):
        return False
    if not target.is_relative_to(base):
        return False
    parts = target.relative_to(base).parts
    return len(parts) >= 4 and parts[2].lower() == "scratchpad"


def describe(path: str, folders: dict[str, Optional[int]],
             filed: Optional[dict[str, str]] = None) -> Optional[dict[str, Any]]:
    """One scratchpad file as `files()` lists it, or None when it is not
    one (or no longer there)."""
    if not inside(path):
        return None
    top, session, rel = split(path)  # type: ignore[misc] - inside() checked it
    parts = Path(os.path.normpath(path)).parts[len(Path(os.path.normpath(str(root()))).parts):]
    if is_short(parts[0], parts[1]):
        session = session_of(parts[1], filed or {})
    # `folder` is the Claude folder, never the hash: a kept copy is filed under it.
    folder = _claude_folder(top, [session], folders, filed or {}) or top
    target = Path(path)
    stat = target.stat()
    kind = kind_of(target, stat.st_size)
    wanted = {name.lower(): pid for name, pid in folders.items()}
    return {"path": str(target), "name": target.name, "rel": rel, "deep": "/" in rel,
            "kind": kind, "bytes": 0 if kind == "dir" else stat.st_size, "mtime": stat.st_mtime,
            "entries": _count(str(target)) if kind == "dir" else 0,
            "session": session, "folder": folder,
            "project_id": wanted.get(folder.lower())}


def children(path: str, offset: int = 0, limit: int = PAGE) -> dict[str, Any]:
    """One folder's contents, folders first and then files, by name - read
    when the user opens it, never before. `total` is everything in it; the
    page is `offset`..`offset + limit`. Only the first PAGE folders of a page
    are counted inside (a "rest" page of node_modules would stat every one)."""
    rows = []
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name.lower() in _SKIP_NAMES:
                continue
            try:
                is_dir = entry.is_dir()
                stat = entry.stat()
            except OSError:
                continue
            rows.append((not is_dir, entry.name.lower(), entry, is_dir, stat))
    rows.sort(key=lambda r: (r[0], r[1]))
    out, counted = [], 0
    for _, _, entry, is_dir, stat in rows[offset:offset + limit]:
        entries: Optional[int] = None
        if is_dir and counted < PAGE:
            entries, counted = _count(entry.path), counted + 1
        out.append({"path": entry.path, "name": entry.name,
                    "kind": _kind(entry.name, is_dir, stat.st_size),
                    "bytes": 0 if is_dir else stat.st_size, "mtime": stat.st_mtime,
                    "entries": entries if is_dir else 0, "link": _is_link(entry)})
    return {"items": out, "total": len(rows), "offset": offset}


def tally(path: str, cap: int = TALLY_CAP, seconds: float = TALLY_SECONDS) -> dict[str, Any]:
    """Every file and folder under `path`, counted - for "975 files, 354
    folders in all". Stops at `cap` entries or after `seconds`, and says so
    (`capped`): an unpacked APK must not hold the tab up. Links and junctions
    are counted, not followed."""
    files_n = dirs_n = size = 0
    capped = False
    end = time.monotonic() + seconds
    stack = [path]
    while stack and not capped:
        try:
            entries = os.scandir(stack.pop())
        except OSError:
            continue
        with entries:
            for entry in entries:
                if files_n + dirs_n >= cap or time.monotonic() > end:
                    capped = True
                    break
                if entry.name.lower() in _SKIP_NAMES:
                    continue
                try:
                    if entry.is_dir():
                        dirs_n += 1
                        if not _is_link(entry):
                            stack.append(entry.path)
                    else:
                        files_n += 1
                        size += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
    return {"files": files_n, "dirs": dirs_n, "bytes": size, "capped": capped}


def keep(f: dict[str, Any]) -> str:
    """Copy a scratchpad file, as it is, into the data folder - at the same
    place inside the session's folder there, so a deep file keeps its
    folders. Returns where, relative to `PAD_DIR` - the copy outlives Windows
    clearing %TEMP%."""
    rel = Path(f["folder"]) / f["session"] / Path(*(f.get("rel") or f["name"]).split("/"))
    target = PAD_DIR / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(f["path"], target)
    return str(rel)


def _long(path: Path) -> str:
    """A path Windows takes past 260 characters: node_modules under
    %APPDATA%\\Sijil\\scratchpad\\<Claude folder>\\<session id> runs long."""
    text = str(path.absolute())
    if sys.platform == "win32" and not text.startswith("\\\\?\\"):
        return "\\\\?\\" + text
    return text


def keep_tree(f: dict[str, Any]) -> dict[str, Any]:
    """Copy a scratchpad folder - everything in it, every level - into the
    data folder, at its own place in the session's folder there (the session's
    whole scratchpad, when `rel` is empty). A file already copied with the
    same size and time is left as it is, so keeping the folder again only
    brings over what changed. Links and junctions are not followed: they can
    lead out of the scratchpad. Returns where (relative to `PAD_DIR`) and what
    was done."""
    rel = Path(f["folder"]) / f["session"] / Path(*[p for p in (f.get("rel") or "").split("/") if p])
    source, target = Path(f["path"]), PAD_DIR / rel
    copied = same = links = 0
    size = 0
    failed: list[str] = []
    stack = [(source, target)]
    while stack:
        src, dst = stack.pop()
        try:
            os.makedirs(_long(dst), exist_ok=True)
            entries = list(os.scandir(_long(src)))
        except OSError as exc:
            failed.append(f"{src.name}: {exc.strerror or exc}")
            continue
        for entry in entries:
            if entry.name.lower() in _SKIP_NAMES:
                continue
            if _is_link(entry):
                links += 1
                continue
            out = dst / entry.name
            try:
                if entry.is_dir():
                    stack.append((src / entry.name, out))
                    continue
                st = entry.stat()
                try:
                    have = os.stat(_long(out))
                    if have.st_size == st.st_size and abs(have.st_mtime - st.st_mtime) < 2:
                        same += 1
                        continue
                except OSError:
                    pass
                shutil.copy2(entry.path, _long(out))
                copied += 1
                size += st.st_size
            except OSError as exc:
                failed.append(f"{entry.name}: {exc.strerror or exc}")
    return {"copy": str(rel), "copied": copied, "same": same, "bytes": size,
            "links": links, "failed": failed}


def copy_path(rel: str) -> Path:
    return PAD_DIR / rel
