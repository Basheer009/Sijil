"""What is still kept about a folder that is gone (3.16): looked at first,
then deleted part by part, only what the user ticked.

Three programs keep something: Claude Code (the conversations, its memory,
and what it remembers of the folder), claude-mem (what its observer noted)
and Sijil itself. `look` says what each has, with enough of it to recognise;
`clean` deletes the parts that were chosen. Nothing here decides for the user.

claude-mem is asked to delete through its own API and never written to: its
database has a search index, sync records and media that go with a session.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Optional

from . import claudeconf, claudemem, mcpapi
from .claudeconf import claude_home, claude_json, norm
from .jsonedit import REMOVE, EditProblem

# How much of each part is shown before it is deleted, and of one file.
SHOWN = 200
TEXT = 12_000
# Parts that are the user's notebook, not something left behind: a folder
# with only these has nothing more to clean, and leaves the list.
OWN = ("turns", "project")
_UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)


def _line(text: str, limit: int = 140) -> str:
    return " ".join((text or "").split())[:limit]


def _n(count: int, word: str) -> str:
    return f"{count:,} {word}{'' if count == 1 else 's'}"


# ── Claude Code ─────────────────────────────────────────────────────────────


def _logs(path: str) -> Path:
    return claude_home() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", path)


def _conversations(path: str) -> list[Path]:
    logs = _logs(path)
    return sorted(logs.glob("*.jsonl"), key=lambda f: -f.stat().st_mtime) if logs.is_dir() else []


def _memory(path: str) -> list[Path]:
    folder = _logs(path) / "memory"
    return sorted(f for f in folder.rglob("*") if f.is_file()) if folder.is_dir() else []


def _entries(path: str) -> dict[str, Any]:
    """The folder's entries in `~/.claude.json`, by the key as written."""
    projects = claudeconf.load(claude_json())["data"].get("projects")
    return {k: v for k, v in (projects if isinstance(projects, dict) else {}).items() if norm(k) == norm(path)}


def _prompts(path: str) -> list[dict[str, Any]]:
    """The prompts typed there, newest first - Claude Code's up-arrow list."""
    out = []
    try:
        with open(claude_home() / "history.jsonl", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"project"' not in line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and norm(str(row.get("project") or "")) == norm(path):
                    out.append(row)
    except OSError:
        pass
    return out[::-1]


def _forget_prompts(path: str) -> None:
    """Take the folder's prompts out of `history.jsonl`, every other line as
    it was. Read again when a session added one meanwhile."""
    file = claude_home() / "history.jsonl"
    for _ in range(5):
        try:
            raw = file.read_bytes()
        except FileNotFoundError:
            return
        kept = []
        for line in raw.splitlines(keepends=True):
            try:
                row = json.loads(line)
                mine = isinstance(row, dict) and norm(str(row.get("project") or "")) == norm(path)
            except ValueError:
                mine = False
            if not mine:
                kept.append(line)
        new = b"".join(kept)
        if new == raw:
            return
        temp = file.with_name(f"history.sijil-{os.getpid()}.tmp")
        temp.write_bytes(new)
        if file.stat().st_size == len(raw):
            os.replace(temp, file)
            return
        temp.unlink(missing_ok=True)
        time.sleep(0.2)
    raise EditProblem("a running session keeps writing to Claude Code's list of prompts")


def _remove(target: Path, inside: Path) -> None:
    """Delete a file or a folder that is really inside `inside` - never
    through a link that leads somewhere else."""
    if not os.path.lexists(target):
        return
    if target.is_symlink() or target.is_junction() or inside.resolve() not in target.resolve().parents:
        raise EditProblem(f"{target} is a link to somewhere else")
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()


def _forget_conversations(path: str) -> None:
    home, logs = claude_home(), _logs(path)
    if not logs.is_dir():
        return
    ids = {f.stem for f in logs.glob("*.jsonl")} | {f.name for f in logs.iterdir() if _UUID.match(f.name)}
    for entry in list(logs.iterdir()):
        if entry.name != "memory":
            _remove(entry, home / "projects")
    # What Claude Code keeps per session elsewhere: the files `claude purge`
    # names, and the older to-do lists.
    for sid in ids:
        if _UUID.match(sid):
            for place in ("tasks", "file-history", "session-env"):
                _remove(home / place / sid, home / place)
            for todo in (home / "todos").glob(f"{sid}*"):
                _remove(todo, home / "todos")


def _tidy(path: str) -> None:
    """The folder of logs itself, once nothing is in it."""
    logs = _logs(path)
    if logs.is_dir() and not any(logs.iterdir()):
        logs.rmdir()


# ── looking ─────────────────────────────────────────────────────────────────


def noted(folders: list[str], db: Any) -> dict[str, dict[str, Any]]:
    """claude-mem's notes of each folder that is gone (`claudemem.of_folders`)."""
    if not claudemem.available():
        return {}
    projects = claudeconf.load(claude_json())["data"].get("projects")
    known = [*(projects if isinstance(projects, dict) else {}), *db.session_links()]
    return claudemem.of_folders(folders, known, db.claude_session_folders())


def turns(path: str, db: Any) -> list[dict[str, Any]]:
    """What Sijil holds of the sessions that ran in this folder."""
    return db.turns_of_sessions(sid for sid, cwd in db.claude_session_folders().items() if norm(cwd) == norm(path))


def _there(cwd: str) -> bool:
    """Whether a folder is, or may be, on disk: a drive not connected counts."""
    path = Path(cwd)
    return path.is_dir() or bool(path.anchor and not Path(path.anchor).exists())


def _part(key: str, owner: str, label: str, about: str, items: list[dict[str, Any]], count: int,
          **more: Any) -> dict[str, Any]:
    return {"key": key, "owner": owner, "label": label, "about": about, "items": items[:SHOWN],
            "more": max(0, count - min(len(items), SHOWN)), "count": count, "warn": "", "locked": "", **more}


def look(gone: dict[str, Any], db: Any) -> list[dict[str, Any]]:
    """Everything kept about one folder that is gone, part by part."""
    path = gone["path"]
    out: list[dict[str, Any]] = []
    shared = ("Claude Code files these with another folder's that is still there, so they are left alone."
              if gone["shared"] else "")

    logs = _conversations(path)
    if logs:
        known = db.claude_session_titles(f.stem for f in logs)
        items, unfiled = [], 0
        for f in logs:
            here = f.stem in known
            unfiled += not here
            items.append({"title": known.get(f.stem) or _first_prompt(f) or f.stem, "at": f.stat().st_mtime,
                          "note": "in Sijil" if here else "not in Sijil"})
        out.append(_part("conversations", "Claude Code", "Conversations",
                         "The session logs. Without them claude --resume has nothing to open.", items, len(items),
                         bytes=sum(f.stat().st_size for f in logs), locked=shared,
                         warn=f"{_n(unfiled, 'conversation')} not in Sijil: nothing of "
                              f"{'it' if unfiled == 1 else 'them'} will be left." if unfiled else ""))
    memory = _memory(path)
    if memory:
        base = _logs(path) / "memory"
        out.append(_part("memory", "Claude Code", "Memory", "What Claude wrote down about the project, for its next session.",
                         [{"title": str(f.relative_to(base)), "at": f.stat().st_mtime, "note": "",
                           "text": f.read_text(encoding="utf-8", errors="replace")[:TEXT]} for f in memory[:SHOWN]],
                         len(memory), bytes=sum(f.stat().st_size for f in memory), locked=shared))
    entries, prompts = _entries(path), _prompts(path)
    if entries or prompts:
        own = sorted({k for e in entries.values() if isinstance(e, dict)
                      for k in ("mcpServers", "allowedTools", "disabledMcpServers") if e.get(k)})
        about = "The prompts typed there, that the folder is trusted, and the choices made in it." if prompts \
            else "That the folder is trusted, and the choices made in it."
        out.append(_part("entry", "Claude Code", "What it remembers of the folder", about,
                         [{"title": _line(str(p.get("display") or "")) or "(empty)",
                           "at": float(p.get("timestamp") or 0) / 1000, "note": ""} for p in prompts[:SHOWN]],
                         len(prompts), unit="prompt", note=f"Its own {', '.join(own)} too." if own else ""))

    mem = noted([path], db).get(norm(path))
    if mem and (mem["observations"] or mem["summaries"]):
        total = mem["observations"] + mem["summaries"]
        locked = "" if claudemem.worker() else "claude-mem is not running. It starts with a Claude Code session; look again then."
        name = Path(path).name
        same = " ".join(s for s in (
            f"{mem['same']} has the same name, and claude-mem shows these there too." if mem["same"] else "",
            f"{_n(mem['unsure'], 'more session')} filed under {name} could be another folder's, so "
            f"{'it is' if mem['unsure'] == 1 else 'they are'} left alone." if mem["unsure"] else "",
            f"{_n(sum(mem['merged'].values()), 'more note')} merged into {' and '.join(sorted(mem['merged']))} stay there."
            if mem["merged"] else "") if s)
        out.append(_part("cmem", "claude-mem", "What it noted", f"Its observations and summaries of {_n(mem['sessions'], 'session')}.",
                         mem["items"], total, unit="note", locked=locked, note=same))

    project = db.project(gone["project_id"]) if gone["project_id"] else None
    filed = turns(path, db)
    alive = [r["cwd"] for r in db.session_links().values()
             if project and r["project_id"] == project["id"] and r["linked"] and r["cwd"] and _there(r["cwd"])]
    if gone["linked"] and project:
        out.append(_part("link", "Sijil", f"Its link to {project['name']}",
                         "So the folder is not waited for any more. Everything in the project stays.", [], 0))
    if filed:
        out.append(_part("turns", "Sijil", "Its sessions", "What you asked there and what Claude answered, as Sijil keeps it.",
                         [{"title": _line(r["prompt"] or r["head"]), "at": r["occurred_at"], "note": r["project_name"]}
                          for r in filed[:SHOWN]], len(filed), unit="turn",
                         warn=("" if logs else "Claude Code's own logs of them are gone already, so this is the only copy.")
                         + (f" {project['name']} is still worked in, and they are part of its past." if alive else "")))
    if project:
        if not alive:
            n = db.export_counts(project["id"])
            holds = [_n(n[k], w) for k, w in (("history", "turn"), ("notes", "note"), ("todos", "todo"),
                                              ("commands", "command"), ("media", "picture")) if n[k]]
            titles = db.notes(project_id=project["id"])["items"] + db.notes(project_id=project["id"], archived=True)["items"]
            out.append(_part("project", "Sijil", f"The whole project {project['name']}",
                             (f"With {', '.join(holds)}" if holds else "It is empty") + ". No folder that is still there feeds it.",
                             [{"title": x["title"] or _line(x["body"], 90) or "Untitled", "at": x["updated_at"],
                               "note": "note", "text": x["body"]} for x in titles], len(titles), unit="note",
                             warn="Notes and todos you wrote go with it." if n["notes"] or n["todos"] else ""))
    return out


def _first_prompt(log: Path) -> str:
    """A title for a conversation Sijil never filed: the first thing asked."""
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i > 60:
                    break
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                said = (row.get("message") or {}).get("content") if row.get("type") == "user" else None
                if isinstance(said, list):
                    said = next((b.get("text") for b in said if isinstance(b, dict) and b.get("type") == "text"), "")
                if isinstance(said, str) and said.strip() and not said.lstrip().startswith("<"):
                    return _line(said)
    except (OSError, AttributeError):
        pass
    return ""


# ── deleting ────────────────────────────────────────────────────────────────


def clean(gone: dict[str, Any], parts: list[str], db: Any) -> list[str]:
    """Delete the chosen parts of one folder that is gone. Returns what could
    not be done, in words; the rest is done."""
    path = gone["path"]
    here = {p["key"]: p for p in look(gone, db)}
    chosen = [p for p in parts if p in here and not here[p]["locked"]]
    problems = [f"{here[p]['label']}: {here[p]['locked']}" for p in parts if p in here and here[p]["locked"]]
    # Looked at again, right before: it must still be gone.
    if Path(path).exists():
        return [f"{path} is back, so nothing was deleted."]

    def attempt(label: str, act: Callable[[], Any]) -> None:
        try:
            act()
        except (EditProblem, OSError) as exc:
            problems.append(f"{label}: {getattr(exc, 'strerror', None) or exc}.")

    claude = [k for k in ("conversations", "memory", "entry") if k in here]
    if claude and "entry" in here and not gone["shared"] and all(k in chosen for k in claude):
        # All of it: Claude Code's own command knows best where it keeps things.
        ran = mcpapi._run_claude(["purge", "--yes", path], cwd=str(Path.home()))
        if ran.returncode:
            problems.append(f"Claude Code: {(ran.stderr or ran.stdout).strip()[:200]}")
    else:
        if "conversations" in chosen:
            attempt("Conversations", lambda: _forget_conversations(path))
        if "memory" in chosen:
            attempt("Memory", lambda: _remove(_logs(path) / "memory", claude_home() / "projects"))
        if "entry" in chosen:
            attempt("What it remembers", lambda: _forget_prompts(path))
            keys = list(_entries(path))
            if keys:
                attempt("What it remembers", lambda: claudeconf.save_all(
                    claude_json(), [(["projects", k], REMOVE) for k in keys]))
        attempt("Claude Code's folder", lambda: _tidy(path))

    if "cmem" in chosen:
        mem = noted([path], db).get(norm(path))
        if mem:
            problems += claudemem.forget(mem)

    if "project" in chosen and gone["project_id"]:
        db.delete_project(int(gone["project_id"]))
    else:
        if "turns" in chosen:
            db.delete_responses([r["id"] for r in turns(path, db)])
        if "link" in chosen:
            for cwd, row in db.session_links().items():
                if norm(cwd) == norm(path) and row["linked"]:
                    db.upsert_session_link(cwd, linked=0)
    return problems


def remember(path: str, left: bool, kept: list[str]) -> Optional[list[str]]:
    """The list of folders cleaned in part (`gone_folders`): Claude Code may
    have forgotten one whose memory was kept, and then nothing else would
    name it. None when the list stays as it is."""
    others = [p for p in kept if norm(p) != norm(path)]
    new = [*others, path] if left else others
    return new if new != kept else None
