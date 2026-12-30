"""Move a project's folder with everything that knows where it is, or copy
what Claude knows about it to another folder (3.19).

Claude Code files a project by its folder's path. Move the folder and its
conversations, memory and choices stay under the old path: `claude --resume`
has nothing to open, and Sijil starts a second project. Four things know the
path - Claude Code (`projects/<name>/`, `.claude.json`, `history.jsonl`),
Sijil, claude-mem (by the folder's name alone) and the editors - and so do
the files that mention it.

- **move**: the folder, and all of that. A folder the user moved by hand is
  the same job with the first step done already (`by_hand`).
- **copy**: what Claude knows, to another folder; the first stays as it is.

`plan` only looks. `apply` looks again, refuses what `plan` would refuse,
keeps a copy of every file before it writes it, and keeps a record in
`<data>/moves/<id>/run.json`. A run that stopped half way is finished by
asking for the same move again: what is done already has nothing left to do.
"""

from __future__ import annotations

import copy as copying
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional
from xml.sax.saxutils import escape

from . import claudeconf, claudemem, sessions
from .claudeconf import claude_home, claude_json, norm
from .config import DATA_DIR
from .jsonedit import REMOVE, EditProblem

RUNS = DATA_DIR / "moves"
RUNS_KEEP = 10            # whose copies of files are kept; the records stay
# Claude Code shortens a longer name with a hash of its own.
LONGEST = 200

# `relocatedCwd`: a session that moved here from another folder says so.
_CWD = re.compile(rb'"(cwd|relocatedCwd)":\s*"((?:[^"\\]|\\.)*)"')

# What a copy carries of a folder's entry in `.claude.json`: choices, never
# that it is trusted - Claude Code asks that itself, once.
_CHOICES = ("allowedTools", "mcpServers", "enabledMcpjsonServers", "disabledMcpjsonServers",
            "disabledMcpServers", "mcpContextUris")
_SETTINGS = (".claude/settings.json", ".claude/settings.local.json", ".mcp.json")
_SETTINGS_DIRS = (".claude/agents", ".claude/commands", ".claude/skills", ".claude/rules")

# Where a path is looked for in text.
_TEXT = {".md", ".mdc", ".txt", ".json", ".jsonc", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".bat", ".cmd",
         ".ps1", ".sh", ".py", ".code-workspace"}
_SKIP = {".git", "node_modules", "build", "dist", ".gradle", ".idea", ".venv", "venv", "__pycache__", ".dart_tool",
         "Pods", "target", "out", ".next", "bin", "obj", "vendor", ".cxx", ".pytest_cache",
         ".mypy_cache", "site-packages", "coverage", "worktrees", ".playwright-mcp"}
_TEXT_BYTES = 2 * 1024 * 1024
_LOOK_FOR = 30.0          # seconds a search for mentions may take


class MoveProblem(Exception):
    """Why it was not done, in words for the user."""


# ── paths ───────────────────────────────────────────────────────────────────


def tidy(path: str) -> str:
    """A path as typed or pasted, the way Windows spells it."""
    path = (path or "").strip().strip('"').strip()
    if not path:
        return ""
    path = os.path.normpath(path)
    return path[0].upper() + path[1:] if path[1:2] == ":" else path


def under(path: str, root: str) -> bool:
    a, b = norm(path), norm(root)
    return bool(a and b) and (a == b or a.startswith(b.rstrip(os.sep) + os.sep))


def moved(path: str, old: str, new: str) -> Optional[str]:
    """The same place under `new`, its slashes as they were; None when the
    path is not in `old`."""
    if not path or not under(path, old):
        return None
    out = new + os.path.normpath(path)[len(os.path.normpath(old)):]
    return out.replace("\\", "/") if "/" in path and "\\" not in path else out


def log_name(path: str) -> str:
    """Claude Code's folder name for a path: anything but a letter or a digit is a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def logs_of(path: str) -> Path:
    return claude_home() / "projects" / log_name(path)


def _entries() -> dict[str, Any]:
    projects = claudeconf.load(claude_json())["data"].get("projects")
    return projects if isinstance(projects, dict) else {}


def known(db: Any) -> list[str]:
    """Every folder Claude Code or Sijil knows, once each."""
    found: dict[str, str] = {}
    for path in [*_entries(), *db.session_links(), *db.claude_session_folders().values()]:
        if path and os.path.isabs(path):
            found.setdefault(norm(path), os.path.normpath(path))
    return sorted(found.values(), key=len)


def _n(count: int, word: str) -> str:
    return f"{count:,} {word}{'' if count == 1 else 's'}"


# ── writing, with a way back ────────────────────────────────────────────────


def _digest(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _retry(act: Callable[[], Any]) -> Any:
    """An indexer or an antivirus holds a file for a moment."""
    for n in range(8):
        try:
            return act()
        except PermissionError:
            if n == 7:
                raise
            time.sleep(0.25)


class Run:
    """One move or copy: what was asked, what was done, the files as they were."""

    def __init__(self, action: str, old: str, new: str) -> None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = f"{stamp}-{re.sub(r'[^A-Za-z0-9_-]', '_', Path(old).name)[:40]}"
        self.id, n = base, 2
        while (RUNS / self.id).exists():
            self.id, n = f"{base}-{n}", n + 1
        self.dir = RUNS / self.id
        self.dir.mkdir(parents=True)
        self.meta: dict[str, Any] = {"id": self.id, "action": action, "old": old, "new": new, "at": time.time(),
                                     "status": "running", "merged": False, "steps": [], "undo": []}
        self.save()

    def save(self) -> None:
        (self.dir / "run.json").write_text(json.dumps(self.meta, indent=1, ensure_ascii=False), encoding="utf-8")

    def keep(self, path: Path) -> str:
        """The file as it is, before it is written. A link costs nothing: the
        writers here put a new file in its place and never write into it."""
        copy = self.dir / "files" / f"{hashlib.sha256(norm(str(path)).encode()).hexdigest()[:12]}_{path.name}"
        if not copy.exists():
            copy.parent.mkdir(exist_ok=True)
            try:
                os.link(path, copy)
            except OSError:
                shutil.copy2(path, copy)
        return str(copy)

    def write(self, path: Path, data: bytes) -> None:
        """A whole file, in one step; undo knows whether it was there before."""
        there = path.exists()
        kept = self.keep(path) if there else ""
        self.folder(path.parent)
        temp = path.with_name(f"{path.name}.sijil-{os.getpid()}")
        try:
            temp.write_bytes(data)
            _retry(lambda: os.replace(temp, path))
        finally:
            temp.unlink(missing_ok=True)
        self.meta["undo"].append({"op": "file", "path": str(path), "was": kept, "sha": _digest(path)})

    def folder(self, path: Path) -> None:
        missing = []
        while not path.exists():
            missing.append(path)
            path = path.parent
        for p in reversed(missing):
            p.mkdir()
            self.meta["undo"].append({"op": "folder", "path": str(p)})


def runs() -> list[dict[str, Any]]:
    """The moves and copies made, newest first."""
    out = []
    for path in sorted(RUNS.glob("*/run.json"), reverse=True) if RUNS.is_dir() else []:
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        # A copy can be taken back; a move is moved back, unless it was
        # joined with something that was there.
        meta["can_undo"] = meta["action"] == "copy" and meta["status"] in ("done", "stopped") and bool(meta.pop("undo", []))
        meta["can_return"] = (meta["action"] == "move" and meta["status"] == "done" and not meta["merged"]
                              and Path(meta["new"]).is_dir() and not Path(meta["old"]).exists())
        meta.pop("undo", None)
        out.append(meta)
    return out


def _prune() -> None:
    for folder in sorted((p for p in RUNS.iterdir() if p.is_dir()), reverse=True)[RUNS_KEEP:]:
        shutil.rmtree(folder / "files", ignore_errors=True)


# ── Claude Code's files ─────────────────────────────────────────────────────


def _logs_in(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.jsonl")) if folder.is_dir() else []


def _point(log: Path, run: Run, to: Callable[[str], Optional[str]], target: Optional[Path] = None) -> int:
    """Rewrite the folder each record of a log names - Claude Code offers a
    conversation where its records say it ran. Read a line at a time: a log
    can be hundreds of megabytes. Its date stays, `--resume` sorts by it."""
    count = 0

    def one(match: re.Match[bytes]) -> bytes:
        nonlocal count
        try:
            path = to(json.loads(b'"' + match.group(2) + b'"'))
        except ValueError:
            return match.group(0)
        if path is None:
            return match.group(0)
        count += 1
        return b'"' + match.group(1) + b'":' + json.dumps(path, ensure_ascii=False).encode("utf-8")

    stat = log.stat()
    out = target or log
    if target:
        run.folder(out.parent)
    temp = out.with_name(f"{out.name}.sijil-{os.getpid()}")
    try:
        with open(log, "rb") as src, open(temp, "wb") as dst:
            for line in src:
                dst.write(_CWD.sub(one, line) if b'"cwd"' in line or b'"relocatedCwd"' in line else line)
        os.utime(temp, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        if target or count:
            if not target:
                run.keep(log)
                if log.stat().st_size != stat.st_size:
                    raise MoveProblem("A conversation was still being written. Close Claude Code there and try again.")
            _retry(lambda: os.replace(temp, out))
            if target:
                run.meta["undo"].append({"op": "file", "path": str(out), "was": "", "sha": _digest(out)})
    finally:
        temp.unlink(missing_ok=True)
    return count


def _prompt_lines(change: Callable[[dict[str, Any]], Iterable[dict[str, Any]]], run: Run) -> int:
    """Go through `history.jsonl`: `change` answers what takes a line's place.
    Every line it leaves alone stays byte for byte."""
    file = claude_home() / "history.jsonl"
    for _ in range(5):
        try:
            raw = file.read_bytes()
        except FileNotFoundError:
            return 0
        out, count = [], 0
        for line in raw.splitlines(keepends=True):
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            rows = list(change(row)) if isinstance(row, dict) else [row]
            if rows == [row]:
                out.append(line)
                continue
            for r in rows:
                count += r is not row
                out.append(line if r is row else json.dumps(r, ensure_ascii=False).encode("utf-8") + b"\n")
                if not out[-1].endswith(b"\n"):
                    out[-1] += b"\n"
        if not count and b"".join(out) == raw:
            return 0
        run.keep(file)
        temp = file.with_name(f"history.sijil-{os.getpid()}.tmp")
        try:
            temp.write_bytes(b"".join(out))
            if file.stat().st_size == len(raw):       # no session added a prompt meanwhile
                _retry(lambda: os.replace(temp, file))
                return count
        finally:
            temp.unlink(missing_ok=True)
        time.sleep(0.2)
    raise MoveProblem("A running session keeps writing to Claude Code's list of prompts. Close it and try again.")


def _merged(mine: Any, theirs: Any) -> Any:
    """`mine`, with what only `theirs` has."""
    if isinstance(mine, dict) and isinstance(theirs, dict):
        return {**mine, **{k: _merged(mine[k], v) if k in mine else copying.deepcopy(v) for k, v in theirs.items()}}
    if isinstance(mine, list) and isinstance(theirs, list):
        return mine + [x for x in theirs if x not in mine]
    return mine


def _entry_edits(old: str, new: str) -> list[tuple[list[str], Any]]:
    data = claudeconf.load(claude_json())["data"]
    projects = data.get("projects") if isinstance(data.get("projects"), dict) else {}
    edits: list[tuple[list[str], Any]] = []
    for key, value in projects.items():
        to = moved(key, old, new)
        if to is None or to == key:
            continue
        there = next((k for k in projects if k != key and norm(k) == norm(to)), None)
        edits.append((["projects", key], REMOVE))
        edits.append((["projects", there or to], _merged(projects[there], value) if there else value))
    repos = data.get("githubRepoPaths")
    for repo, paths in (repos.items() if isinstance(repos, dict) else []):
        if isinstance(paths, list):
            now = list(dict.fromkeys(moved(p, old, new) or p if isinstance(p, str) else p for p in paths))
            if now != paths:
                edits.append((["githubRepoPaths", repo], now))
    return edits


def _memory_lines(source: Path, target: Path, renamed: dict[str, str]) -> list[str]:
    """The lines of one MEMORY.md another does not have, a renamed file's by its new name."""
    have = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
    out = []
    for line in source.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("- "):
            for a, b in renamed.items():
                line = line.replace(f"]({a})", f"]({b})")
            if line not in have:
                out.append(line)
    return out


def _join_memory(source: Path, target: Path, label: str, run: Run) -> int:
    """Copy one memory into another. A different file under the same name
    comes in beside it; the index gets the lines it did not have."""
    renamed: dict[str, str] = {}
    count = 0
    files = [f for f in sorted(source.rglob("*")) if f.is_file()]
    for file in files:
        rel = file.relative_to(source)
        to = target / rel
        if rel == Path("MEMORY.md") and to.exists():
            continue
        if to.exists():
            if to.read_bytes() == file.read_bytes():
                continue
            to = to.with_name(f"{to.stem}.from-{label}{to.suffix}")
            renamed[rel.as_posix()] = to.relative_to(target).as_posix()
            if to.exists():
                continue
        run.write(to, file.read_bytes())
        count += 1
    index, there = source / "MEMORY.md", target / "MEMORY.md"
    if index in files and there.exists() and there.read_bytes() != index.read_bytes():
        lines = _memory_lines(index, there, renamed)
        if lines:
            text = there.read_text(encoding="utf-8", errors="replace").rstrip()
            run.write(there, (text + "\n" + "\n".join(lines) + "\n").encode("utf-8"))
    return count


# ── the editors' lists of recent projects ───────────────────────────────────

_EDITORS = {"studio64.exe": "Android Studio", "idea64.exe": "IntelliJ IDEA", "pycharm64.exe": "PyCharm",
            "webstorm64.exe": "WebStorm", "rider64.exe": "Rider", "clion64.exe": "CLion",
            "phpstorm64.exe": "PhpStorm", "goland64.exe": "GoLand", "rustrover64.exe": "RustRover"}


def _editor_files() -> list[Path]:
    base = os.environ.get("APPDATA")
    if not base:
        return []
    return [f for pattern in ("Google/AndroidStudio*", "JetBrains/*") for folder in Path(base).glob(pattern)
            for name in ("recentProjects.xml", "trusted-paths.xml") if (f := folder / "options" / name).is_file()]


def _editor_forms(old: str, new: str) -> list[tuple[re.Pattern[str], str]]:
    home = str(Path.home())
    pairs = [(old, new)]
    short = moved(old, home, "$USER_HOME$")
    if short:
        pairs.append((short, moved(new, home, "$USER_HOME$") or new))
    out = []
    for a, b in pairs:
        for slash in ("/", "\\"):
            spelled, to = (escape(x.replace("\\", "/").replace("/", slash), {'"': "&quot;"}) for x in (a, b))
            out.append((re.compile(re.escape(f'"{spelled}') + r'(?=["/\\])', re.I), f'"{to}'))
    return out


def _editor_edits(old: str, new: str) -> list[tuple[Path, str]]:
    forms, out = _editor_forms(old, new), []
    for file in _editor_files():
        try:
            text = file.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        now = text
        for form, to in forms:
            now = form.sub(lambda _m, to=to: to, now)
        if now != text:
            out.append((file, now))
    return out


def _editors_open() -> list[str]:
    """The editors running now: each writes its list again when it closes."""
    if sys.platform != "win32":
        return []
    try:
        ran = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=15,
                             errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    names = {row[0].lower() for row in csv.reader(ran.stdout.splitlines()) if row}
    return sorted(label for exe, label in _EDITORS.items() if exe in names)


# ── files that mention the folder ───────────────────────────────────────────


def _spelled(p: str) -> list[str]:
    out = [p.replace("\\", "\\" * 4), p.replace("\\", "\\\\"), p, p.replace("\\", "/")]
    if p[1:3] == ":\\":
        out.append("/" + p[0].lower() + p[2:].replace("\\", "/"))
    return [*out, log_name(p)]


def _forms(old: str, new: str) -> list[tuple[re.Pattern[str], str]]:
    """Every way a path is written - in JSON, in a script, in Git Bash, as
    Claude Code's folder name - and what each becomes. Never the start of a
    longer name: `App` is not in `App2`, `App-old` or `App 2`."""
    base, parent = Path(old).name, Path(old).parent
    try:
        beside = [e.name[len(base):] for e in os.scandir(parent)
                  if e.is_dir() and len(e.name) > len(base) and e.name.lower().startswith(base.lower())]
    except OSError:
        beside = []
    out: dict[str, tuple[re.Pattern[str], str]] = {}
    for a, b in zip(_spelled(old), _spelled(new)):
        last = a == log_name(old)
        not_these = "".join(f"(?!{re.escape(log_name(t) if last else t)})" for t in beside)
        out.setdefault(a, (re.compile(re.escape(a) + r"(?![A-Za-z0-9_\-]|\.[A-Za-z0-9])" + not_these, re.I), b))
    return list(out.values())


def _text_files(folders: list[str], until: float) -> Iterator[Path]:
    seen: set[str] = set()

    def walk(folder: str) -> Iterator[Path]:
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        for e in entries:
            if time.monotonic() > until:
                return
            try:
                if e.is_dir(follow_symlinks=False):
                    if e.name not in _SKIP and not e.is_junction():
                        yield from walk(e.path)
                elif (e.is_file(follow_symlinks=False) and os.path.splitext(e.name)[1].lower() in _TEXT
                      and e.stat().st_size <= _TEXT_BYTES and norm(e.path) not in seen):
                    seen.add(norm(e.path))
                    yield Path(e.path)
            except OSError:
                continue

    # Claude's own first: its instructions, and every project's memory.
    home = claude_home()
    for name in ("CLAUDE.md", "settings.json", "plugins/installed_plugins.json"):
        if (home / name).is_file():
            seen.add(norm(str(home / name)))
            yield home / name
    for name in ("rules", "skills", "agents", "commands"):
        yield from walk(str(home / name))
    for memory in (home / "projects").glob("*/memory"):
        yield from walk(str(memory))
    # A folder inside another is read with it.
    for folder in sorted(folders, key=len):
        yield from walk(folder)


def mentions(db: Any, old: str, new: str) -> dict[str, Any]:
    """The text files that name the old folder: Claude's own, and the ones in
    the projects Sijil knows. `on`: ticked to begin with - Claude's and the
    project's own; another project's files are for the user to say."""
    old, new = tidy(old), tidy(new)
    forms = _forms(old, new)
    # The whole path, plainly, before any pattern: a short name is in half the
    # words there are (`app` in `append`), and that cost 30 s.
    plain = [x.encode("utf-8").lower() for x in _spelled(old)]
    until = time.monotonic() + _LOOK_FOR
    folders = [cwd for cwd, row in db.session_links().items() if row["linked"] and cwd and Path(cwd).is_dir()]
    folders += [p for p in (old, new) if Path(p).is_dir()]

    def one(file: Path) -> Optional[dict[str, Any]]:
        try:
            data = file.read_bytes()
        except OSError:
            return None
        low = data.lower()
        if not any(p in low for p in plain) or b"\0" in data[:8192]:
            return None
        lines, count = [], 0
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            here = sum(len(form.findall(line)) for form, _ in forms)
            if here:
                count += here
                if len(lines) < 3:
                    lines.append({"line": number, "text": claudeconf.scrub(line.strip()[:200])})
        own = any(under(str(file), p) for p in (old, new, str(claude_home())))
        return {"path": str(file), "count": count, "lines": lines, "on": own} if count else None

    with ThreadPoolExecutor(8) as pool:
        items = [i for i in pool.map(one, _text_files(folders, until)) if i]
    return {"items": sorted(items, key=lambda i: (not i["on"], i["path"].lower())),
            "cut": time.monotonic() > until}


def _rewrite_mentions(files: list[str], old: str, new: str, pairs: list[tuple[str, str]], run: Run) -> tuple[int, list[str]]:
    forms = _forms(old, new)
    done, missed = 0, []
    for name in files:
        # Found before the move: it, or Claude's memory of it, has moved since.
        in_logs = (moved(name, str(logs_of(a)), str(logs_of(b))) for a, b in pairs)
        path = Path(moved(name, old, new) or next((p for p in in_logs if p), name))
        try:
            text = path.read_bytes().decode("utf-8", errors="surrogateescape")
        except OSError:
            missed.append(str(path))
            continue
        now = text
        for form, to in forms:
            now = form.sub(lambda _m, to=to: to, now)
        if now != text:
            try:
                run.write(path, now.encode("utf-8", errors="surrogateescape"))
                done += 1
            except OSError:
                missed.append(str(path))
    return done, missed


# ── the plan ────────────────────────────────────────────────────────────────


def _part(key: str, label: str, about: str, on: bool = True, must: bool = False, locked: str = "",
          warn: str = "") -> dict[str, Any]:
    """`must`: it goes with the move whatever is ticked."""
    return {"key": key, "label": label, "about": about, "on": on and not locked, "must": must,
            "locked": locked, "warn": warn}


def _open_in(folder: str) -> list[dict[str, Any]]:
    return [s for s in sessions.live_sessions() if under(s["cwd"], folder)]


def _refuse_paths(old: str, new: str) -> str:
    if not old or not new:
        return "Choose both folders."
    if not os.path.isabs(old) or not os.path.isabs(new):
        return "Give both folders whole, from the drive on."
    if norm(old) == norm(new):
        return "Both are the same folder."
    for path in (old, new):
        if Path(path) == Path(path).parent or norm(path) in (norm(str(Path.home())), norm(str(claude_home()))):
            return f"{path} is not a project's folder."
        if len(log_name(path)) > LONGEST:
            return f"The path is too long for Claude Code to file under its own name: {path}"
    if not claudeconf.load(claude_json())["ok"]:
        return "Claude Code's own file, .claude.json, cannot be read, so nothing that depends on it is changed."
    return ""


def plan(db: Any, action: str, old: str, new: str) -> dict[str, Any]:
    """What would happen, and what stands in the way. Changes nothing."""
    old, new = tidy(old), tidy(new)
    out: dict[str, Any] = {"action": action, "old": old, "new": new, "by_hand": False, "merges": False,
                           "stops": [], "notes": [], "parts": []}
    refused = _refuse_paths(old, new)
    if refused:
        out["stops"].append(refused)
    else:
        (_plan_copy if action == "copy" else _plan_move)(db, old, new, out)
    out["ok"] = not out["stops"]
    return out


def _pairs(db: Any, old: str, new: str) -> list[tuple[str, str]]:
    """The folder and every one inside it Claude Code was opened in."""
    paths = [old, *(p for p in known(db) if under(p, old) and norm(p) != norm(old))]
    return [(p, moved(p, old, new) or new) for p in paths]


def _clashes(source: Path, target: Path) -> list[str]:
    if not source.is_dir() or not target.is_dir():
        return []
    return [e.name for e in source.iterdir() if e.name != "memory" and (target / e.name).exists()]


def _links(db: Any, old: str, new: str) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """The project each folder feeds, when it does."""
    owners: list[Optional[dict[str, Any]]] = []
    for path in (old, new):
        row = next((r for cwd, r in db.session_links().items() if norm(cwd) == norm(path)), None)
        owners.append(db.project(int(row["project_id"])) if row and row["project_id"] else None)
    return owners[0], owners[1]


def _plan_move(db: Any, old: str, new: str, out: dict[str, Any]) -> None:
    stops, parts = out["stops"], out["parts"]
    here, there = Path(old), Path(new)
    if under(new, old) or under(old, new):
        stops.append("One folder is inside the other.")
        return
    out["by_hand"] = by_hand = not here.exists() and there.is_dir()
    if not here.exists() and not there.exists():
        stops.append("Neither folder is there. The first is where the project was or is, the second where it goes.")
        return
    if by_hand and here.anchor and not Path(here.anchor).exists():
        stops.append(f"{here.anchor} is not connected, so the folder may still be there.")
    if not by_hand:
        if not here.is_dir():
            stops.append(f"{old} is not a folder.")
        elif here.is_symlink() or here.is_junction():
            stops.append(f"{old} is a link to another folder. Move that one instead.")
        if there.exists() and (not there.is_dir() or any(there.iterdir())):
            stops.append(f"There is something at {new} already. If that is the project, copied by hand, "
                         "delete or rename the old folder first, then say here where it went.")
        if norm(here.anchor) != norm(there.anchor):
            stops.append(f"{new} is on another drive. Move the folder there yourself first, then come back: "
                         "Sijil does the rest.")
        running = [Path(sys.executable).resolve(), DATA_DIR.resolve(), claude_home().resolve()]
        if any(under(str(p), str(here.resolve())) for p in running):
            stops.append("Sijil or Claude Code itself runs from inside that folder, so it cannot be moved from here.")
    for s in _open_in(old) + _open_in(new):
        stops.append(f"Claude is open in {s['cwd']}{' (' + s['name'] + ')' if s['name'] else ''}. Close it first: "
                     "it would go on writing to the old place.")

    pairs = _pairs(db, old, new)
    everyone = known(db)
    logs = memory = 0
    for a, b in pairs:
        source, target = logs_of(a), logs_of(b)
        if not source.is_dir() or norm(str(source)) == norm(str(target)):
            continue
        logs += len(list(source.glob("*.jsonl")))
        memory += sum(1 for f in (source / "memory").rglob("*") if f.is_file())
        # `my-app` and `my app` are one folder to Claude Code.
        other = next((p for p in everyone if not under(p, old) and Path(p).is_dir()
                      and norm(str(logs_of(p))) == norm(str(source))), None)
        if other:
            stops.append(f"Claude Code files {a} together with {other}, which is still there, so its "
                         "conversations cannot be told apart.")
        clash = _clashes(source, target)
        if clash:
            stops.append(f"The same conversation is in both places already ({_n(len(clash), 'file')}): was what Claude "
                         f"knows copied to {b} before? Take the copy back first.")
        if target.is_dir():
            out["merges"] = True

    if not by_hand:
        parts.append(_part("folder", "The folder", f"{old} becomes {new}.", must=True))
    inside = len(pairs) - 1
    parts.append(_part("claude", "What Claude Code keeps", "; ".join(x for x in (
        _n(logs, "conversation"), _n(memory, "memory file") if memory else "",
        "the prompts typed there and the choices made in it") if x) + "."
        + (f" With {_n(inside, 'folder')} inside it that Claude was opened in." if inside else ""), must=True))
    mine, theirs = _links(db, old, new)
    if mine or theirs:
        name = (mine or theirs or {}).get("name", "")
        parts.append(_part("sijil", "Sijil", f"{name} follows its folder, and so do its saved commands.", must=True))
    if mine and theirs and mine["id"] != theirs["id"]:
        out["merges"] = True
        n = db.export_counts(theirs["id"])
        has = ", ".join(_n(n[k], w) for k, w in (("history", "turn"), ("notes", "note"), ("todos", "todo")) if n[k])
        parts.append(_part("join", f"One project in Sijil: {mine['name']}",
                           f"The new folder has a project of its own already, {theirs['name']}"
                           f"{' (' + has + ')' if has else ''}. Everything in it goes into {mine['name']}. "
                           f"Unticked they stay two, and the folder feeds {theirs['name']}.",
                           warn="It cannot be taken apart again, except from the backup made first."))
    if inside and mine:
        others = {r["project_id"] for cwd, r in db.session_links().items()
                  if under(cwd, old) and r["project_id"] and r["project_id"] != mine["id"]}
        if others:
            out["notes"].append(f"{_n(len(others), 'more project')} in Sijil {'is' if len(others) == 1 else 'are'} "
                                "inside this folder and will move along.")
    _plan_editors(old, new, parts)
    _plan_mem(db, old, new, parts)
    if (there if by_hand else here).joinpath(".git", "worktrees").is_dir():
        out["notes"].append("Its git worktrees are pointed at the new place too.")


def _plan_editors(old: str, new: str, parts: list[dict[str, Any]]) -> None:
    files = _editor_edits(old, new)
    if files:
        busy = _editors_open()
        parts.append(_part("editors", "Android Studio and JetBrains",
                           "Their lists of recent and trusted projects.",
                           locked=f"{' and '.join(busy)} would write the old list back when closed. Close it, then "
                                  "look again." if busy else ""))


def _plan_mem(db: Any, old: str, new: str, parts: list[dict[str, Any]]) -> None:
    a, b = Path(old).name, Path(new).name
    if a.lower() == b.lower() or not claudemem.available():
        return
    same = next((p for p in known(db) if norm(p) != norm(old) and Path(p).name.lower() == a.lower()
                 and Path(p).is_dir()), None)
    port = claudemem.worker()
    if not port:
        count, locked = 1, "claude-mem is not running. It starts with a Claude Code session."
    else:
        count, said = claudemem.rename(port, a, b, dry=True)
        locked = f"claude-mem said no: {said}" if said else ""
    if same:
        locked = f"{same} has the same name, and claude-mem goes by the name alone: its notes would go too."
    if count:
        many = f", {_n(count, 'note')}" if port and not locked else ""
        parts.append(_part("cmem", "claude-mem", f"It files its notes by the folder's name: {a} becomes {b}{many}.",
                           on=False, locked=locked, warn="It cannot be undone."))


def _plan_copy(db: Any, old: str, new: str, out: dict[str, Any]) -> None:
    stops, parts = out["stops"], out["parts"]
    if not Path(new).is_dir():
        stops.append(f"{new} is not there. Make the folder first.")
        return
    for s in _open_in(new):
        if norm(s["cwd"]) == norm(new):
            stops.append(f"Claude is open in {new}. Close it first: it reads all this only when it starts.")
    if any(norm(s["cwd"]) == norm(old) for s in _open_in(old)):
        out["notes"].append(f"Claude is open in {old}: what it is saying right now may be cut short in the copy.")
    source, target = logs_of(old), logs_of(new)
    if norm(str(source)) == norm(str(target)):
        stops.append("Claude Code files both folders under one name, so there is nothing to copy.")
        return
    logs = [f for f in source.glob("*.jsonl")] if source.is_dir() else []
    fresh = [f for f in logs if not (target / f.name).exists()]
    if logs:
        there = len(logs) - len(fresh)
        parts.append(_part("logs", "Conversations", f"{_n(len(fresh), 'conversation')} to open there with claude --resume"
                           f"{f'; {there:,} there already' if there else ''}. Sijil shows each once, where it is now.",
                           locked="" if fresh else "They are all there already."))
    memory = [f for f in (source / "memory").rglob("*") if f.is_file()] if source.is_dir() else []
    if memory:
        parts.append(_part("memory", "Memory", f"{_n(len(memory), 'file')}, added to what is there. A different file with "
                           "the same name comes in beside it."))
    prompts = sum(1 for row in _prompts() if norm(str(row.get("project") or "")) == norm(old))
    if prompts:
        parts.append(_part("prompts", "The prompts typed there", f"{_n(prompts, 'prompt')}, for the up arrow."))
    choices = _choices(old)
    if choices:
        parts.append(_part("choices", "Choices made in it", "Allowed tools and MCP servers. Claude Code still asks "
                           "whether you trust the new folder."))
    docs = [f for f in (Path(old) / "CLAUDE.md", Path(old) / ".claude" / "CLAUDE.md") if f.is_file()]
    if docs:
        parts.append(_part("claude_md", "CLAUDE.md", f"A line in {Path(new) / 'CLAUDE.md'} that reads the first "
                           "folder's, so there is one to keep.", on=False))
    settings = [s for s in (*_SETTINGS, *_SETTINGS_DIRS) if (Path(old) / s).exists()]
    if settings:
        parts.append(_part("settings", "Settings, agents and skills", f"{', '.join(settings)}. What the new folder has "
                           "already stays as it is.", on=False,
                           warn="They go in the new folder itself; look before you commit them."))
    if not parts:
        stops.append(f"Claude Code keeps nothing about {old}.")


def _prompts() -> Iterator[dict[str, Any]]:
    try:
        with open(claude_home() / "history.jsonl", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def _choices(folder: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in _entries().items():
        if norm(key) == norm(folder) and isinstance(value, dict):
            out = _merged(out, {k: value[k] for k in _CHOICES if value.get(k)})
    return out


# ── doing it ────────────────────────────────────────────────────────────────


def apply(db: Any, action: str, old: str, new: str, chosen: list[str], files: list[str]) -> dict[str, Any]:
    """Do what `plan` said, with the parts the user ticked. The sync waits:
    it must not meet a project half moved."""
    with sessions.BUSY:
        look = plan(db, action, old, new)
        if not look["ok"]:
            raise MoveProblem(" ".join(look["stops"]))
        parts = {p["key"] for p in look["parts"] if p["must"] or (p["key"] in chosen and not p["locked"])}
        old, new = look["old"], look["new"]
        run = Run(action, old, new)
        run.meta["merged"] = look["merges"]
        steps = (_copy_steps if action == "copy" else _move_steps)(db, old, new, parts, files, run, look["by_hand"])
        for label, act in steps:
            try:
                said = act()
            except (MoveProblem, EditProblem, OSError) as exc:
                why = str(getattr(exc, "strerror", None) or exc).rstrip(".")
                run.meta["steps"].append({"label": label, "ok": False, "said": f"{why}."})
                run.meta["status"] = "stopped"
                break
            if said:
                run.meta["steps"].append({"label": label, "ok": True, "said": said})
            run.save()
        else:
            run.meta["status"] = "done"
        run.meta["left"] = _left(db, old, new) if action == "move" and run.meta["status"] == "done" else []
        run.save()
        _prune()
    return next(r for r in runs() if r["id"] == run.id)


def _move_steps(db: Any, old: str, new: str, parts: set[str], files: list[str], run: Run,
                by_hand: bool) -> list[tuple[str, Callable[[], str]]]:
    pairs = _pairs(db, old, new)

    def folder() -> str:
        there = Path(new)
        there.parent.mkdir(parents=True, exist_ok=True)
        if there.is_dir():
            there.rmdir()            # empty: plan looked, and rmdir refuses otherwise
        try:
            _retry(lambda: os.rename(old, new))
        except PermissionError:
            raise MoveProblem("Windows would not let go of the folder: something has it open - a terminal, an editor, an "
                              "Explorer window. Close it and try again. Nothing was changed") from None
        return f"Moved to {new}."

    def worktrees() -> str:
        if not Path(new, ".git", "worktrees").is_dir():
            return ""
        ran = subprocess.run(["git", "-C", new, "worktree", "repair"], capture_output=True, text=True, timeout=60,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "" if ran.returncode else "Its worktrees point at the new place."

    def logs() -> str:
        count = 0
        for a, b in pairs:
            source, target = logs_of(a), logs_of(b)
            if source.is_dir() and norm(str(source)) != norm(str(target)):
                if not target.exists():
                    _retry(lambda s=source, t=target: os.rename(s, t))
                else:
                    if (source / "memory").is_dir():
                        _join_memory(source / "memory", target / "memory", Path(a).name, run)
                        # Every file is in the new place, by its name or beside it.
                        kept = run.dir / "files" / f"memory-{log_name(a)[-40:]}"
                        shutil.copytree(source / "memory", kept, dirs_exist_ok=True)
                        shutil.rmtree(source / "memory")
                    for entry in list(source.iterdir()):
                        _retry(lambda e=entry, t=target: os.rename(e, t / e.name))
                    source.rmdir()
            for log in _logs_in(target):
                _point(log, run, lambda cwd: moved(cwd, old, new))
            count += len(list(target.glob("*.jsonl"))) if target.is_dir() else 0
        return f"{_n(count, 'conversation')} and Claude's memory are at the new place."

    def entry() -> str:
        edits = _entry_edits(old, new)
        if edits:
            run.keep(claude_json())
            claudeconf.save_all(claude_json(), edits)

        def one(row: dict[str, Any]) -> list[dict[str, Any]]:
            to = moved(str(row.get("project") or ""), old, new)
            return [row if to is None else {**row, "project": to}]

        prompts = _prompt_lines(one, run)
        return f"Its choices and {_n(prompts, 'prompt')} are under the new folder." if edits or prompts else ""

    def notebook() -> str:
        db.backup("pre-move")
        db.prune_backups(3, "pre-move")
        mine, theirs = _links(db, old, new)
        if "join" in parts and mine and theirs and mine["id"] != theirs["id"]:
            db.join_projects(int(theirs["id"]), int(mine["id"]))
        db.move_folder([(a, b, log_name(b), str(logs_of(a)), str(logs_of(b))) for a, b in pairs],
                       lambda path: moved(path, old, new))
        sessions.follow_moves(db)
        owner = _links(db, old, new)[1]
        return f"{owner['name']} reads its sessions from the new folder." if owner else ""

    def editors() -> str:
        edits = _editor_edits(old, new)
        for file, text in edits:
            run.write(file, text.encode("utf-8"))
        return f"{_n(len(edits), 'list')} of projects." if edits else ""

    def text() -> str:
        done, missed = _rewrite_mentions(files, old, new, pairs, run)
        return f"The new path is in {_n(done, 'file')}." + (f" Not changed: {', '.join(missed[:5])}." if missed else "")

    def memories() -> str:
        port = claudemem.worker()
        if not port:
            raise MoveProblem("claude-mem is not running any more")
        count, problem = claudemem.rename(port, Path(old).name, Path(new).name, dry=False)
        if problem:
            raise MoveProblem(f"claude-mem said no: {problem}")
        return f"{_n(count, 'note')} under the new name."

    # Sijil right after the folder's logs: those are the two a sync compares.
    steps: list[tuple[str, Callable[[], str]]] = []
    if not by_hand:
        steps += [("The folder", folder), ("git", worktrees)]
    steps += [("Conversations", logs), ("Claude Code", entry), ("Sijil", notebook)]
    if "editors" in parts:
        steps.append(("Editors", editors))
    if files:
        steps.append(("Files that mention it", text))
    if "cmem" in parts:
        steps.append(("claude-mem", memories))
    return steps


def _left(db: Any, old: str, new: str) -> list[str]:
    """Looked at after a move: what still points at the old place."""
    out = []
    if Path(old).exists():
        out.append(f"{old} is still there.")
    if any(under(p, old) for p in _entries()):
        out.append("Claude Code still has choices for the old place: a session may have written them back.")
    if any(under(cwd, old) for cwd in db.session_links()):
        out.append("Sijil still has a link to the old place.")
    if logs_of(old).is_dir() and norm(str(logs_of(old))) != norm(str(logs_of(new))):
        out.append("Claude Code still has conversations filed under the old place.")
    return out


def _copy_steps(db: Any, old: str, new: str, parts: set[str], files: list[str], run: Run,
                by_hand: bool) -> list[tuple[str, Callable[[], str]]]:
    source, target = logs_of(old), logs_of(new)

    def logs() -> str:
        count = 0
        for log in sorted(source.glob("*.jsonl")):
            if (target / log.name).exists():
                continue
            # Only the folder itself: one deeper inside it is still there.
            to = lambda cwd: new if norm(cwd) == norm(old) else None  # noqa: E731
            beside = source / log.stem           # its agents' logs and long outputs
            for file in sorted(beside.rglob("*")) if beside.is_dir() else []:
                if file.is_file():
                    goes = target / file.relative_to(source)
                    if file.suffix == ".jsonl":
                        _point(file, run, to, goes)
                    elif not goes.exists():
                        run.write(goes, file.read_bytes())
            _point(log, run, to, target / log.name)
            count += 1
        return f"{_n(count, 'conversation')} copied."

    def memory() -> str:
        return f"{_n(_join_memory(source / 'memory', target / 'memory', Path(old).name, run), 'file')} added."

    def prompts() -> str:
        have = {(r.get("timestamp"), r.get("sessionId"), str(r.get("display"))) for r in _prompts()
                if norm(str(r.get("project") or "")) == norm(new)}

        def one(row: dict[str, Any]) -> list[dict[str, Any]]:
            mine = norm(str(row.get("project") or "")) == norm(old)
            if not mine or (row.get("timestamp"), row.get("sessionId"), str(row.get("display"))) in have:
                return [row]
            return [row, {**row, "project": new}]

        run.meta["undo"].append({"op": "prompts", "had": [list(h) for h in have]})
        return f"{_n(_prompt_lines(one, run), 'prompt')} copied."

    def choices() -> str:
        key = next((k for k in _entries() if norm(k) == norm(new)), None) or new.replace("\\", "/")
        was = _entries().get(key)
        now = _merged(was if isinstance(was, dict) else {}, _choices(old))
        if now == was:
            return "All there already."
        run.keep(claude_json())
        claudeconf.save_all(claude_json(), [(["projects", key, k], v) for k, v in now.items()
                                            if not isinstance(was, dict) or was.get(k) != v])
        fields = {k: (was or {}).get(k) for k in _CHOICES if (was or {}).get(k) != now.get(k)}
        run.meta["undo"].append({"op": "choices", "key": key, "was": fields, "new": {k: now[k] for k in fields},
                                 "made": was is None})
        return "Added to the new folder's."

    def claude_md() -> str:
        file = Path(new) / "CLAUDE.md"
        have = file.read_text(encoding="utf-8", errors="surrogateescape") if file.is_file() else ""
        lines = []
        for doc in (Path(old) / "CLAUDE.md", Path(old) / ".claude" / "CLAUDE.md"):
            if doc.is_file():
                try:
                    at = os.path.relpath(doc, new)
                except ValueError:
                    at = str(doc)
                at = "@" + at.replace("\\", "/").replace(" ", "\\ ")
                if at not in {x.strip() for x in have.splitlines()}:
                    lines.append(at)
        if not lines:
            return "It reads it already."
        block = f"Instructions from `{Path(old).name}`:\n\n" + "\n".join(lines) + "\n"
        run.write(file, ((have.rstrip() + "\n\n" if have.strip() else "") + block).encode("utf-8", "surrogateescape"))
        return "It reads the first folder's."

    def settings() -> str:
        count, skipped = 0, []
        for name in _SETTINGS:
            a, b = claudeconf.load(Path(old) / name), claudeconf.load(Path(new) / name)
            if not a["exists"] or not a["ok"] or not b["ok"]:
                if a["exists"]:
                    skipped.append(name)
                continue
            now = _merged(b["data"], a["data"])
            if now != b["data"]:
                run.write(Path(new) / name, (json.dumps(now, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
                count += 1
        for name in _SETTINGS_DIRS:
            base = Path(old) / name
            for file in sorted(base.rglob("*")) if base.is_dir() else []:
                goes = Path(new) / name / file.relative_to(base)
                if file.is_file() and not goes.exists():
                    run.write(goes, file.read_bytes())
                    count += 1
        return f"{_n(count, 'file')}." + (f" Not readable, left out: {', '.join(skipped)}." if skipped else "")

    every = (("logs", "Conversations", logs), ("memory", "Memory", memory), ("prompts", "Prompts", prompts),
             ("choices", "Choices", choices), ("claude_md", "CLAUDE.md", claude_md),
             ("settings", "Settings, agents and skills", settings))
    return [(label, act) for key, label, act in every if key in parts]


# ── taking a copy back ──────────────────────────────────────────────────────


def undo(run_id: str) -> list[str]:
    """Take a copy back. A file changed since - a conversation that went on
    in the new folder - stays, and is named."""
    file = RUNS / run_id / "run.json"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id) or not file.is_file():
        raise MoveProblem("That copy is not in the list any more.")
    with sessions.BUSY:
        meta = json.loads(file.read_text(encoding="utf-8"))
        if meta["action"] != "copy" or meta["status"] == "undone":
            raise MoveProblem("Only a copy can be taken back; a move is moved back.")
        new = meta["new"]
        if any(norm(s["cwd"]) == norm(new) for s in _open_in(new)):
            raise MoveProblem(f"Claude is open in {new}. Close it first.")
        stayed: list[str] = []
        run = Run.__new__(Run)
        run.id, run.dir, run.meta = run_id, RUNS / run_id, {**meta, "undo": []}
        for op in reversed(meta["undo"]):
            path = Path(op.get("path") or ".")
            if op["op"] == "folder":
                if path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
            elif op["op"] == "file":
                if not path.exists():
                    continue
                if _digest(path) != op["sha"]:
                    stayed.append(str(path))
                elif op["was"]:
                    if Path(op["was"]).is_file():
                        shutil.copy2(op["was"], path)
                    else:
                        stayed.append(str(path))
                else:
                    path.unlink()
            elif op["op"] == "prompts":
                had = {tuple(h) for h in op["had"]}
                mine = {(r.get("timestamp"), r.get("sessionId"), str(r.get("display"))) for r in _prompts()
                        if norm(str(r.get("project") or "")) == norm(meta["old"])}

                def one(row: dict[str, Any]) -> list[dict[str, Any]]:
                    key = (row.get("timestamp"), row.get("sessionId"), str(row.get("display")))
                    copied = norm(str(row.get("project") or "")) == norm(new) and key in mine and key not in had
                    return [] if copied else [row]

                _prompt_lines(one, run)
            elif op["op"] == "choices":
                now = _entries().get(op["key"])
                if isinstance(now, dict):
                    edits = [(["projects", op["key"], k], REMOVE if v is None else v)
                             for k, v in op["was"].items() if now.get(k) == op["new"][k]]
                    if op["made"] and all(k in op["new"] and now[k] == op["new"][k] for k in now):
                        edits = [(["projects", op["key"]], REMOVE)]
                    if edits:
                        claudeconf.save_all(claude_json(), edits)
        meta["status"], meta["left"] = "undone", [f"{p} was changed since, so it stays." for p in stayed]
        file.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    return meta["left"]
