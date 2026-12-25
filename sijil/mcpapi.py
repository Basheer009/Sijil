"""The other end of `SijilMCP` (3.11): one route that runs a tool for a
Claude Code session, and the routes Settings uses to connect Claude Code.

A session is its folder: the project whose linked Claude folder holds the
session's cwd (the deepest one, for a project inside another), else General.
What a tool says back is plain text written for Claude to read - refs it can
pass to `read`, a line per thing, nothing it would have to parse.

What Claude writes is Claude's: a note goes in the place's *From Claude*
folder and a todo is marked, both `author = 'claude'`. A note the user wrote
is never changed - `append_to` and `edit_note` refuse it. A response stays what v2 made it:
there is no tool that touches one.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import Body, FastAPI, HTTPException, Request

from . import children, claudecli, memory
from .config import DATA_DIR
from .db import clean_text, first_line, parse_search
from .mcptools import NAME, TOOL_NAMES, TOOLS, write_off
from .sessions import claude_dir

FOLDER = "From Claude"
# A whole note or answer is read into Claude's context: past this it is cut,
# and says so.
MAX_TEXT = 60_000


def _ago(at: float) -> str:
    if not at:
        return ""
    mins = (time.time() - float(at)) / 60
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{int(mins)}m ago"
    if mins < 60 * 24:
        return f"{int(mins / 60)}h ago"
    days = int(mins / 1440)
    if days < 14:
        return "yesterday" if days == 1 else f"{days}d ago"
    return time.strftime("%d %b %Y", time.localtime(at))


def _cut(text: str, limit: int = MAX_TEXT) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n\n[… {len(text) - limit:,} more characters not shown]"


def _snippet(text: str, words: list[str], width: int = 160) -> str:
    """A line of the text around the first word found, for a search hit."""
    flat = re.sub(r"\s+", " ", text or "").strip()
    low = flat.lower()
    at = min([i for i in (low.find(w) for w in words) if i >= 0], default=0)
    start = max(0, at - width // 3)
    piece = flat[start:start + width]
    return ("…" if start else "") + piece + ("…" if start + width < len(flat) else "")


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path or ""))


def _inside(path: str, root: str) -> str:
    """`path` relative to `root` with forward slashes, or "" when outside."""
    full, base = _norm(path), _norm(root).rstrip(os.sep)
    if full.startswith(base + os.sep):
        return os.path.normpath(path)[len(base) + 1:].replace("\\", "/")
    return ""


def _size(n: int) -> str:
    return f"{n:,} bytes" if n < 1024 else f"{n / 1024:,.0f} KB" if n < 1024 * 1024 else f"{n / 1048576:.1f} MB"


def sync_off(db: Any) -> None:
    """Copy the switched-off tools beside instance.json, for SijilMCP (3.13):
    at launch, when the setting changes, after a restore."""
    try:
        write_off(DATA_DIR, list(db.settings().get("mcp_tools_off") or []))
    except Exception:  # noqa: BLE001 - the server still refuses the calls
        pass


def mcp_command() -> list[str]:
    """What Claude Code runs to reach this Sijil: SijilMCP.exe beside the
    built Sijil.exe, or the script from source - with the data folder, so a
    portable or test notebook is found the same way."""
    if getattr(sys, "frozen", False):
        program = [str(Path(sys.executable).with_name("SijilMCP.exe"))]
    else:
        program = [sys.executable, str(Path(__file__).resolve().parent.parent / "sijil_mcp.py")]
    return [*program, "--data", str(DATA_DIR)]


def _claude_json() -> Path:
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(override) / ".claude.json" if override else Path.home() / ".claude.json"


def registered() -> Optional[list[str]]:
    """The command Claude Code has for `sijil` for every project (user
    scope), or None. Read from its file: `claude mcp get` starts the server
    to check its health, which is slow and not what is asked."""
    try:
        data = json.loads(_claude_json().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entry = ((data.get("mcpServers") or {}) if isinstance(data, dict) else {}).get(NAME)
    if not isinstance(entry, dict) or not entry.get("command"):
        return None
    return [str(entry["command"]), *[str(a) for a in entry.get("args") or []]]


def _run_claude(args: list[str], cwd: Optional[str] = None) -> subprocess.CompletedProcess[str]:
    program = claudecli.find_claude()
    if not program:
        raise HTTPException(400, "Claude Code's `claude` command was not found on this machine.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with children.plain():
        process = subprocess.Popen([program, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   stdin=subprocess.DEVNULL, cwd=cwd, text=True, encoding="utf-8",
                                   errors="replace", creationflags=flags)
    try:
        out, err = process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        raise HTTPException(504, "Claude Code did not answer within a minute.") from None
    return subprocess.CompletedProcess(args, process.returncode, out, err)


def register(app: FastAPI, db: Any, token: Callable[[], str],
             changed: Optional[Callable[[dict[str, Any]], None]] = None) -> None:

    # ── the place a session is in ───────────────────────────────────────────
    def place(cwd: str) -> tuple[Optional[int], str]:
        here = _norm(cwd)
        best: tuple[int, Optional[int]] = (-1, None)
        for row in db.session_links().values():
            if not row["linked"] or not row["project_id"] or not row["cwd"]:
                continue
            root = _norm(row["cwd"])
            if (here == root or here.startswith(root.rstrip(os.sep) + os.sep)) and len(root) > best[0]:
                best = (len(root), int(row["project_id"]))
        pid = best[1]
        if pid:
            project = db.project(pid) if hasattr(db, "project") else None
            return pid, (project or {}).get("name") or f"project {pid}"
        return None, "General"

    def tell(change: dict[str, Any]) -> None:
        if changed:
            try:
                changed(change)
            except Exception:  # noqa: BLE001 - the window hearing of it is a nicety
                pass

    # ── reading ─────────────────────────────────────────────────────────────
    def search(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        query = str(args.get("query") or "").strip()
        if len(query) < 2:
            raise HTTPException(400, "Search for at least two characters.")
        everywhere = bool(args.get("everywhere"))
        want, avoid = parse_search(query)
        words = [w.lower() for w in want]
        shun = [w.lower() for w in avoid]
        out = [f"Searching {'every project' if everywhere else pname} for: {query}"]

        notes = db.notes(project_id=pid, query=query, everywhere=everywhere, limit=10)["items"]
        out.append(f"\nNotes ({len(notes)}{'+' if len(notes) == 10 else ''}):" if notes else "\nNotes: none")
        for n in notes:
            where = f"{n.get('project_name') or 'General'} › " if everywhere else ""
            out.append(f"- note:{n['id']} \"{n['title'] or first_line(n['body'], 60) or 'Untitled'}\""
                       f" · {where}{n.get('folder_name') or ''} · {_ago(n['updated_at'])}"
                       f"{' · by Claude' if n.get('author') == 'claude' else ''}")
            out.append(f"  {_snippet(n['body'], words)}")

        todos = [t for t in db.todos(None if everywhere else pid, scope="all" if everywhere else "project")
                 if all(w in t["text"].lower() for w in words)
                 and not any(w in t["text"].lower() for w in shun)][:10]
        out.append(f"\nTodos ({len(todos)}):" if todos else "\nTodos: none")
        for t in todos:
            out.append(f"- todo:{t['id']} [{'done' if t['done'] else 'open'}] {first_line(t['text'], 140)}")

        # General has no History of its own: a session there searches all of it.
        page = db.responses(project_id=None if everywhere or not pid else pid, query=query,
                            sort="relevance", limit=10)
        turns = page["items"]
        out.append(f"\nPast sessions ({page['total']} turns{', best 10' if page['total'] > 10 else ''}):"
                   if turns else "\nPast sessions: none")
        for r in turns:
            where = f" · {r.get('project_name')}" if everywhere or not pid else ""
            session = f" · session:{r['session_id']}" if r.get("session_id") else ""
            out.append(f"- turn:{r['id']} · {_ago(r['occurred_at'])}{where}{session}")
            out.append(f"  asked: {first_line(r.get('prompt') or '', 140)}")
            out.append(f"  {_snippet(r.get('body') or '', words)}")
        return "\n".join(out)

    def read(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        ref = str(args.get("ref") or "").strip()
        kind, _, key = ref.partition(":")
        kind = {"response": "turn"}.get(kind.lower(), kind.lower())
        if kind == "session" and key:
            return read_session(key.strip())
        if kind not in ("note", "todo", "turn") or not key.strip().isdigit():
            raise HTTPException(400, f"Not a ref Sijil knows: {ref!r}. Use note:ID, todo:ID, turn:ID or session:ID.")
        item_id = int(key)
        if kind == "note":
            n = db.note(item_id)
            if not n:
                raise HTTPException(404, f"There is no note:{item_id}.")
            body = n["body"]
            head = [f"# {n['title'] or first_line(body, 80) or 'Untitled'}",
                    f"note:{item_id} · {n.get('project_name') or 'General'} › {n.get('folder_name') or ''}"
                    f" · {'written by Claude' if n.get('author') == 'claude' else 'the user’s note'}"
                    f" · edited {_ago(n['updated_at'])}"
                    + (" · plain text" if n.get("plain") else "")]
            if n.get("todos"):
                head.append("Todos linked: " + ", ".join(
                    f"todo:{t['id']} ({'done' if t['done'] else 'open'})" for t in n["todos"]))
            return "\n".join(head) + "\n\n" + _cut(body)
        if kind == "todo":
            t = db.todo(item_id)
            if not t:
                raise HTTPException(404, f"There is no todo:{item_id}.")
            lines = [f"todo:{item_id} [{'done ' + _ago(t['done_at']) if t['done'] else 'open'}]"
                     f"{' · by Claude' if t.get('author') == 'claude' else ''} · added {_ago(t['created_at'])}",
                     "", t["text"]]
            if t.get("links"):
                lines += ["", "Links:"] + [f"- {'turn' if x['kind'] == 'response' else x['kind']}:{x['id']}"
                                          f" {x.get('title') or ''}".rstrip() for x in t["links"]]
            return "\n".join(lines)
        r = db.response(item_id)
        if not r:
            raise HTTPException(404, f"There is no turn:{item_id}.")
        meta = [f"turn:{item_id}", r.get("project_name") or "", _ago(r["occurred_at"]),
                time.strftime("%Y-%m-%d %H:%M", time.localtime(r["occurred_at"]))]
        if r.get("session_id"):
            meta.append(f"session:{r['session_id']}")
        if r.get("model"):
            meta.append(r["model"])
        return (" · ".join(m for m in meta if m) + "\n\n## The prompt\n\n" + _cut(r.get("prompt") or "", 20_000)
                + "\n\n## Claude's answer\n\n" + _cut(r.get("body") or ""))

    def read_session(sid: str) -> str:
        info = db.claude_session(sid)
        if not info:
            raise HTTPException(404, f"There is no session:{sid} in Sijil.")
        page = db.responses(session=sid, sort="oldest", limit=300)
        lines = [f"# {info.get('title') or 'Untitled session'}",
                 f"session:{sid} · {page['total']} turns · {_ago(info.get('first_at') or 0)}"
                 f" to {_ago(info.get('last_at') or 0)}"
                 + (f" · {info['branch']}" if info.get("branch") else "")
                 + (f" · {info['cwd']}" if info.get("cwd") else ""), ""]
        for r in page["items"]:
            lines.append(f"- turn:{r['id']} · {time.strftime('%Y-%m-%d %H:%M', time.localtime(r['occurred_at']))}")
            lines.append(f"  asked: {first_line(r.get('prompt') or '', 300)}")
            lines.append(f"  answered: {first_line(r.get('body') or '', 300)}")
        if page["total"] > len(page["items"]):
            lines.append(f"\n… and {page['total'] - len(page['items'])} more turns.")
        return _cut("\n".join(lines))

    def sessions(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        count = max(1, min(30, int(args.get("count") or 5)))
        heads = db.responses(project_id=pid, heads=True, limit=1).get("sessions") or {}
        latest = sorted(heads.items(), key=lambda kv: kv[1]["last_at"], reverse=True)[:count]
        if not latest:
            return f"No Claude Code sessions are filed in {pname} yet."
        out = [f"The latest {len(latest)} sessions in {pname}:"]
        for sid, h in latest:
            out.append(f"\n## {h.get('title') or 'Untitled session'}")
            out.append(f"session:{sid} · {h['n']} turns · {_ago(h['first_at'])} to {_ago(h['last_at'])}")
            page = db.responses(session=sid, sort="oldest", limit=12)
            for r in page["items"]:
                out.append(f"- turn:{r['id']} {first_line(r.get('prompt') or '', 160)}")
            if page["total"] > len(page["items"]):
                out.append(f"- … {page['total'] - len(page['items'])} more (read session:{sid})")
        return "\n".join(out)

    def notes(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        folder = str(args.get("folder") or "").strip().lower()
        rows = [n for n in db.notes(project_id=pid, limit=500)["items"]
                if not folder or (n.get("folder_name") or "").lower() == folder]
        if not rows:
            return f"No notes{' in that folder' if folder else ''} in {pname}."
        groups: dict[str, list[dict[str, Any]]] = {}
        for n in rows:
            groups.setdefault(n.get("folder_name") or "(no folder)", []).append(n)
        out = [f"{len(rows)} notes in {pname}:"]
        for name, items in groups.items():
            out.append(f"\n{name}:")
            for n in items:
                out.append(f"- note:{n['id']} \"{n['title'] or first_line(n['body'], 60) or 'Untitled'}\""
                           f" · {_ago(n['updated_at'])} · {n['char_count']:,} chars"
                           f"{' · by Claude' if n.get('author') == 'claude' else ''}")
        return "\n".join(out)

    def todos(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        rows = db.todos(pid, include_done=bool(args.get("done")))
        if not rows:
            return f"No {'' if args.get('done') else 'open '}todos in {pname}."
        out = [f"{len(rows)} todos in {pname}:"]
        for t in rows:
            links = ", ".join(f"{'turn' if x['kind'] == 'response' else x['kind']}:{x['id']}" for x in t.get("links") or [])
            out.append(f"- todo:{t['id']} [{'done' if t['done'] else 'open'}] {first_line(t['text'], 160)}"
                       f"{' · by Claude' if t.get('author') == 'claude' else ''}"
                       f"{f' · links {links}' if links else ''}")
            rest = t["text"].split("\n", 1)[1].strip() if "\n" in t["text"] else ""
            if rest:
                out.append(f"  {first_line(rest, 200)}")
        return "\n".join(out)

    # ── docs and memory, of any project (3.13) ──────────────────────────────
    def folders_by_project() -> dict[int, list[str]]:
        by: dict[int, list[str]] = {}
        for row in db.session_links().values():
            if row["linked"] and row["project_id"] and row["cwd"]:
                by.setdefault(int(row["project_id"]), []).append(row["cwd"])
        return by

    def which_project(args: dict[str, Any], pid: Optional[int], pname: str
                      ) -> tuple[Optional[int], str, list[str]]:
        """The project a docs or memory call is about, by name: this session's
        when none is given, General for "General". A name is matched whole
        first, then as a part of one, so "tide" finds tidepool but asks which when
        it is in several."""
        by = folders_by_project()
        asked = str(args.get("project") or "").strip()
        if not asked:
            return pid, pname, by.get(pid, []) if pid else []
        if asked.lower() in ("general", "global"):
            return None, "General", []
        projects = db.projects(include_archived=True)
        low = asked.lower()
        found = [p for p in projects if p["name"].lower() == low] \
            or [p for p in projects if low in p["name"].lower()]
        if len(found) > 1:
            with_folders = [p for p in found if p["id"] in by]
            found = with_folders if len(with_folders) == 1 else found
        if len(found) == 1:
            return found[0]["id"], found[0]["name"], by.get(found[0]["id"], [])
        names = sorted((p["name"] for p in (found or projects) if p["id"] in by), key=str.lower)
        if found:
            raise HTTPException(400, f"{asked!r} could be {', '.join(names) or 'several projects'}. Name one.")
        raise HTTPException(404, f"Sijil has no project called {asked!r}. Projects with folders: "
                                 + ", ".join(names) + ".")

    def file_name(item: dict[str, Any], cwds: list[str]) -> str:
        """What a list calls a file, short enough to pass back as `file`:
        its path in the project's folder, memory/… for Claude's memory notes,
        ~/.claude/… for Claude's own."""
        path = item["path"]
        for cwd in cwds:
            rel = _inside(path, cwd)
            if rel:
                return rel if len(cwds) == 1 else f"{Path(cwd).name}/{rel}"
        if item["kind"] in ("index", "note"):
            return "memory/" + Path(path).name
        rel = _inside(path, str(claude_dir()))
        return f"~/.claude/{rel}" if rel else path

    def place_list(which: str, pid: Optional[int], cwds: list[str]) -> list[dict[str, Any]]:
        """A project's docs or memory, each with the name a call can use."""
        if pid and not cwds:
            return []
        files = memory.place_files(cwds)[which]
        named: dict[str, int] = {}
        for f in files:
            f["file"] = file_name(f, cwds)
            named[f["file"].lower()] = named.get(f["file"].lower(), 0) + 1
        for f in files:  # two folders of one project, both with a README
            if named[f["file"].lower()] > 1:
                f["file"] = f["path"]
        return files

    def files_tool(which: str) -> Callable[[dict[str, Any], Optional[int], str], str]:
        tool = which if which == "docs" else "memory"
        what = "docs" if which == "docs" else "Claude memory"

        def run(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
            query = str(args.get("query") or "").strip()
            wanted = str(args.get("file") or "").strip()
            if query and bool(args.get("everywhere")):
                return search_everywhere(which, query)
            target, tname, cwds = which_project(args, pid, pname)
            if which == "docs" and target is None:
                raise HTTPException(400, "General has no folder, so it has no docs. Name a project, "
                                         "or ask memory for project General.")
            if target and not cwds:
                raise HTTPException(404, f"No Claude Code folder is linked to {tname} in Sijil, "
                                         f"so it has no {what} to read.")
            files = place_list(which, target, cwds)
            if wanted:
                return read_file(files, wanted, tname, cwds, args.get("start"))
            if query:
                if not memory.terms_of(query)[0]:
                    raise HTTPException(400, "Search for a word of at least two letters.")
                found = memory.grep_files(files, query)
                return found_text(found, f"{tname}'s {what}", query, tool, tname)
            if not files:
                return f"{tname} has no {what}."
            out = [f"{tname}'s {what}: {len(files)} files"
                   + (f", in {', '.join(cwds)}" if cwds else "") + "."]
            heading = None
            for f in files:
                group = f.get("folder") if f["kind"] == "setup" else None
                if group and group != heading:
                    out.append(f"\n{group}:")
                    heading = group
                line = f"- {f['file']} · {_size(f['size'])} · edited {_ago(f['updated_at'])}"
                if which == "memory" and f["kind"] in ("note", "setup"):
                    about = memory._describe(memory._read(Path(f["path"]))[:1200])
                    line += f" · {about}" if about else ""
                out.append(line)
            out.append(f"\nRead one: {tool} with file and project \"{tname}\".")
            return "\n".join(out)
        return run

    def search_everywhere(which: str, query: str) -> str:
        if not memory.terms_of(query)[0]:
            raise HTTPException(400, "Search for a word of at least two letters.")
        names = {p["id"]: p["name"] for p in db.projects(include_archived=True)}
        found: list[dict[str, Any]] = []
        places: list[tuple[Optional[int], list[str]]] = list(folders_by_project().items())
        if which == "memory":
            places.append((None, []))
        for target, cwds in places:
            if target is not None and target not in names:
                continue
            for hit in memory.grep_files(place_list(which, target, cwds), query):
                found.append({**hit, "where": names.get(target, "General") if target else "General"})
        found.sort(key=lambda f: -f["hits"])
        tool = "docs" if which == "docs" else "memory"
        return found_text(found, f"every project's {'docs' if which == 'docs' else 'Claude memory'}",
                          query, tool, None)

    def found_text(found: list[dict[str, Any]], where: str, query: str, tool: str,
                   project: Optional[str]) -> str:
        if not found:
            return f"Nothing in {where} holds all of: {query}"
        out = [f"{len(found)} files in {where} hold: {query}" + (" (the best 15)" if len(found) > 15 else "")]
        for f in found[:15]:
            place = f" · {f['where']}" if f.get("where") else ""
            out.append(f"\n- {f['file']}{place} · {f['hits']} hits · edited {_ago(f['updated_at'])}")
            out += [f"  > {line}" for line in f.get("lines") or []]
        out.append(f"\nRead one: {tool} with file"
                   + (f" and project \"{project}\"." if project else " and its project."))
        return "\n".join(out)

    def read_file(files: list[dict[str, Any]], wanted: str, tname: str, cwds: list[str],
                  start: Any) -> str:
        low = wanted.replace("\\", "/").lower().removeprefix("./")
        hit = next((f for f in files if f["file"].replace("\\", "/").lower() == low
                    or _norm(f["path"]) == _norm(wanted)), None)
        if not hit:
            # Just the name, when only one file has it.
            same = [f for f in files if Path(f["file"]).name.lower() == Path(low).name]
            hit = same[0] if len(same) == 1 else None
        if not hit:
            raise HTTPException(404, f"{tname} has no file {wanted!r} here. List them without file to see "
                                     "what there is.")
        try:
            doc = memory.read(hit["path"], cwds)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        lines = doc["text"].split("\n")
        first = max(1, int(start or 1))
        if first > len(lines):
            raise HTTPException(400, f"{hit['file']} has only {len(lines)} lines.")
        taken, size, last = [], 0, first - 1
        for line in lines[first - 1:]:
            if size + len(line) > MAX_TEXT and taken:
                break
            taken.append(line)
            size += len(line) + 1
            last += 1
        # A sentence, then a rule: a header like "# name" was read back by a
        # model as the file's own first line.
        head = (f"The file {hit['file']} of {tname} ({doc['path']}), {_size(doc['size'])}, edited "
                f"{_ago(doc['updated_at'])}" + (f"; lines {first}-{last} of {len(lines)}"
                                                if first > 1 or last < len(lines) else "")
                + ". Its text, as it is, between the lines:")
        tail = (f"\n\n[… lines {last + 1}-{len(lines)} not shown: read on with start {last + 1}]"
                if last < len(lines) else "")
        return head + "\n-----\n" + "\n".join(taken) + "\n-----" + tail

    # ── writing ─────────────────────────────────────────────────────────────
    def claudes_note(note_id: int) -> dict[str, Any]:
        """A note Claude wrote, to change; the user's own is refused."""
        n = db.note(note_id)
        if not n:
            raise HTTPException(404, f"There is no note:{note_id}.")
        if n.get("author") != "claude":
            raise HTTPException(403, f"note:{note_id} is the user's own note, and Sijil never changes "
                                     "one for Claude. Write a new note instead.")
        return n

    def change_note(n: dict[str, Any], action: str, **fields: Any) -> None:
        # Once the user has put words in it, it is never again all Claude's.
        alone = db.only_claudes(n["id"])
        now = db.update_note(n["id"], **fields) or n
        if "body" in fields and (alone or action == "rewritten"):
            db.claude_wrote(n["id"])
        tell({"kind": "note", "action": "appended" if action == "appended" else "edited", "id": n["id"],
              "project_id": n.get("project_id") or 0, "title": now["title"] or first_line(now["body"], 60)})

    def edit_note(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        n = claudes_note(int(args.get("id") or 0))
        fields: dict[str, Any] = {}
        if str(args.get("title") or "").strip():
            fields["title"] = str(args["title"]).strip()
        old = clean_text(str(args.get("old_text") or ""))
        rewrite = args.get("body") is not None
        if rewrite and old:
            raise HTTPException(400, "Give body, or old_text and new_text, not both.")
        if rewrite:
            if not str(args["body"]).strip():
                raise HTTPException(400, "The note would have no text. Only the user deletes notes.")
            if not db.only_claudes(n["id"]):
                raise HTTPException(409, f"The user may have edited note:{n['id']}, so its whole text is not "
                                         "replaced. Read it, then change a piece with old_text and new_text.")
            fields["body"] = str(args["body"])
        elif old:
            if args.get("new_text") is None:
                raise HTTPException(400, "Give new_text too: what takes the place of old_text, empty to delete it.")
            found = n["body"].count(old)
            if found != 1:
                raise HTTPException(400, f"old_text is {'not' if not found else f'{found} times'} in note:{n['id']}. "
                                         + ("Read the note and copy the text exactly." if not found
                                            else "Give more of the text around it, so it is there once."))
            body = n["body"].replace(old, clean_text(str(args["new_text"])))
            if not body.strip():
                raise HTTPException(400, "The note would have no text. Only the user deletes notes.")
            fields["body"] = body
        if not fields:
            raise HTTPException(400, "Nothing to change: give old_text and new_text, body, or title.")
        change_note(n, "rewritten" if rewrite else "edited", **fields)
        return f"Changed note:{n['id']} \"{fields.get('title') or n['title']}\"."

    def write_note(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        body = str(args.get("body") or "")
        if not body.strip():
            raise HTTPException(400, "The note has no text.")
        target = int(args.get("append_to") or 0)
        if target:
            n = claudes_note(target)
            change_note(n, "appended", body=n["body"].rstrip() + "\n\n" + body.strip())
            return f"Added to note:{target} \"{n['title']}\"."
        folder = next((f["id"] for f in db.folders(pid) if f["name"] == FOLDER), None) \
            or db.create_folder(pid, FOLDER)["id"]
        title = str(args.get("title") or "").strip() or first_line(body, 80)
        note = db.create_note(pid, body, title=title, folder_id=folder,
                              plain=args.get("markdown") is False)
        db.set_author("note", note["id"], "claude")
        db.claude_wrote(note["id"])
        tell({"kind": "note", "action": "added", "id": note["id"], "project_id": pid or 0, "title": title})
        return f"Saved as note:{note['id']} \"{title}\" in {pname} › {FOLDER}."

    def add_todo(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        text = str(args.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "The todo has no text.")
        links = []
        if args.get("note"):
            if not db.note(int(args["note"])):
                raise HTTPException(404, f"There is no note:{int(args['note'])} to link.")
            links.append({"kind": "note", "id": int(args["note"])})
        if args.get("turn"):
            if not db.response(int(args["turn"])):
                raise HTTPException(404, f"There is no turn:{int(args['turn'])} to link.")
            links.append({"kind": "response", "id": int(args["turn"])})
        todo = db.create_todo(text, pid, links)
        db.set_author("todo", todo["id"], "claude")
        tell({"kind": "todo", "action": "added", "id": todo["id"], "project_id": pid or 0,
              "title": first_line(text, 80)})
        return f"Added todo:{todo['id']} to {pname}."

    def finish_todo(args: dict[str, Any], pid: Optional[int], pname: str) -> str:
        todo_id = int(args.get("id") or 0)
        t = db.todo(todo_id)
        if not t:
            raise HTTPException(404, f"There is no todo:{todo_id}.")
        done = args.get("done") is not False
        db.update_todo(todo_id, done=done)
        tell({"kind": "todo", "action": "done" if done else "reopened", "id": todo_id,
              "project_id": t.get("project_id") or 0, "title": first_line(t["text"], 80)})
        return f"todo:{todo_id} is {'done' if done else 'open again'}."

    tools: dict[str, Callable[[dict[str, Any], Optional[int], str], str]] = {
        "search": search, "read": read, "sessions": sessions, "notes": notes, "todos": todos,
        "docs": files_tool("docs"), "memory": files_tool("memory"),
        "write_note": write_note, "edit_note": edit_note, "add_todo": add_todo, "finish_todo": finish_todo,
    }
    assert set(tools) == TOOL_NAMES, "mcptools.TOOLS and the tools here must match"
    sync_off(db)

    @app.post("/api/mcp/call")
    def mcp_call(request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """One tool call from SijilMCP. Only with this Sijil's token: any
        program on the machine can reach the port."""
        expected = token()
        if not expected:
            raise HTTPException(503, "This Sijil does not take calls from Claude Code "
                                     "(it is not the one Sijil open on its notebook).")
        if request.headers.get("x-sijil-instance", "") != expected:
            raise HTTPException(403, "That is not this Sijil's token.")
        name = str(payload.get("tool") or "")
        if name not in tools:
            raise HTTPException(400, f"Sijil has no tool called {name!r}.")
        args = payload.get("arguments") or {}
        if not isinstance(args, dict):
            raise HTTPException(400, "The arguments must be an object.")
        cwd = str(payload.get("cwd") or "")
        pid, pname = place(cwd)
        # Every call that got this far goes in the log (3.12), a failed one
        # too: what a session asked, from where, and what it was told.
        entry: dict[str, Any] = {"tool": name, "cwd": cwd, "place": pname,
                                 "client": str(payload.get("client") or "")[:80],
                                 "arguments": json.dumps(args, ensure_ascii=False)[:20_000]}
        began = time.monotonic()
        try:
            # Switched off in Settings › MCP (3.13). Asked from the setting,
            # not SijilMCP's file: a session that listed the tool before the
            # switch still asks for it.
            if name in set(db.settings().get("mcp_tools_off") or []):
                raise HTTPException(403, f"The user has switched Sijil's {name} tool off "
                                         "(Sijil › Settings › MCP). Do not ask for it again.")
            text = tools[name](args, pid, pname)
            entry["answer"] = text
            return {"text": text}
        except HTTPException as exc:
            entry["error"] = str(exc.detail)
            raise
        except (TypeError, ValueError) as exc:
            entry["error"] = f"Those arguments did not make sense to Sijil: {exc}"
            raise HTTPException(400, entry["error"]) from exc
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            entry["ms"] = int((time.monotonic() - began) * 1000)
            try:
                db.mcp_log_add(entry)
            except Exception:  # noqa: BLE001 - the log must never fail the call
                pass

    @app.get("/api/mcp/tools")
    def mcp_tools() -> dict[str, Any]:
        """Every tool, as Settings › MCP lists them with their switches."""
        off = set(db.settings().get("mcp_tools_off") or [])
        return {"tools": [{"name": t["name"], "title": t["title"], "description": t["description"],
                           "read_only": t["annotations"]["readOnlyHint"], "on": t["name"] not in off}
                          for t in TOOLS]}

    @app.get("/api/mcp/log")
    def mcp_log(limit: int = 100, offset: int = 0) -> dict[str, Any]:
        return db.mcp_log(max(1, min(limit, 500)), max(0, offset))

    @app.get("/api/mcp/log/{entry_id}")
    def mcp_log_entry(entry_id: int) -> dict[str, Any]:
        row = db.mcp_log_entry(entry_id)
        if not row:
            raise HTTPException(404, "That entry is not in the log any more.")
        return row

    @app.delete("/api/mcp/log")
    def mcp_log_clear() -> dict[str, Any]:
        return {"cleared": db.mcp_log_clear()}

    # ── connecting Claude Code (Settings) ───────────────────────────────────
    @app.get("/api/mcp/status")
    def mcp_status() -> dict[str, Any]:
        ours = mcp_command()
        theirs = registered()
        return {"claude": bool(claudecli.find_claude()), "registered": theirs is not None,
                "current": theirs is not None and [_norm(x) for x in theirs] == [_norm(x) for x in ours],
                "program": Path(ours[0]).is_file() if getattr(sys, "frozen", False) else True,
                "command": ours, "theirs": theirs or []}

    @app.post("/api/mcp/connect")
    def mcp_connect() -> dict[str, Any]:
        ours = mcp_command()
        if getattr(sys, "frozen", False) and not Path(ours[0]).is_file():
            raise HTTPException(400, f"SijilMCP.exe is not beside Sijil.exe ({Path(ours[0]).parent}). "
                                     "It comes with Sijil; copy it there too.")
        if registered() is not None:
            _run_claude(["mcp", "remove", "--scope", "user", NAME])
        done = _run_claude(["mcp", "add", "--scope", "user", NAME, "--", *ours])
        if done.returncode != 0:
            raise HTTPException(502, "Claude Code would not add Sijil: "
                                     + (done.stderr or done.stdout or "no reason given").strip()[:400])
        return mcp_status()

    @app.post("/api/mcp/disconnect")
    def mcp_disconnect() -> dict[str, Any]:
        if registered() is not None:
            done = _run_claude(["mcp", "remove", "--scope", "user", NAME])
            if done.returncode != 0:
                raise HTTPException(502, "Claude Code would not remove Sijil: "
                                         + (done.stderr or done.stdout or "no reason given").strip()[:400])
        return mcp_status()
