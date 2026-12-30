"""The one-time conversion of a v1 notebook into the v2 shape.

v1 kept everything - Claude's responses, the user's notes, the old `.txt`
pieces - as `entries` in `lists` under `scopes`. v2 splits them by author.
This runs once, from `Database._open`, on a file that
still has an `entries` table, after the file has been snapshotted.

The rules, in the order they are tried for each entry:

- A **responses-kind list** (Responses, To Remember, Important, Deferred)
  holding text from a Claude session or a `.txt` file, or anything filed
  straight into Responses, becomes a **response**. The list it sat in becomes a
  flag. Typed text in To Remember / Important / Deferred was the user's own,
  and becomes a **note** carrying the same flag.
- **Things to do later** becomes **todos** - that is what it always was.
- Any other **custom list** becomes a **note folder** of the same name.
- **Notes lists** become notes; the notes-home project becomes General (called Everywhere in 2.0).
- Starred means Important. A scope other than Main becomes a tag.
- Pieces of the old notes folder that belong to no real project go to the
  **Library**, rebuilt as the folders and files they were cut from.

2.0 filed those pieces as responses in an "Old notes" *project*, which gave
them project tabs and a sync button they could never use. 2.1 moves them to
the Library (`old_notes_to_library`); a v1 file converted today goes straight
there - and, since 3.17, on into notes (`library_to_notes`).

Deleting this module once no v1 or 2.0 file is left anywhere is fine; nothing
else imports it except `Database._open`.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Optional

from .db import clean_text, first_line

_RESPONSE_KINDS = {"responses", "remember", "important", "deferred"}
_FLAG_OF = {"remember": "remember", "important": "important", "deferred": "later"}
_TODO_LISTS = {"things to do later"}
_OLD_TABLES = ("import_chunks", "import_files", "import_proposals", "import_batches",
               "entry_tags", "entry_fts", "entries", "lists", "scopes")


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def is_legacy(conn: sqlite3.Connection) -> bool:
    return "entries" in _tables(conn)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _tag(conn: sqlite3.Connection, kind: str, item_id: int, names: list[str]) -> None:
    for name in dict.fromkeys(n.strip().lstrip("#") for n in names if n and n.strip()):
        conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO item_tags(kind, item_id, tag_id) VALUES (?,?,?)",
                     (kind, item_id, tag_id))


# A project made of nothing but pieces of old `.txt` files: no Claude session,
# no notes, no todos. The absorb guessed one per file name - some seventy of
# them on the real folder.
_ONLY_IMPORTED = """
    SELECT p.id, p.name FROM projects p
    WHERE EXISTS (SELECT 1 FROM responses r WHERE r.project_id = p.id)
      AND NOT EXISTS (SELECT 1 FROM responses r WHERE r.project_id = p.id AND r.origin = 'claude')
      AND NOT EXISTS (SELECT 1 FROM notes n WHERE n.project_id = p.id)
      AND NOT EXISTS (SELECT 1 FROM todos t WHERE t.project_id = p.id)
      AND NOT EXISTS (SELECT 1 FROM session_links s WHERE s.project_id = p.id AND s.linked = 1)
"""

# Lines that split a rebuilt file back into its pieces, in order of preference.
# The first one that no piece of the file already contains as a line of its own
# is used, so a split can never cut a piece in two.
_SEPARATORS = ("***", "* * * * *", "=====", "----- ✂ -----")


def _guess_root(conn: sqlite3.Connection, rels: list[str]) -> str:
    """Where the old notes folder was, so a file can still be found on disk.

    The absorb stored paths relative to the folder. v1's import tables kept a
    few absolute ones, and the folder is almost always the Desktop one; the
    candidate under which most of the files still exist wins.
    """
    candidates: list[Path] = []
    try:
        for (path,) in conn.execute("SELECT path FROM import_files"):
            candidates.append(Path(path).parent)
    except sqlite3.DatabaseError:
        pass
    candidates.append(Path.home() / "Desktop" / "notes")
    best, score = "", 0
    for root in dict.fromkeys(candidates):
        found = sum(1 for rel in rels[:200] if (root / rel).is_file())
        if found > score:
            best, score = str(root), found
    return best


# The Library (2.1 to 3.16) was imported files and folders. 3.17 turned it into
# notes; the tables are only made again on the way there, for an older notebook.
_LIBRARY_TABLES = """
CREATE TABLE IF NOT EXISTS library_folders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id   INTEGER REFERENCES library_folders(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    source_path TEXT NOT NULL DEFAULT '',
    collapsed   INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_library_folders_parent ON library_folders(parent_id);

CREATE TABLE IF NOT EXISTS library_docs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    folder_id   INTEGER REFERENCES library_folders(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    body        TEXT NOT NULL DEFAULT '',
    separator   TEXT NOT NULL DEFAULT '',
    source_path TEXT NOT NULL DEFAULT '',
    char_count  INTEGER NOT NULL DEFAULT 0,
    written_at  REAL NOT NULL DEFAULT 0,
    imported_at REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_library_docs_folder ON library_docs(folder_id);
"""


def build_library(conn: sqlite3.Connection, pieces: list[dict[str, Any]], root_name: str,
                  root_path: str = "") -> dict[str, int]:
    """File pieces of old text files as the folders and files they came from.

    Each piece is `{rel, ord, body, occurred_at}`, `rel` being the file's path
    inside the old folder (`work/old_notes_2.txt`). Pieces of one file are
    joined in their original order around a separator line, and the document
    remembers that separator - so it opens split exactly as it used to show.
    """
    now = time.time()
    for statement in _LIBRARY_TABLES.split(";"):
        # One at a time: `executescript` would commit half a conversion.
        conn.execute(statement)
    by_file: dict[str, list[dict[str, Any]]] = {}
    for piece in pieces:
        by_file.setdefault(piece["rel"].replace("\\", "/"), []).append(piece)
    root = int(conn.execute(
        "INSERT INTO library_folders(parent_id, name, source_path, collapsed, sort_order,"
        " created_at) VALUES (NULL, ?, ?, 1, (SELECT COALESCE(MAX(sort_order), -1) + 1"
        " FROM library_folders WHERE parent_id IS NULL), ?)",
        (root_name, root_path, now)).lastrowid)
    folders: dict[str, int] = {"": root}

    def folder_for(rel_dir: str) -> int:
        if rel_dir in folders:
            return folders[rel_dir]
        parent_dir, _, name = rel_dir.rpartition("/")
        parent = folder_for(parent_dir)
        path = str(Path(root_path) / rel_dir) if root_path else ""
        folders[rel_dir] = int(conn.execute(
            "INSERT INTO library_folders(parent_id, name, source_path, collapsed, sort_order,"
            " created_at) VALUES (?,?,?,1,?,?)",
            (parent, name, path, len(folders), now)).lastrowid)
        return folders[rel_dir]

    docs = 0
    for rel in sorted(by_file, key=lambda r: (r.count("/") == 0, r.lower())):
        parts = sorted(by_file[rel], key=lambda x: (x.get("ord") or 0, x["occurred_at"]))
        bodies = [clean_text(x["body"]).strip("\n") for x in parts]
        lines = {ln.strip() for b in bodies for ln in b.split("\n")}
        sep = next((c for c in _SEPARATORS if c not in lines), "")
        body = f"\n\n{sep}\n\n".join(bodies) if sep else "\n\n".join(bodies)
        rel_dir, _, name = rel.rpartition("/")
        source = str(Path(root_path) / rel) if root_path else ""
        written = max(x["occurred_at"] for x in parts)
        if source and Path(source).is_file():
            written = Path(source).stat().st_mtime
        conn.execute(
            "INSERT INTO library_docs(folder_id, name, body, separator, source_path, char_count,"
            " written_at, imported_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (folder_for(rel_dir), name, body, sep if len(parts) > 1 else "", source, len(body),
             written, now, now))
        docs += 1
    return {"folders": len(folders), "docs": docs, "pieces": len(pieces)}


def _drop_projects(conn: sqlite3.Connection, project_ids: list[int]) -> None:
    """Remove projects whose pieces now live in the Library.

    Anything the user added to one by hand since - a note, a todo, scratch -
    moves to General rather than going with it.
    """
    present = _tables(conn)
    for pid in project_ids:
        for table in ("notes", "todos", "scratch", "note_folders"):
            if table not in present:
                continue
            conn.execute(f"UPDATE {table} SET project_id = NULL WHERE project_id = ?", (pid,))
        conn.execute("DELETE FROM responses WHERE project_id = ?", (pid,))
        conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)")


def _shelve_fresh(conn: sqlite3.Connection, sources: dict[int, tuple[str, int]]) -> int:
    """During a v1 conversion: the old-notes-only projects go to the Library.

    `sources` maps each imported response to the file and position it was cut
    from, straight from the v1 rows.
    """
    rows = conn.execute(_ONLY_IMPORTED).fetchall()
    if not rows:
        return 0
    pieces = []
    for pid, name in rows:
        for rid, body, occurred in conn.execute(
                "SELECT id, body, occurred_at FROM responses WHERE project_id = ?", (pid,)):
            rel, ord_ = sources.get(int(rid), (f"{name}.txt", 0))
            pieces.append({"rel": rel, "ord": ord_, "body": body, "occurred_at": occurred})
    rels = sorted({p["rel"] for p in pieces})
    build_library(conn, pieces, "Old notes", _guess_root(conn, rels))
    _drop_projects(conn, [int(r[0]) for r in rows])
    return len(rows)


def has_old_notes_project(conn: sqlite3.Connection) -> bool:
    """A 2.0 notebook still holding its "Old notes" project."""
    row = conn.execute(
        "SELECT id FROM projects WHERE slug LIKE 'old-notes%' AND name = 'Old notes'").fetchone()
    if not row:
        return False
    return not conn.execute(
        "SELECT 1 FROM responses WHERE project_id = ? AND origin != 'imported' LIMIT 1",
        (row[0],)).fetchone() and not conn.execute(
        "SELECT 1 FROM session_links WHERE project_id = ? AND linked = 1", (row[0],)).fetchone()


def old_notes_to_library(conn: sqlite3.Connection, data_dir: Path) -> dict[str, Any]:
    """Move 2.0's "Old notes" project into the Library, as files and folders.

    2.0 kept no record of which file a piece came from - but the `pre-v2`
    snapshot it took before converting still has v1's rows, with the file and
    position of every piece. Matching on text and timestamp finds each one.
    A piece the snapshot cannot place (no snapshot, or a restored file with a
    different history) is filed under the name its old project had, which 2.0
    kept as a tag.
    """
    pid = int(conn.execute(
        "SELECT id FROM projects WHERE slug LIKE 'old-notes%' AND name = 'Old notes'").fetchone()[0])
    index: dict[tuple[str, float], tuple[str, int]] = {}
    snapshot_conn: Optional[sqlite3.Connection] = None
    snaps = sorted((data_dir / "backups").glob("*pre-v2*.db"),
                   key=lambda f: f.stat().st_mtime, reverse=True)
    for snap in snaps:
        try:
            snapshot_conn = sqlite3.connect(f"file:{snap}?mode=ro", uri=True)
            for sf, so, body, occurred in snapshot_conn.execute(
                    "SELECT source_file, source_ord, body, occurred_at FROM entries"
                    " WHERE source_file != '' AND source_key = ''"):
                index.setdefault((clean_text(body or ""), occurred), (sf, int(so or 0)))
            break
        except sqlite3.DatabaseError:
            if snapshot_conn:
                snapshot_conn.close()
            snapshot_conn = None
            continue
    pieces = []
    placed = 0
    for rid, body, occurred in conn.execute(
            "SELECT id, body, occurred_at FROM responses WHERE project_id = ?", (pid,)).fetchall():
        hit = index.get((body, occurred))
        if hit:
            placed += 1
            rel, ord_ = hit
        else:
            tag = conn.execute(
                "SELECT t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id"
                " WHERE it.kind = 'response' AND it.item_id = ? AND t.name != 'old-notes'"
                " ORDER BY t.name LIMIT 1", (rid,)).fetchone()
            rel, ord_ = f"Unsorted/{tag[0] if tag else 'Old notes'}.txt", 0
        pieces.append({"rel": rel, "ord": ord_, "body": body, "occurred_at": occurred})
    rels = sorted({p["rel"] for p in pieces})
    root = _guess_root(snapshot_conn, rels) if snapshot_conn else _guess_root(conn, rels)
    if snapshot_conn:
        snapshot_conn.close()
    result = build_library(conn, pieces, "Old notes", root)
    _drop_projects(conn, [pid])
    return {**result, "placed": placed}


def convert(conn: sqlite3.Connection) -> dict[str, Any]:
    conn.row_factory = sqlite3.Row
    counts = {"responses": 0, "notes": 0, "todos": 0, "folders": 0, "tags_from_scopes": 0}

    home_ids: set[int] = set()
    if "reserved" in _columns(conn, "projects"):
        home_ids = {int(r[0]) for r in conn.execute(
            "SELECT id FROM projects WHERE reserved != ''")}

    def owner(project_id: int) -> Optional[int]:
        return None if project_id in home_ids else project_id

    lists = {int(r["id"]): dict(r) for r in conn.execute("SELECT * FROM lists")}
    scopes = {int(r["id"]): r["name"] for r in conn.execute("SELECT id, name FROM scopes")}
    entry_tags: dict[int, list[str]] = {}
    for r in conn.execute("SELECT et.entry_id, t.name FROM entry_tags et"
                          " JOIN tags t ON t.id = et.tag_id"):
        entry_tags.setdefault(int(r[0]), []).append(r[1])
    # The old tag links go before the new ones are written: the same `tags`
    # rows are reused, and v1's cleanup trigger is not here to tidy them.
    folders: dict[tuple[Optional[int], str], int] = {}

    def folder_for(project_id: Optional[int], name: str) -> int:
        key = (project_id, name)
        if key not in folders:
            cur = conn.execute(
                "INSERT INTO note_folders(project_id, name, sort_order, created_at)"
                " VALUES (?,?,?,?)", (project_id, name, len(folders), time.time()))
            folders[key] = int(cur.lastrowid)
            counts["folders"] += 1
        return folders[key]

    # Which file, and where in it, each imported response was cut from - for
    # the pieces that end up in the Library.
    sources: dict[int, tuple[str, int]] = {}
    entries = conn.execute("SELECT * FROM entries ORDER BY occurred_at, id").fetchall()
    for e in entries:
        e = dict(e)
        lst = lists.get(int(e["list_id"]), {"kind": "custom", "name": ""})
        kind = lst["kind"]
        body = clean_text(e["body"] or "")
        tags = list(entry_tags.get(int(e["id"]), []))
        scope = scopes.get(int(e["scope_id"] or 0), "")
        if scope and scope != "Main":
            tags.append(scope)
            counts["tags_from_scopes"] += 1
        flags = {"remember": 0, "important": 0, "later": 0}
        if kind in _FLAG_OF:
            flags[_FLAG_OF[kind]] = 1
        if e.get("starred"):
            flags["important"] = 1
        from_claude = bool(e.get("source_key"))
        from_file = bool(e.get("source_file"))
        project = owner(int(e["project_id"]))

        is_response = kind in _RESPONSE_KINDS and (
            from_claude or from_file or kind == "responses") and project is not None
        if is_response:
            cur = conn.execute(
                "INSERT OR IGNORE INTO responses(project_id, body, prompt, session, source_key,"
                " origin, pinned, remember, important, later, char_count, occurred_at,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (project, body, "", e["source_file"] if from_claude else "",
                 e["source_key"] or "", "claude" if from_claude else "imported",
                 int(e["pinned"] or 0), flags["remember"], flags["important"], flags["later"],
                 len(body), e["occurred_at"], e["created_at"], e["updated_at"]))
            if cur.rowcount:
                _tag(conn, "response", int(cur.lastrowid), tags)
                counts["responses"] += 1
                if from_file and not from_claude:
                    sources[int(cur.lastrowid)] = (e["source_file"], int(e.get("source_ord") or 0))
            continue

        if kind == "custom" and lst["name"].strip().lower() in _TODO_LISTS:
            text = body.strip()
            title = (e["title"] or "").strip()
            if title and title != first_line(body) and not text.startswith(title):
                text = f"{title}\n{text}"
            conn.execute(
                "INSERT INTO todos(project_id, text, done, sort_order, created_at)"
                " VALUES (?,?,0,0,?)", (project, text or title, e["created_at"]))
            counts["todos"] += 1
            continue

        folder_id = folder_for(project, lst["name"].strip()) if kind == "custom" else None
        # A derived title is not the user's; the note shows its first line on
        # its own. Only a title that says something else is kept.
        title = (e["title"] or "").strip()
        if title in ("", "Untitled") or title.rstrip("…") == first_line(body).rstrip("…") \
                or first_line(body).startswith(title.rstrip("…")):
            title = ""
        cur = conn.execute(
            "INSERT INTO notes(project_id, folder_id, title, body, pinned, remember, important,"
            " later, archived, char_count, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (project, folder_id, title, body, int(e["pinned"] or 0), flags["remember"],
             flags["important"], flags["later"], 1 if e["status"] == "archived" else 0,
             len(body), e["created_at"], e["updated_at"]))
        _tag(conn, "note", int(cur.lastrowid), tags)
        counts["notes"] += 1

    # Before the v1 tables go: the Library wants `import_files` to find the
    # old folder on disk.
    for pid in home_ids:
        conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
    counts["shelved_projects"] = _shelve_fresh(conn, sources)
    counts["responses"] = int(conn.execute("SELECT COUNT(*) FROM responses").fetchone()[0])
    # Dependents first: with foreign keys on, a table cannot go while
    # something still references it.
    for table in _OLD_TABLES:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    for trigger in ("entries_ai", "entries_ad", "entries_au"):
        conn.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    have = _columns(conn, "projects")
    for column in ("separator", "reserved"):
        if column in have:
            conn.execute(f"ALTER TABLE projects DROP COLUMN {column}")
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)")
    # Settings that no longer mean anything are dropped rather than carried
    # forever; `settings()` would ignore them anyway.
    from .config import DEFAULTS
    for (key,) in conn.execute("SELECT key FROM settings").fetchall():
        if key not in DEFAULTS:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
    return counts


# ── 2.5: scratch becomes notes ─────────────────────────────────────────────
def has_scratch_table(conn: sqlite3.Connection) -> bool:
    return "scratch" in _tables(conn)


def scratch_to_notes(conn: sqlite3.Connection) -> dict[str, Any]:
    """Every scratch item becomes a note, in a folder called Scratch in its place.

    An ordinary folder: rename it, empty it, delete it. Each page is read as
    plain text (`plain = 1`) - it was a log or some output, and rendered as
    markdown its # and | would turn into headings and broken tables. Title,
    text, the file it is backed by, the response it came from and its dates
    carry over as they were. Then the table and its index go. Runs once,
    inside `Database._open`, after a snapshot.
    """
    rows = conn.execute(
        "SELECT id, project_id, title, body, source_response_id, file_path, created_at,"
        " updated_at FROM scratch ORDER BY id").fetchall()
    folders: dict[Optional[int], int] = {}
    now = time.time()
    for row in rows:
        place = row["project_id"]
        if place not in folders:
            owner = "project_id = ?" if place else "project_id IS NULL"
            args = (place,) if place else ()
            order = conn.execute(
                f"SELECT COALESCE(MAX(sort_order), -1) + 1 FROM note_folders WHERE {owner}",
                args).fetchone()[0]
            cur = conn.execute(
                "INSERT INTO note_folders(project_id, name, sort_order, created_at)"
                " VALUES (?, 'Scratch', ?, ?)", (place, order, now))
            folders[place] = int(cur.lastrowid)
        body = "" if row["file_path"] else clean_text(row["body"] or "")
        conn.execute(
            "INSERT INTO notes(project_id, folder_id, title, body, source_response_id, char_count,"
            " plain, file_path, created_at, updated_at) VALUES (?,?,?,?,?,?,1,?,?,?)",
            (place, folders[place], row["title"] or "", body, row["source_response_id"],
             len(body), row["file_path"] or "", row["created_at"], row["updated_at"]))
    for trigger in ("scratch_fts_ai", "scratch_fts_ad", "scratch_fts_au"):
        conn.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    conn.execute("DROP TABLE IF EXISTS scratch_fts")
    conn.execute("DROP TABLE IF EXISTS scratch")
    return {"pages": len(rows), "places": len(folders),
            "files": sum(1 for r in rows if r["file_path"])}


def undo_250(conn: sqlite3.Connection) -> None:
    """Take back two shapes 2.5.0 shipped for an hour, idempotently.

    `note_folders.role` marked a Scratch folder that a "clear older than N
    days" button emptied; the button is gone and the folder is an ordinary
    one, so the column goes. `pad_files` recorded scratchpad files kept *as
    notes or pictures*; 2.5.1 keeps the file itself, so the table is rebuilt
    in its new shape, keeping only what was decided and when.
    """
    if "role" in _columns(conn, "note_folders"):
        conn.execute("ALTER TABLE note_folders DROP COLUMN role")
    if "target_id" in _columns(conn, "pad_files"):
        old = conn.execute("SELECT path, state, decided_at FROM pad_files").fetchall()
        conn.execute("DROP TABLE pad_files")
        conn.execute("""
            CREATE TABLE pad_files (
                path TEXT PRIMARY KEY, state TEXT NOT NULL,
                project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
                folder TEXT NOT NULL DEFAULT '', session TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT '',
                bytes INTEGER NOT NULL DEFAULT 0, mtime REAL NOT NULL DEFAULT 0,
                copy TEXT NOT NULL DEFAULT '', decided_at REAL NOT NULL)""")
        # A file 2.5.0 kept is already a note or a picture; it is not offered
        # again, the same as a skipped one.
        conn.executemany(
            "INSERT INTO pad_files(path, state, decided_at) VALUES (?, 'skipped', ?)",
            [(r["path"], r["decided_at"]) for r in old])


# ── v3 ──────────────────────────────────────────────────────────────────────
DEFAULT_FOLDER = "Scratch"


def default_folder(conn: sqlite3.Connection, place: Optional[int]) -> int:
    """A place's Scratch folder - where a note with nowhere else to go is
    filed. v3 has no Unfiled: every note is in a folder. Found by name, so a
    folder the user renamed stops being the default and a new Scratch is made
    the next time one is needed."""
    return _folder_called(conn, place, DEFAULT_FOLDER)


def _folder_called(conn: sqlite3.Connection, place: Optional[int], name: str) -> int:
    """A place's note folder of that name, made when it is missing."""
    owner = "project_id = ?" if place else "project_id IS NULL"
    args: tuple[Any, ...] = (place,) if place else ()
    row = conn.execute(
        f"SELECT id FROM note_folders WHERE {owner} AND name = ? COLLATE NOCASE ORDER BY id LIMIT 1",
        (*args, name)).fetchone()
    if row:
        return int(row[0])
    order = conn.execute(
        f"SELECT COALESCE(MAX(sort_order), -1) + 1 FROM note_folders WHERE {owner}", args).fetchone()[0]
    cur = conn.execute(
        "INSERT INTO note_folders(project_id, name, sort_order, created_at) VALUES (?, ?, ?, ?)",
        (place, name, order, time.time()))
    return int(cur.lastrowid)


def spread_colors(conn: sqlite3.Connection) -> int:
    """Once (3.2): every project was made tan unless the user picked a
    colour, so the rail was one colour (49 of 51). The tan ones take the
    palette in rail order - least used first, never the colour of the row
    above - and the colours the user chose stay."""
    from .db import pick_color
    if conn.execute("SELECT 1 FROM settings WHERE key = 'v32_colors'").fetchone():
        return 0
    rows = conn.execute("SELECT id, color FROM projects ORDER BY sort_order, id").fetchall()
    used: dict[str, int] = {}
    for row in rows:
        if row["color"] != "tan":
            used[row["color"]] = used.get(row["color"], 0) + 1
    above, moved = "", 0
    for row in rows:
        color = row["color"]
        if color == "tan":
            color = pick_color(used, above)
            used[color] = used.get(color, 0) + 1
            conn.execute("UPDATE projects SET color = ? WHERE id = ?", (color, row["id"]))
            moved += 1
        above = color
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('v32_colors', 'true')")
    return moved


def more_hidden_commands(conn: sqlite3.Connection) -> None:
    """3.7's longer hidden_commands list, once, for a notebook that stored its
    own: everything the user added stays. A notebook that never changed the list
    takes the new default by itself. `sed` covers 3.6's `sed -n`."""
    from .config import DEFAULTS
    if conn.execute("SELECT 1 FROM settings WHERE key = 'v37_hidden_commands'").fetchone():
        return
    row = conn.execute("SELECT value FROM settings WHERE key = 'hidden_commands'").fetchone()
    if row:
        have = [e for e in json.loads(row[0]) if e != "sed -n"]
        known = {e.lower() for e in have}
        merged = have + [e for e in DEFAULTS["hidden_commands"] if e.lower() not in known]
        conn.execute("UPDATE settings SET value = ? WHERE key = 'hidden_commands'", (json.dumps(merged),))
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('v37_hidden_commands', 'true')")


def sessions_read_again(conn: sqlite3.Connection, log_name: Callable[[str], str]) -> None:
    """3.20.1 reads two things of a log it did not before: the name a session was
    given - the desktop app's have no other - and that it moved to another
    folder. Once, the sessions that could be either are read again."""
    if conn.execute("SELECT 1 FROM settings WHERE key = 'v3201_sessions'").fetchone():
        return
    for row in conn.execute("SELECT session_id, cwd, path, title FROM claude_sessions").fetchall():
        if not row["title"] or log_name(row["cwd"]) != os.path.basename(os.path.dirname(row["path"])).lower():
            conn.execute("UPDATE claude_sessions SET size = 0, mtime = 0 WHERE session_id = ?", (row["session_id"],))
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('v3201_sessions', 'true')")


LIBRARY_FOLDER = "Library"


def has_library(conn: sqlite3.Connection) -> bool:
    """Whether there are Library files still to become notes."""
    return "library_docs" in _tables(conn) and bool(
        conn.execute("SELECT 1 FROM library_docs LIMIT 1").fetchone())


def library_to_notes(conn: sqlite3.Connection) -> int:
    """3.17: the Library is gone, and each of its files is a note - text, as
    it was, in a folder called Library in General. Its title is the path it
    had on the shelf, and its dates are the file's own, so seventy files do
    not arrive as the newest notes there are. A Library that was switched off
    was out of sight by choice, and its notes are archived. The tables go with it; an older
    Sijil that opens the notebook makes them again, empty, and anything put in
    them comes along the next time."""
    present = _tables(conn)
    if "library_docs" not in present:
        return 0
    folders = {int(r["id"]): (r["parent_id"], r["name"])
               for r in conn.execute("SELECT id, parent_id, name FROM library_folders")}
    tops = sum(1 for parent, _ in folders.values() if not parent)

    def trail(folder_id: Optional[int]) -> list[str]:
        out: list[str] = []
        seen: set[int] = set()
        while folder_id and folder_id in folders and folder_id not in seen:
            seen.add(folder_id)
            parent, name = folders[folder_id]
            # One folder holding everything says nothing about any file in it.
            if parent or tops > 1:
                out.insert(0, name)
            folder_id = parent
        return out

    rows = conn.execute("SELECT * FROM library_docs ORDER BY id").fetchall()
    if rows:
        shelf = _folder_called(conn, None, LIBRARY_FOLDER)
        off = conn.execute("SELECT 1 FROM settings WHERE key = 'show_library'"
                           " AND value = 'false'").fetchone()
        for r in rows:
            at = r["written_at"] or r["imported_at"]
            conn.execute(
                "INSERT INTO notes(project_id, folder_id, title, body, char_count, plain,"
                " archived, created_at, updated_at) VALUES (NULL,?,?,?,?,1,?,?,?)",
                (shelf, " / ".join([*trail(r["folder_id"]), r["name"]]), r["body"], len(r["body"]),
                 1 if off else 0, at, at))
    conn.execute("DROP TABLE library_docs")
    conn.execute("DROP TABLE library_folders")
    return len(rows)


def has_command_tabs(conn: sqlite3.Connection) -> bool:
    """Whether a place still has tabs inside its Commands."""
    return bool(conn.execute("SELECT 1 FROM command_tabs LIMIT 1").fetchone())


def command_tabs_to_groups(conn: sqlite3.Connection) -> int:
    """3.17: Commands is one list of groups again. A tab (3.6) becomes a group
    of its name for the commands that were loose in it, followed by the groups
    it held; a tab with nothing loose needs no group. A group of that name
    already there takes them."""
    tabs = conn.execute("SELECT * FROM command_tabs ORDER BY sort_order, id").fetchall()
    for place in {t["project_id"] for t in tabs}:
        groups = conn.execute("SELECT id, name, tab_id FROM command_groups WHERE project_id IS ?"
                              " ORDER BY sort_order, id", (place,)).fetchall()
        mine = [t for t in tabs if t["project_id"] == place]
        known = {t["id"] for t in mine}
        order = [g["id"] for g in groups if g["tab_id"] not in known]
        for t in mine:
            loose = conn.execute("SELECT 1 FROM commands WHERE tab_id = ? AND group_id IS NULL",
                                 (t["id"],)).fetchone()
            if loose:
                same = next((g["id"] for g in groups if g["name"].casefold() == t["name"].casefold()), None)
                gid = same or conn.execute(
                    "INSERT INTO command_groups(project_id, name, sort_order, created_at) VALUES (?,?,0,?)",
                    (place, t["name"], t["created_at"])).lastrowid
                conn.execute("UPDATE commands SET group_id = ? WHERE tab_id = ? AND group_id IS NULL",
                             (gid, t["id"]))
                if not same:
                    order.append(gid)
            order += [g["id"] for g in groups if g["tab_id"] == t["id"]]
        for i, gid in enumerate(order):
            conn.execute("UPDATE command_groups SET sort_order = ? WHERE id = ?", (i, gid))
    conn.execute("UPDATE command_groups SET tab_id = NULL WHERE tab_id IS NOT NULL")
    conn.execute("UPDATE commands SET tab_id = NULL WHERE tab_id IS NOT NULL")
    conn.execute("DELETE FROM command_tabs")
    return len(tabs)


def has_picture_extras(conn: sqlite3.Connection) -> bool:
    """Whether a picture still has a title of its own, or is pinned."""
    return bool(conn.execute("SELECT 1 FROM media WHERE title != '' OR pinned != 0 LIMIT 1").fetchone())


def pictures_keep_a_caption(conn: sqlite3.Connection) -> int:
    """3.17: a picture has one text, its caption, and no pin. A title goes on
    top of the caption, unless the caption says it already."""
    moved = conn.execute(
        "UPDATE media SET caption = CASE WHEN caption = '' THEN title"
        " WHEN instr(caption, title) THEN caption ELSE title || char(10) || caption END"
        " WHERE title != ''").rowcount
    conn.execute("UPDATE media SET title = '', pinned = 0 WHERE title != '' OR pinned != 0")
    return moved


def drop_made_descriptions(conn: sqlite3.Connection) -> int:
    """A project's "Claude Code sessions from <path>." was written once, when
    sync made it, and went stale when the folder moved. The header reads it
    from the links now; the made-up ones go - text the user wrote stays.
    Runs on every open (an older Sijil can still write one)."""
    return conn.execute(
        "UPDATE projects SET description = '' WHERE description LIKE 'Claude Code sessions from %.'"
    ).rowcount


def file_unfiled(conn: sqlite3.Connection) -> int:
    """Every note in no folder goes to its place's Scratch folder. Runs on
    every open: cheap when there is nothing to do, and it also catches a note
    an older Sijil filed nowhere while sharing this notebook."""
    places = [r[0] for r in conn.execute(
        "SELECT DISTINCT project_id FROM notes WHERE folder_id IS NULL").fetchall()]
    moved = 0
    for place in places:
        folder = default_folder(conn, place)
        owner = "project_id = ?" if place else "project_id IS NULL"
        args: tuple[Any, ...] = (place,) if place else ()
        moved += conn.execute(
            f"UPDATE notes SET folder_id = ? WHERE folder_id IS NULL AND {owner}",
            (folder, *args)).rowcount
    return moved


# What makes a note Markdown rather than text: something that renders
# differently. Lists and plain paragraphs read the same either way.
_MD_SIGNS = re.compile(
    r"^#{1,6}\s+\S"                 # a heading
    r"|^\s*```"                     # a fenced block
    r"|^\s*\|?[\s:|-]*-[-\s:|]*\|"  # a table's delimiter row
    r"|`[^`\n]+`"                   # inline code, click to copy
    r"|\*\*[^*\n]+\*\*"             # bold
    r"|\[[^\]\n]+\]\([^)\s]+\)",    # a link, or a picture: ![..](media:12)
    re.M)


def note_formats_v3(conn: sqlite3.Connection) -> Optional[dict[str, int]]:
    """Once: v3 notes are text unless they are Markdown, and `plain` is that
    format (1 text, 0 Markdown). A note from before, never marked either way,
    stays Markdown only if it uses markdown - a heading, code, a table, a
    link or a picture; anything else is text, always edited, with no Read
    view. A file-backed note is what its extension says. Only the view
    changes: no text is touched, and Markdown is one click away."""
    done = conn.execute("SELECT 1 FROM settings WHERE key = 'v3_note_formats'").fetchone()
    if done:
        return None
    rows = conn.execute("SELECT id, body, file_path FROM notes WHERE plain = 0").fetchall()
    to_text = []
    for row in rows:
        path = (row["file_path"] or "").lower()
        if path:
            if not path.endswith((".md", ".markdown")):
                to_text.append(row["id"])
        elif not _MD_SIGNS.search((row["body"] or "")[:200_000]):
            to_text.append(row["id"])
    for note_id in to_text:
        conn.execute("UPDATE notes SET plain = 1 WHERE id = ?", (note_id,))
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('v3_note_formats', 'true')")
    return {"markdown": len(rows) - len(to_text), "text": len(to_text)}


# ── 3.16 ────────────────────────────────────────────────────────────────────


def marks_to_tags(conn: sqlite3.Connection) -> int:
    """Once (3.16): Remember, Important, Later and a response's pin are gone -
    hardly anything was ever marked. What was marked keeps the word as a
    tag, so it can still be found. A note's pin stays: it puts the note on
    top. The columns stay too, so an older Sijil still opens the notebook."""
    if conn.execute("SELECT 1 FROM settings WHERE key = 'v316_marks'").fetchone():
        return 0
    moved = 0
    for mark in ("remember", "important", "later", "pinned"):
        for kind, table in (("response", "responses"), ("note", "notes")):
            if mark == "pinned" and kind == "note":
                continue
            ids = [r[0] for r in conn.execute(f"SELECT id FROM {table} WHERE {mark} = 1").fetchall()]
            if not ids:
                continue
            conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (mark,))
            tag = conn.execute("SELECT id FROM tags WHERE name = ?", (mark,)).fetchone()[0]
            conn.executemany("INSERT OR IGNORE INTO item_tags(kind, item_id, tag_id) VALUES (?,?,?)",
                             [(kind, i, tag) for i in ids])
            moved += len(ids)
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('v316_marks', 'true')")
    return moved


def files_into_notes(conn: sqlite3.Connection) -> int:
    """A note could be a text file on disk until 3.16; now every note's text
    is in the notebook. One that was a file takes the file's text - the file
    itself is left as it is. Runs on every open: a restored backup, or an
    older Sijil, can still bring one. A file that cannot be read leaves a
    note that says where it was."""
    from . import textfile
    rows = conn.execute("SELECT id, title, file_path FROM notes WHERE file_path != ''").fetchall()
    for row in rows:
        path = Path(row["file_path"])
        try:
            body = clean_text(textfile.read(path)["text"])
        except (textfile.FileProblem, OSError):
            body = f"This note was the file {path}, which could not be read."
        conn.execute("UPDATE notes SET title = ?, body = ?, char_count = ?, file_path = '' WHERE id = ?",
                     (row["title"] or path.name, body, len(body), row["id"]))
    return len(rows)


def claude_mem_tab(conn: sqlite3.Connection) -> None:
    """Once (3.16): `claude_mem` was a second switch for what Settings › Tabs
    already says. Where it was off, the tab is hidden - everywhere, and in a
    project with a list of its own."""
    if conn.execute("SELECT 1 FROM settings WHERE key = 'v316_cmem'").fetchone():
        return
    stored = {r["key"]: r["value"] for r in conn.execute(
        "SELECT key, value FROM settings WHERE key IN ('claude_mem', 'hidden_tabs', 'place_overrides')")}
    if stored.get("claude_mem") != "true":
        if "hidden_tabs" in stored:
            hidden = json.loads(stored["hidden_tabs"])
            if "cmem" not in hidden:
                conn.execute("UPDATE settings SET value = ? WHERE key = 'hidden_tabs'",
                             (json.dumps([*hidden, "cmem"]),))
        places = json.loads(stored.get("place_overrides") or "{}")
        for own in places.values():
            if "hidden_tabs" in own and "cmem" not in own["hidden_tabs"]:
                own["hidden_tabs"] = [*own["hidden_tabs"], "cmem"]
        if places:
            conn.execute("UPDATE settings SET value = ? WHERE key = 'place_overrides'", (json.dumps(places),))
    conn.execute("DELETE FROM settings WHERE key = 'claude_mem'")
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('v316_cmem', 'true')")
