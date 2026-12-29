"""claude-mem's memory of a project, read from its own database.

claude-mem is a Claude Code plugin whose observer agent watches every session
and writes down what happened: observations as it goes, and a summary per
session. They live in `~/.claude-mem/claude-mem.db`, each row tagged with a
`project` - the name of the folder Claude ran in. Its observer's own session
logs (`observer-sessions` in the Claude folders list) are the raw material,
every project mixed together, and are not worth filing.

Sijil only reads it: the file is opened read-only per request and never kept
open, so claude-mem's worker is never locked out of its own database.
Deleting - only from Settings, Clean up (3.16) - is asked of claude-mem itself,
through its worker's API.

claude-mem knows a project only by its folder's name, so two folders called
`webapp` are one project to it. When two Sijil projects share a name, each
leaves out the rows of the Claude sessions the other filed (claude-mem keeps
each row's Claude session id) or of the other's folders; a row of a session
neither knows - its log long deleted - shows in both.

A project that was renamed keeps its notes under the old name: claude-mem's
merge (what Move or copy asks for) leaves `project` as it was and writes the
new name beside it, in `merged_into_project`. Both are read here (3.20).
"""

from __future__ import annotations

import json
import os
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

PAGE = 40


def db_path() -> Path:
    override = os.environ.get("CLAUDE_MEM_DATA_DIR")
    return (Path(override) if override else Path.home() / ".claude-mem") / "claude-mem.db"


def available() -> bool:
    return db_path().is_file()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path().as_posix()}?mode=ro", uri=True, timeout=3)
    conn.row_factory = sqlite3.Row
    return conn


def _list(value: Any) -> list[str]:
    """claude-mem stores lists as JSON text; anything else is one item."""
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return [str(value)]
    return [str(v) for v in parsed] if isinstance(parsed, list) else [str(parsed)]


def _seconds(epoch: Any) -> float:
    """`created_at_epoch` is in milliseconds."""
    try:
        value = float(epoch or 0)
    except (TypeError, ValueError):
        return 0.0
    return value / 1000 if value > 1e11 else value


_SUMMARY_TEXT = ("request", "investigated", "learned", "completed", "next_steps", "notes")
_OBSERVATION_TEXT = ("title", "subtitle", "narrative", "facts")


def _merges(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Which names were merged into which, as `(old, new)`. None in a
    claude-mem from before it could."""
    out: set[tuple[str, str]] = set()
    for table in ("observations", "session_summaries"):
        if "merged_into_project" in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            out |= {(r[0], r[1]) for r in conn.execute(
                f"SELECT DISTINCT project, merged_into_project FROM {table} WHERE merged_into_project IS NOT NULL")}
    return sorted(out)


def _merged_names(merges: list[tuple[str, str]], projects: list[str]) -> list[str]:
    """The names whose merged notes are these projects' now: their own, and -
    a folder moved twice, a to b to c - each name that was merged into one of
    them, since a's notes still say b."""
    if not merges:
        return []
    names = set(projects)
    while True:
        more = {old for old, new in merges if new in names} - names
        if not more:
            return sorted(names)
        names |= more


def _where(projects: list[str], q: str, before: int, columns: tuple[str, ...],
           skip: Optional[list[str]] = None, merged: Optional[list[str]] = None) -> tuple[str, list[Any]]:
    marks = ", ".join("?" for _ in projects)
    where = [f"project IN ({marks})"]
    args: list[Any] = list(projects)
    if merged:
        where = [f"({where[0]} OR merged_into_project IN ({', '.join('?' for _ in merged)}))"]
        args += merged
    if skip:
        where.append(f"memory_session_id NOT IN ({', '.join('?' for _ in skip)})")
        args += skip
    if before:
        where.append("id < ?")
        args.append(int(before))
    for word in q.split():
        where.append("(" + " OR ".join(f"{c} LIKE ?" for c in columns) + ")")
        args += [f"%{word}%"] * len(columns)
    return " AND ".join(where), args


def _norm(path: str) -> str:
    return path.replace("/", chr(92)).rstrip(chr(92)).lower()


def _theirs(conn: sqlite3.Connection, projects: list[str], own: list[str],
            others: dict[str, list[str]]) -> list[str]:
    """The claude-mem sessions under these names that belong to another Sijil
    project of the same name: a Claude session it filed, a session claude-mem
    saw run in one of its folders, or one whose files are all in its folders
    and none in ours. A session with no such sign stays ours, and so does one
    this project filed itself (`others["mine"]`), whatever files it touched."""
    other_cwds = [_norm(c) for c in others.get("cwds") or []]
    own_cwds = [_norm(c) for c in own]
    filed = set(others.get("sessions") or [])
    if not other_cwds and not filed:
        return []
    marks = ", ".join("?" for _ in projects)
    mine = set(others.get("mine") or [])
    kept: set[str] = set()
    out: set[str] = set()
    for row in conn.execute(f"SELECT memory_session_id, content_session_id, cwd FROM sdk_sessions"
                            f" WHERE project IN ({marks}) AND memory_session_id IS NOT NULL", projects):
        if row["content_session_id"] in mine:
            kept.add(row["memory_session_id"])
        elif row["content_session_id"] in filed or (row["cwd"] and _norm(row["cwd"]) in other_cwds):
            out.add(row["memory_session_id"])
    if other_cwds:
        under = lambda path, roots: any(path == r or path.startswith(r + chr(92)) for r in roots)  # noqa: E731
        score: dict[str, list[int]] = {}
        for row in conn.execute(f"SELECT memory_session_id, files_read, files_modified FROM observations"
                                f" WHERE project IN ({marks})", projects):
            mine_theirs = score.setdefault(row["memory_session_id"], [0, 0])
            for path in _list(row["files_read"]) + _list(row["files_modified"]):
                path = _norm(path)
                mine_theirs[0] += under(path, own_cwds)
                mine_theirs[1] += under(path, other_cwds)
        out |= {sid for sid, (mine, theirs) in score.items() if theirs and not mine}
    return sorted(out - kept)


def read(projects: list[str], kind: str = "summaries", q: str = "", before: int = 0,
         limit: int = PAGE, own: Optional[list[str]] = None,
         others: Optional[dict[str, list[str]]] = None) -> dict[str, Any]:
    """One page, newest first, of a project's summaries or observations, with
    both counts. `projects` are claude-mem's names for it, `own` its folders;
    `others` the Claude sessions and folders of other projects that share one
    of those names."""
    out: dict[str, Any] = {"available": available(), "projects": projects, "items": [],
                           "counts": {"summaries": 0, "observations": 0}, "more": False}
    if not out["available"] or not projects:
        return out
    q = q.strip()
    try:
        with _connect() as conn:
            skip = _theirs(conn, projects, own or [], others or {})
            merged = _merged_names(_merges(conn), projects)
            out["set_aside"] = len(skip)
            for name, table, columns in (("summaries", "session_summaries", _SUMMARY_TEXT),
                                         ("observations", "observations", _OBSERVATION_TEXT)):
                where, args = _where(projects, q, 0, columns, skip, merged)
                out["counts"][name] = conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]
            if kind == "observations":
                where, args = _where(projects, q, before, _OBSERVATION_TEXT, skip, merged)
                rows = conn.execute(f"""
                    SELECT id, project, type, title, subtitle, narrative, facts, concepts,
                           files_read, files_modified, created_at_epoch
                    FROM observations WHERE {where} ORDER BY id DESC LIMIT ?""",
                    [*args, int(limit) + 1]).fetchall()
                items = [{"id": r["id"], "project": r["project"], "type": r["type"] or "",
                          "title": r["title"] or "", "subtitle": r["subtitle"] or "",
                          "narrative": r["narrative"] or "", "facts": _list(r["facts"]),
                          "concepts": _list(r["concepts"]),
                          "files": sorted(set(_list(r["files_modified"]) + _list(r["files_read"]))),
                          "at": _seconds(r["created_at_epoch"])} for r in rows]
            else:
                where, args = _where(projects, q, before, _SUMMARY_TEXT, skip, merged)
                rows = conn.execute(f"""
                    SELECT id, project, request, investigated, learned, completed, next_steps,
                           notes, files_edited, created_at_epoch
                    FROM session_summaries WHERE {where} ORDER BY id DESC LIMIT ?""",
                    [*args, int(limit) + 1]).fetchall()
                items = [{"id": r["id"], "project": r["project"], "request": r["request"] or "",
                          "investigated": r["investigated"] or "", "learned": r["learned"] or "",
                          "completed": r["completed"] or "", "next_steps": r["next_steps"] or "",
                          "notes": r["notes"] or "", "files": _list(r["files_edited"]),
                          "at": _seconds(r["created_at_epoch"])} for r in rows]
    except sqlite3.Error as error:
        out["error"] = f"Could not read claude-mem's database: {error}"
        return out
    out["more"] = len(items) > limit
    out["items"] = items[:limit]
    return out


# ── a folder that is gone (3.16) ────────────────────────────────────────────
# claude-mem files by a folder's name alone, so `webapp` can be a folder that
# was deleted and one that is still worked in. Only what is surely the gone
# one's is ever counted or deleted.


def of_folders(folders: list[str], known: list[str], ran: dict[str, str]) -> dict[str, dict[str, Any]]:
    """What claude-mem noted in each of `folders`, by `_norm` path.

    A session is the folder's when claude-mem saw it run there, when Sijil
    read its log there (`ran`: Claude session id -> folder), or - knowing
    neither - when no other folder anywhere (`known`, and the ones claude-mem
    saw) has that name. The rest of that name is counted in `unsure`.

    Notes merged into another name are that project's now, whatever name they
    still carry: they are counted in `merged` and never deleted (3.20)."""
    out: dict[str, dict[str, Any]] = {}
    try:
        with _connect() as conn:
            merges = bool(_merges(conn))
            for folder in folders:
                out[_norm(folder)] = _of_folder(conn, folder, known, ran, merges)
    except sqlite3.Error:
        return {}
    return out


def _of_folder(conn: sqlite3.Connection, folder: str, known: list[str], ran: dict[str, str],
               merges: bool = False) -> dict[str, Any]:
    here, name = _norm(folder), Path(folder).name
    # The project a note counts for: the name it was merged into, else its own.
    now = "COALESCE(merged_into_project, project)" if merges else "project"
    rows = conn.execute("SELECT id, content_session_id, memory_session_id, platform_source, cwd"
                        " FROM sdk_sessions WHERE project = ?", (name,)).fetchall() if name else []
    others = {_norm(k) for k in known if k} | {_norm(r["cwd"]) for r in rows if r["cwd"]}
    alone = not any(o != here and Path(o).name == Path(here).name for o in others)
    mine, unsure = [], 0
    for r in rows:
        at = r["cwd"] or ran.get(r["content_session_id"]) or ""
        if _norm(at) == here if at else alone:
            mine.append(r)
        elif not at:
            unsure += 1
    whole, loose, items = [], [], []
    moved: dict[str, int] = {}
    counts = {"observations": 0, "summaries": 0}
    for r in mine:
        msid = r["memory_session_id"]
        mixed = bool(msid) and conn.execute(
            f"SELECT 1 FROM observations WHERE memory_session_id = ? AND {now} != ? UNION ALL"
            f" SELECT 1 FROM session_summaries WHERE memory_session_id = ? AND {now} != ? LIMIT 1",
            (msid, name, msid, name)).fetchone()
        if mixed and merges:
            for table in ("observations", "session_summaries"):
                for row in conn.execute(f"SELECT merged_into_project AS name, COUNT(*) AS n FROM {table} WHERE"
                                        " memory_session_id = ? AND project = ? AND merged_into_project != ?"
                                        " GROUP BY 1", (msid, name, name)):
                    moved[row["name"]] = moved.get(row["name"], 0) + row["n"]
        if not mixed:
            whole.append((r["platform_source"] or "claude", r["content_session_id"]))
        for kind, key, table, title in (("observation", "observations", "observations", "title"),
                                        ("summary", "summaries", "session_summaries", "request")):
            for row in conn.execute(f"SELECT id, {title} AS title, created_at_epoch FROM {table}"
                                    f" WHERE memory_session_id = ? AND {now} = ?", (msid, name)) if msid else ():
                counts[key] += 1
                items.append({"title": " ".join((row["title"] or "").split())[:140] or f"{kind} {row['id']}",
                              "at": _seconds(row["created_at_epoch"]), "note": kind})
                # A session that went on in another project keeps its rows there.
                if mixed:
                    loose.append((kind, row["id"]))
    items.sort(key=lambda i: -i["at"])
    # claude-mem goes by the name: the notes show under a folder of it that is
    # still there as well (the same project, moved).
    same = next((k for k in known if k and _norm(k) != here and Path(_norm(k)).name == Path(here).name
                 and Path(k).is_dir()), "")
    return {**counts, "sessions": len(mine), "unsure": unsure, "same": os.path.normpath(same) if same else "",
            "items": items, "whole": whole, "loose": loose, "merged": moved}


def worker() -> int:
    """The port claude-mem's worker answers on, or 0 when it is not running."""
    try:
        port = int(json.loads((db_path().parent / "worker.pid").read_text(encoding="utf-8")).get("port") or 0)
    except (OSError, ValueError, AttributeError, TypeError):
        return 0
    return port if port and _ask("GET", port, "/api/health")[0] == 200 else 0


def _ask(method: str, port: int, path: str, body: Any = None, wait: float = 20) -> tuple[int, str]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                     data=None if body is None else json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=wait) as answer:
            return answer.status, answer.read(2000).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read(2000).decode("utf-8", "replace")
    except (OSError, ValueError) as error:
        return 0, str(error)


def rename(port: int, old: str, new: str, dry: bool) -> tuple[int, str]:
    """File one project's notes under another name, by claude-mem's own merge
    (3.19): how many, and what it said when it would not."""
    status, said = _ask("POST", port, "/api/projects/merge", {"from": old, "into": new, "dryRun": dry}, wait=300)
    try:
        answer = json.loads(said)
    except ValueError:
        answer = {}
    if status != 200 or not isinstance(answer, dict):
        why = answer.get("error") if isinstance(answer, dict) else ""
        return 1, str(why or said or "it did not answer")[:160]
    return int(answer.get("mergedObservations") or 0) + int(answer.get("mergedSummaries") or 0), ""


def forget(mem: dict[str, Any]) -> list[str]:
    """Delete what `of_folders` found, by claude-mem's own API: a session with
    all its notes, or - one that went on in another project - note by note."""
    port = worker()
    if not port:
        return ["claude-mem: it is not running, so it was not asked to delete anything."]
    asked = [f"/api/sessions/{quote(p, safe='')}/{quote(s, safe='')}" for p, s in mem["whole"]]
    asked += [f"/api/{kind}/{row}" for kind, row in mem["loose"]]
    failed: dict[str, int] = {}
    for path in asked:
        status, said = _ask("DELETE", port, path)
        if status not in (200, 204, 404):              # 404: gone already
            try:
                said = str(json.loads(said).get("error") or said)
            except (ValueError, AttributeError):
                pass
            failed[said[:160]] = failed.get(said[:160], 0) + 1
    return [f"claude-mem kept {n} of {len(asked)}: {why}." for why, n in failed.items()]
