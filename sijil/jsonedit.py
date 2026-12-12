"""Changing one value inside a JSON file that belongs to another program (3.15).

Claude Code's files are not Sijil's: `~/.claude.json` is 450 KB of things
Sijil knows nothing about, rewritten by every running session. Loading one
and dumping it back would rewrite all of it - the escapes, the numbers, the
layout. So an edit here replaces only the characters of the value asked for,
then proves it: the new text, parsed, must be the old text with exactly that
one change. Anything else is refused and nothing is written.

Pure apart from `write`: no database, no HTTP.
"""

from __future__ import annotations

import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

REMOVE = object()

_SPACE = re.compile(r"[ \t\n\r]*")
_DECODER = json.JSONDecoder()


class EditProblem(Exception):
    """Why a file was left alone, in words for the user."""


def _skip(text: str, at: int) -> int:
    return _SPACE.match(text, at).end()  # type: ignore[union-attr]


def _members(text: str, at: int) -> tuple[list[tuple[str, int, int, int]], int]:
    """The members of the object opening at `at` - (key, where the key
    starts, where its value starts, where it ends) - and the closing brace."""
    out: list[tuple[str, int, int, int]] = []
    i = _skip(text, at + 1)
    if text[i] == "}":
        return out, i
    while True:
        start = i
        key, i = json.decoder.scanstring(text, i + 1)
        i = _skip(text, _skip(text, i) + 1)          # past the colon
        _, end = _DECODER.raw_decode(text, i)
        out.append((key, start, i, end))
        i = _skip(text, end)
        if text[i] == "}":
            return out, i
        i = _skip(text, i + 1)                       # past the comma


def _indent(text: str) -> str:
    """One level of the file's own indentation; two spaces when it has none."""
    found = re.match(r"\s*\{\r?\n([ \t]+)\"", text)
    return found.group(1) if found else "  "


def _dump(value: Any, unit: str, depth: int, newline: str) -> str:
    out = json.dumps(value, indent=unit, ensure_ascii=False)
    return out.replace("\n", newline + unit * depth)


def _nest(path: Sequence[str], value: Any) -> Any:
    for key in reversed(path):
        value = {key: value}
    return value


def _splice(text: str, at: int, path: Sequence[str], value: Any, depth: int, unit: str, newline: str) -> str:
    if text[at] != "{":
        raise EditProblem("the file does not hold what Sijil expected there")
    members, close = _members(text, at)
    # A key written twice: the last one is the one that counts.
    index = next((n for n in range(len(members) - 1, -1, -1) if members[n][0] == path[0]), -1)
    if index < 0:
        if value is REMOVE:
            return text
        line = (newline + unit * (depth + 1) + json.dumps(path[0], ensure_ascii=False) + ": "
                + _dump(_nest(path[1:], value), unit, depth + 1, newline))
        if members:
            end = members[-1][3]
            return text[:end] + "," + line + text[end:]
        return text[:at + 1] + line + newline + unit * depth + text[close:]
    _, start, v, end = members[index]
    if len(path) > 1:
        if value is REMOVE and text[v] != "{":
            return text
        return _splice(text, v, path[1:], value, depth + 1, unit, newline)
    if value is not REMOVE:
        return text[:v] + _dump(value, unit, depth + 1, newline) + text[end:]
    if index:
        return text[:members[index - 1][3]] + text[end:]
    if len(members) > 1:
        return text[:start] + text[members[1][1]:]
    return text[:at + 1] + text[close:]


def _applied(data: Any, path: Sequence[str], value: Any) -> Any:
    """The same change made to the parsed value: what the edit must equal."""
    # Only the objects on the way are copied: the rest is never touched.
    out = dict(data)
    here = out
    for key in path[:-1]:
        if key not in here:
            if value is REMOVE:
                return out
            here[key] = {}
        if not isinstance(here[key], dict):
            return out
        here[key] = dict(here[key])
        here = here[key]
    if value is REMOVE:
        here.pop(path[-1], None)
    else:
        here[path[-1]] = value
    return out


def edited(text: str, path: Sequence[str], value: Any) -> str:
    """`text` with the value at `path` set, or taken out with REMOVE."""
    return edited_all(text, [(path, value)])


def edited_all(text: str, edits: Sequence[tuple[Sequence[str], Any]]) -> str:
    """Several at once, proved together."""
    if not edits or not all(path for path, _ in edits):
        raise EditProblem("there is nothing to change")
    try:
        before = json.loads(text)
    except ValueError:
        raise EditProblem("the file is not valid JSON") from None
    if not isinstance(before, dict):
        raise EditProblem("the file does not hold what Sijil expected")
    newline = "\r\n" if "\r\n" in text else "\n"
    out, wanted, unit = text, before, _indent(text)
    for path, value in edits:
        out = _splice(out, _skip(out, 0), path, value, 0, unit, newline)
        wanted = _applied(wanted, path, value)
    if json.loads(out) != wanted:
        raise EditProblem("the change could not be made without touching something else")
    return out


@contextmanager
def _claude_lock(path: Path, wanted: bool) -> Iterator[None]:
    """The lock Claude Code's own writers take on `~/.claude.json`: a folder
    called `<file>.lock`, whose holder keeps it fresh. Over ten seconds old
    it was left behind by something that died."""
    if not wanted:
        yield
        return
    lock = path.with_name(path.name + ".lock")
    deadline = time.time() + 4
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 10:
                    lock.rmdir()
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                raise EditProblem("Claude Code is busy writing its file. Try again in a moment") from None
            time.sleep(0.1)
        except OSError:
            # Nowhere to put a lock: the check below still refuses a race.
            yield
            return
    try:
        yield
    finally:
        try:
            lock.rmdir()
        except OSError:
            pass


def write(path: Path, edits: Sequence[tuple[Sequence[str], Any]], *, lock: bool = False,
          backup: Any = None) -> bool:
    """Make the changes in the file; False when it already said that.
    `backup(path, text)` is handed the file as it was, first."""
    path = Path(os.path.realpath(path))
    with _claude_lock(path, lock):
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            if all(value is REMOVE for _, value in edits):
                return False
            raw = b""
        bom = raw.startswith(b"\xef\xbb\xbf")
        try:
            text = raw[3 if bom else 0:].decode("utf-8")
        except UnicodeDecodeError:
            raise EditProblem("the file is not plain UTF-8 text") from None
        new = edited_all(text if text.strip() else "{}\n", edits)
        if new == text:
            return False
        if raw and backup:
            backup(path, raw)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.sijil-{os.getpid()}")
        try:
            temp.write_bytes((b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
            for n in range(8):
                # Something else wrote it meanwhile: theirs stays.
                if (path.read_bytes() if path.exists() else b"") != raw:
                    raise EditProblem("the file changed while Sijil was saving. Try again")
                try:
                    os.replace(temp, path)
                    break
                except PermissionError:
                    if n == 7:
                        raise EditProblem("the file is in use by another program. Try again") from None
                    time.sleep(0.08)
        finally:
            temp.unlink(missing_ok=True)
    return True
