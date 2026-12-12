"""Read Claude Code's memory files and each project's own markdown docs.

Nothing here is ever written or stored.

Claude keeps what it remembers as plain markdown in a few well-known places:
a global `CLAUDE.md`, one per project, and - where the file-based memory tool
is in use - a `memory/` folder of one-fact-per-file notes behind a `MEMORY.md`
index. A project keeps its own documentation the same way: a README, a `docs/`
folder, design notes. Sijil shows both, side by side, so the user can read what
Claude carries into a session and what the project says about itself without
opening an editor.

The deliberate omission is the database. These files belong to Claude and to
the projects, they change under us, and a copy in `sijil.db` would be a stale
second truth the user would then have to reconcile. Every read goes to disk,
every time.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Optional

from .sessions import claude_dir, is_internal, projects_dir

# Reading is capped rather than streamed: these are notes meant for a prompt,
# so anything past this is a runaway file and not something to render anyway.
MAX_BYTES = 512 * 1024
# What a memory file or a doc can be. Nothing else in these folders is offered.
SUFFIXES = (".md", ".markdown")

# Folders a project's docs are never in. Dependencies and build output are
# full of vendored READMEs - one web project alone would list every package it installed.
DOC_SKIP_DIRS = {
    "node_modules", "__pycache__", "venv", "env", "build", "dist", "out", "target",
    "bin", "obj", "vendor", "Pods", "DerivedData", "site-packages", "coverage",
    "android", "ios", "windows", "linux", "macos", "web-build",
}
# A folder named like build output (`report-out`, `test_out`) holds what a
# tool wrote, not what anyone wrote about the project: megabytes of dated
# reports can sit there, and every search found each of them.
_OUTPUT_DIR = re.compile(r"[-_]out(put)?$", re.IGNORECASE)
# A walk that finds more than this is walking something that is not docs.
DOC_LIMIT = 300
DOC_DEPTH = 5
# The doc listing of a folder, reused for this long. Opening the panel and
# searching it straight after would otherwise walk every project twice.
DOC_CACHE_SECONDS = 60.0
_doc_cache: dict[str, tuple[float, list[Path]]] = {}


def _read(path: Path) -> str:
    try:
        with path.open("rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
    except OSError:
        return ""
    clipped = len(raw) > MAX_BYTES
    text = raw[:MAX_BYTES].decode("utf-8", "replace")
    if clipped:
        text += "\n\n… truncated: this file is larger than 512 KB."
    return text


def _stat(path: Path) -> tuple[int, float]:
    try:
        st = path.stat()
        return st.st_size, st.st_mtime
    except OSError:
        return 0, 0.0


def _describe(text: str) -> str:
    """The one line worth showing in a list: a memory file's `description:`.

    Files written by the memory tool carry YAML frontmatter; everything else
    falls back to its first heading or first real line.
    """
    head = text[:1200]
    match = re.search(r"^description:\s*(.+)$", head, re.MULTILINE)
    if match:
        return match.group(1).strip().strip("\"'")[:160]
    for line in head.splitlines():
        line = line.strip()
        if not line or line in ("---",) or line.startswith(("name:", "metadata:", "type:")):
            continue
        return line.lstrip("# ").strip()[:160]
    return ""


def _entry(path: Path, kind: str, label: str, group: str) -> dict[str, Any]:
    size, mtime = _stat(path)
    return {
        "path": str(path),
        "name": path.name,
        "label": label,
        "kind": kind,        # global | project | index | note | doc
        "group": group,      # the heading it files under in the UI
        # Which half of a group it belongs to: the project's own files, or
        # what Claude keeps about the project. They answer different questions
        # and the panel draws them as two lists, not one.
        "section": {"global": "global", "index": "memory", "note": "memory"}.get(kind, "files"),
        "folder": "",        # a doc's folder inside the project, "" at its root
        "size": size,
        "updated_at": mtime,
        "exists": size > 0 or path.is_file(),
    }


def _decode_folder(folder: str) -> str:
    r"""Claude's project folder names are the cwd with separators mangled.

    `C--Code-tidepool` came from `C:\Code\tidepool`. The mangling
    is lossy - a folder whose real name contains a dash or an underscore is
    indistinguishable from a separator - so this is only ever used as a label,
    never as a path, and only when no known working directory matches.
    """
    if re.match(r"^[A-Za-z]--", folder):
        return folder[0].upper() + ":\\" + folder[3:].replace("-", "\\")
    return folder.replace("-", "/")


def _mangle(cwd: str) -> str:
    r"""The folder name Claude gives a working directory.

    Every character that is not a letter or a digit becomes a dash - not just
    the separators. `C:\Code\pantry\web_app` is filed under
    `C--Code-pantry-web-app`, and a version of this that only
    replaced `\ / :` never matched it: the memory folder fell through to
    `_decode_folder`, came out as `...\web\app`, and the panel listed the
    same project twice - once as `web_app` for its CLAUDE.md and once as
    `app` for its notes.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def _memory_dirs(known: Optional[list[str]] = None) -> list[tuple[str, Path]]:
    r"""Every `memory/` folder Claude keeps, labelled by the project it serves.

    A working directory the caller already knows about is used verbatim as the
    label. Without that the folder name has to be un-mangled, which is a guess:
    it puts `C:\Foo\my-app` and `C:\Foo\my\app` in the same place. Guessing
    only where there is nothing better keeps the common case exact - and keeps
    a project's own CLAUDE.md filed under the same heading as its notes.
    """
    by_folder: dict[str, str] = {}
    for cwd in known or []:
        # Claude's own spelling of the folder, and a case-folded one: the drive
        # letter in a recorded cwd is not always the case Claude used.
        by_folder.setdefault(_mangle(cwd), cwd)
        by_folder.setdefault(_mangle(cwd).lower(), cwd)
    found: list[tuple[str, Path]] = []
    root = projects_dir()
    if root.is_dir():
        for child in sorted(root.iterdir()):
            memory = child / "memory"
            if memory.is_dir():
                label = (by_folder.get(child.name) or by_folder.get(child.name.lower())
                         or _decode_folder(child.name))
                found.append((label, memory))
    shared = claude_dir() / "memory"
    if shared.is_dir():
        found.append(("Shared", shared))
    return found


def _walk_docs(base: Path) -> list[Path]:
    """The markdown files a project keeps about itself, cached briefly.

    Dependencies, build output and anything hidden are skipped, and the walk
    stops at a depth and a count - a project's docs are near its root, and a
    walk that keeps finding markdown past that is inside something vendored.
    """
    key = str(base).lower()
    cached = _doc_cache.get(key)
    now = time.time()
    if cached and now - cached[0] < DOC_CACHE_SECONDS:
        return cached[1]
    found: list[Path] = []
    base_depth = len(base.parts)
    for dirpath, dirnames, filenames in os.walk(base):
        here = Path(dirpath)
        if len(here.parts) - base_depth >= DOC_DEPTH:
            dirnames[:] = []
        dirnames[:] = sorted(d for d in dirnames
                             if d not in DOC_SKIP_DIRS and not d.startswith(".")
                             and not _OUTPUT_DIR.search(d))
        for name in sorted(filenames):
            if name.lower().endswith(SUFFIXES):
                found.append(here / name)
        if len(found) >= DOC_LIMIT:
            break
    _doc_cache[key] = (now, found[:DOC_LIMIT])
    return found[:DOC_LIMIT]


def _rel(path: Path, base: Path) -> str:
    """`path` inside `base`, with forward slashes. String work: a walk's
    paths all start with its base, and `Path.relative_to` cost 0.4 s a
    search over a few thousand files."""
    full, root = str(path), str(base).rstrip("\\/")
    if full[:len(root)].lower() == root.lower() and full[len(root):len(root) + 1] in ("\\", "/"):
        return full[len(root) + 1:].replace("\\", "/")
    return str(path.relative_to(base)).replace("\\", "/")


def _doc_rank(path: Path, base: Path) -> tuple[int, str]:
    """README and friends first, then the root, then `docs/`, then the rest."""
    rel = _rel(path, base)
    parts = rel.split("/")
    stem = path.stem.lower()
    first = 0 if stem in ("readme", "context", "architecture", "features", "roadmap") else 1
    depth = len(parts)
    in_docs = parts[0].lower() in ("docs", "doc", "documentation") if depth > 1 else False
    return (first * 10 + (0 if depth == 1 else 1 if in_docs else 2), rel.lower())


def survey(project_dirs: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    """Everything Claude remembers and every project's docs, as files to open.

    `project_dirs` are the working directories session sync knows about, each
    `{"cwd", "project_id", "project_name"}`. They are what makes the list follow
    the user's real projects rather than guessing at the filesystem - and what
    lets a group carry the Sijil project's name, so a project is called by its Sijil name here too.
    """
    files: list[dict[str, Any]] = []
    home = claude_dir()
    dirs = [d for d in (project_dirs or []) if d.get("cwd")]
    meta = {d["cwd"]: d for d in dirs}

    for name in ("CLAUDE.md", "CLAUDE.local.md"):
        path = home / name
        if path.is_file():
            files.append(_entry(path, "global", name, "Global"))

    seen: set[str] = set()
    for info in dirs:
        base = Path(info["cwd"])
        if not base.is_dir() or is_internal(str(base)):
            continue
        for candidate in (base / "CLAUDE.md", base / ".claude" / "CLAUDE.md",
                          base / "CLAUDE.local.md"):
            key = str(candidate).lower()
            if candidate.is_file() and key not in seen:
                seen.add(key)
                files.append(_entry(candidate, "project", candidate.name, str(base)))
        docs = sorted(_walk_docs(base), key=lambda p: _doc_rank(p, base))
        for path in docs:
            key = str(path).lower()
            if key in seen:
                continue
            seen.add(key)
            rel = _rel(path, base)
            item = _entry(path, "doc", rel, str(base))
            item["folder"] = rel.rsplit("/", 1)[0] if "/" in rel else ""
            files.append(item)

    for label, memory in _memory_dirs([d["cwd"] for d in dirs]):
        index = memory / "MEMORY.md"
        if index.is_file():
            files.append(_entry(index, "index", "MEMORY.md", label))
        for path in sorted(memory.glob("*")):
            if path.is_file() and path.suffix.lower() in SUFFIXES and path.name != "MEMORY.md":
                files.append(_entry(path, "note", path.name, label))

    groups: dict[str, dict[str, Any]] = {}
    for item in files:
        info = meta.get(item["group"], {})
        bucket = groups.setdefault(item["group"], {
            "name": item["group"], "files": [], "notes": 0, "docs": 0, "updated_at": 0.0,
            "project_id": info.get("project_id") or 0,
            "project_name": info.get("project_name") or "",
        })
        bucket["files"].append(item)
        bucket["notes"] += 1 if item["kind"] in ("note", "index") else 0
        bucket["docs"] += 1 if item["kind"] == "doc" else 0
        # A doc's mtime is when someone last edited the README; ordering by it
        # would float an old project to the top because a file was touched.
        # The group is as fresh as what Claude last wrote into it.
        if item["kind"] != "doc":
            bucket["updated_at"] = max(bucket["updated_at"], item["updated_at"])

    ordered = sorted(groups.values(), key=lambda g: (-g["updated_at"], g["name"]))
    return {
        "groups": ordered,
        "total": len(files),
        "notes": sum(g["notes"] for g in ordered),
        "docs": sum(g["docs"] for g in ordered),
        "root": str(home),
        "scanned_at": time.time(),
    }


def _memory_dir_for(cwd: str) -> Optional[Path]:
    """Claude's `memory/` folder for one working directory, if it keeps one."""
    root = projects_dir()
    for name in (_mangle(cwd), _mangle(cwd).lower()):
        folder = root / name / "memory"
        if folder.is_dir():
            return folder
    if root.is_dir():
        low = _mangle(cwd).lower()
        for child in root.iterdir():
            if child.name.lower() == low and (child / "memory").is_dir():
                return child / "memory"
    return None


def _memory_files(folder: Path, group: str) -> list[dict[str, Any]]:
    out = []
    index = folder / "MEMORY.md"
    if index.is_file():
        out.append(_entry(index, "index", "MEMORY.md", group))
    for path in sorted(folder.glob("*")):
        if path.is_file() and path.suffix.lower() in SUFFIXES and path.name != "MEMORY.md":
            out.append(_entry(path, "note", path.name, group))
    return out


# What else Claude Code reads from a `.claude` folder (3.8): path-scoped
# rules, subagents, slash commands and skills. Each is markdown, written by
# the user for Claude, and none of it is a doc of the project's - the docs
# walk skips every hidden folder. (folder, pattern, the heading it goes under)
_CLAUDE_SETUP = (("rules", "**/*.md", "Rules"), ("agents", "*.md", "Agents"),
                 ("commands", "**/*.md", "Slash commands"), ("skills", "*/SKILL.md", "Skills"))
_SETUP_MAX = 60


def _setup_files(root: Path, group: str) -> list[dict[str, Any]]:
    """The rules, agents, commands and skills in one `.claude` folder."""
    out: list[dict[str, Any]] = []
    for folder, pattern, heading in _CLAUDE_SETUP:
        where = root / folder
        if not where.is_dir():
            continue
        for path in sorted(where.glob(pattern))[:_SETUP_MAX]:
            if not path.is_file():
                continue
            # A skill is its folder's name; the rest by their path in the folder.
            label = (path.parent.name if folder == "skills"
                     else str(path.relative_to(where)).replace("\\", "/"))
            item = _entry(path, "setup", label, group)
            item["section"] = "memory"
            item["folder"] = heading
            out.append(item)
    return out


def place_files(cwds: list[str]) -> dict[str, Any]:
    """One place's files, split the way its two tabs show them.

    `docs` is the markdown a project keeps about itself; `memory` is what
    Claude reads or writes about it - the CLAUDE.md files it loads and the
    notes in its memory folder. With no working directories this is General,
    whose memory is the global CLAUDE.md and the shared memory folder.
    """
    docs: list[dict[str, Any]] = []
    mem: list[dict[str, Any]] = []
    if not cwds:
        home = claude_dir()
        for name in ("CLAUDE.md", "CLAUDE.local.md"):
            if (home / name).is_file():
                mem.append(_entry(home / name, "global", name, "Global"))
        if (home / "memory").is_dir():
            mem += _memory_files(home / "memory", "Shared")
        mem += _setup_files(home, "Global")
        return {"docs": docs, "memory": mem}
    seen: set[str] = set()
    for cwd in cwds:
        base = Path(cwd)
        if not base.is_dir():
            continue
        for candidate in (base / "CLAUDE.md", base / ".claude" / "CLAUDE.md",
                          base / "CLAUDE.local.md"):
            key = str(candidate).lower()
            if candidate.is_file() and key not in seen:
                seen.add(key)
                rel = _rel(candidate, base)
                mem.append(_entry(candidate, "project", rel, cwd))
        for path in sorted(_walk_docs(base), key=lambda p: _doc_rank(p, base)):
            key = str(path).lower()
            if key in seen:
                continue
            seen.add(key)
            rel = _rel(path, base)
            item = _entry(path, "doc", rel, cwd)
            item["folder"] = rel.rsplit("/", 1)[0] if "/" in rel else ""
            docs.append(item)
        folder = _memory_dir_for(cwd)
        if folder:
            mem += _memory_files(folder, cwd)
        mem += [f for f in _setup_files(base / ".claude", cwd)
                if f["path"].lower() not in seen]
    return {"docs": docs, "memory": mem}


# Each file's text, lower-cased and as UTF-8 bytes, by path - kept while its
# size and mtime stay the same. A search read and lower-cased every file
# (thousands of them) on every pause in typing: 1-2 s of Python
# holding the GIL, so whatever was opened from Search Everywhere next waited
# behind the searches for half-typed words. Bytes, not str: one byte a
# character, where a str with a single "—" in it takes two.
_low_cache: dict[str, tuple[int, float, bytes]] = {}
# The file list a search walks, reused for a moment: typing asks again on
# every pause, and the walk alone stats every file.
SURVEY_SECONDS = 10.0
_survey_cache: dict[tuple[str, ...], tuple[float, dict[str, Any]]] = {}


def _low(item: dict[str, Any]) -> bytes:
    key = item["path"]
    hit = _low_cache.get(key)
    if hit and hit[0] == item["size"] and hit[1] == item["updated_at"]:
        return hit[2]
    low = _read(Path(key)).lower().encode("utf-8")
    _low_cache[key] = (item["size"], item["updated_at"], low)
    return low


def terms_of(query: str) -> tuple[list[str], list[str]]:
    """The words a file must hold and the ones it must not - the search box's
    rules everywhere in Sijil: every word, "a phrase" in quotes, -word to
    leave out. Single characters are ignored."""
    want: list[str] = []
    avoid: list[str] = []
    for quoted, bare in re.findall(r'"([^"]+)"|(\S+)', query or ""):
        term = (quoted or bare).strip().lower()
        target = want
        if not quoted and term.startswith("-") and len(term) > 1:
            term, target = term[1:], avoid
        if len(term) > 1:
            target.append(term)
    return want, avoid


def match(item: dict[str, Any], query: str, label: str = "") -> Optional[dict[str, Any]]:
    """`item` with its `hits` and first three matching `lines` when its text
    or its name holds every wanted term and none to leave out, else None."""
    want, avoid = terms_of(query)
    if not want:
        return None
    low = _low(item)
    name = (label or item["label"]).lower()
    wanted = [t.encode("utf-8") for t in want]
    if not all(w in low or t in name for w, t in zip(wanted, want)):
        return None
    if any(t.encode("utf-8") in low or t in name for t in avoid):
        return None
    lines: list[str] = []
    text = _read(Path(item["path"]))
    for line in text.splitlines():
        flat = line.lower()
        if any(t in flat for t in want):
            lines.append(line.strip()[:220])
            if len(lines) >= 3:
                break
    return {**item, "hits": sum(low.count(w) for w in wanted), "lines": lines}


def grep_files(files: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """The files among `files` holding every word of `query`, with the lines."""
    if not terms_of(query)[0]:
        return files
    out = [m for m in (match(item, query) for item in files) if m]
    out.sort(key=lambda f: -f["hits"])
    return out


def _survey_for_search(project_dirs: Optional[list[dict[str, Any]]]) -> dict[str, Any]:
    key = tuple(sorted(f"{d.get('cwd')}|{d.get('project_id')}" for d in project_dirs or []))
    now = time.time()
    hit = _survey_cache.get(key)
    if hit and now - hit[0] < SURVEY_SECONDS:
        return hit[1]
    found = survey(project_dirs)
    _survey_cache.clear()
    _survey_cache[key] = (now, found)
    return found


def search(query: str, project_dirs: Optional[list[dict[str, Any]]] = None,
           limit: int = 200) -> dict[str, Any]:
    """Every file whose name or text holds all the words, with where they are.

    Case-insensitive and substring - a few thousand small files, scanned in
    memory once each file's text is cached, so it needs no index to go stale.
    A file matches when it contains *every* term and none after a `-`; the
    lines returned are the ones that hold any of them, which is what the list
    shows under each file.
    """
    if not terms_of(query)[0]:
        return {"query": query, "files": [], "total": 0, "hits": 0}
    found: list[dict[str, Any]] = []
    for group in _survey_for_search(project_dirs)["groups"]:
        for item in group["files"]:
            hit = match(item, query, f"{group['name']} {item['label']}")
            if hit:
                found.append({**hit, "project_name": group.get("project_name", "")})
    # Most hits first: the file that talks about the thing, not the one that
    # mentions it in passing.
    found.sort(key=lambda f: (-f["hits"], f["label"].lower()))
    return {"query": query, "files": found[:limit], "total": len(found),
            "hits": sum(f["hits"] for f in found)}


def read(path: str, roots: Optional[list[str]] = None, read_text: bool = True) -> dict[str, Any]:
    """One memory file or doc, verbatim.

    The path has to be inside Claude's own directory, or be a markdown file
    inside one of the working directories session sync knows about. A user
    cannot type a path here - the UI only ever sends one back that `survey`
    handed it - but the check is what keeps a route that takes a filename from
    being a way to read the rest of the disk. Project folders are held to
    markdown only: they hold `.env` files and keys, and nothing here needs them.
    """
    target = Path(path).expanduser()
    try:
        target = target.resolve(strict=True)
        home = claude_dir().resolve()
    except OSError:
        raise ValueError("That file is no longer there.")
    allowed = home in target.parents
    if not allowed and target.suffix.lower() in SUFFIXES:
        for root in roots or []:
            try:
                base = Path(root).resolve()
            except OSError:
                continue
            if base in target.parents:
                allowed = True
                break
    if not allowed:
        raise ValueError("Sijil only reads files inside Claude's own folder and"
                         " the markdown in your project folders.")
    if not target.is_file():
        raise ValueError("That file is no longer there.")
    if not read_text:
        return {"path": str(target), "name": target.name}
    text = _read(target)
    size, mtime = _stat(target)
    return {
        "path": str(target),
        "name": target.name,
        "text": text,
        "description": _describe(text),
        "size": size,
        "updated_at": mtime,
    }
