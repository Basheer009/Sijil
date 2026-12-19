"""Older notebooks, built by hand in their old shapes, opened by today's
`Database`: the upgrades in `legacy.py` that run inside `Database._open`.
Each one must convert once, and a second open must change nothing."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from sijil.db import Database

# The v1 tables as v1 made them (trimmed to the ones a v1 notebook needs;
# from `git show last-with-importer:sijil/db.py`).
V1_SCHEMA = """
CREATE TABLE projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, slug TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT 'tan', description TEXT NOT NULL DEFAULT '',
    separator TEXT NOT NULL DEFAULT '', reserved TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE scopes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT 'tan',
    status TEXT NOT NULL DEFAULT 'active', sort_order INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    scope_id INTEGER REFERENCES scopes(id) ON DELETE CASCADE,
    name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'custom', color TEXT NOT NULL DEFAULT 'tan',
    sort_order INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    scope_id INTEGER REFERENCES scopes(id) ON DELETE SET NULL,
    title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'done', user_edited INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0, starred INTEGER NOT NULL DEFAULT 0,
    source_file TEXT NOT NULL DEFAULT '', source_ord INTEGER NOT NULL DEFAULT 0,
    source_key TEXT NOT NULL DEFAULT '', char_count INTEGER NOT NULL DEFAULT 0,
    arabic_fixed INTEGER NOT NULL DEFAULT 0,
    occurred_at REAL NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, sort_order INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL, done_at REAL NOT NULL DEFAULT 0);
CREATE TABLE tags (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
                   color TEXT NOT NULL DEFAULT 'tan');
CREATE TABLE entry_tags (
    entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (entry_id, tag_id));
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

T = 1_764_000_000.0   # late 2025


def dump(path: Path) -> list[str]:
    """Everything in a closed notebook, as SQL, to compare two opens."""
    conn = sqlite3.connect(path)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


def reopen_changes_nothing(path: Path) -> None:
    before, backups = dump(path), sorted((path.parent / "backups").glob("*.db"))
    db = Database(path)
    assert not db.migrated and not db.merged
    db.close()
    assert dump(path) == before
    assert sorted((path.parent / "backups").glob("*.db")) == backups, "a second open took a snapshot"


def query(path: Path, sql: str, args: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def tags_of(path: Path, kind: str, item_id: int) -> set[str]:
    return {r["name"] for r in query(path, "SELECT t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id"
                                           " WHERE it.kind = ? AND it.item_id = ?", (kind, item_id))}


def fresh(path: Path) -> sqlite3.Connection:
    """A notebook in today's shape, open for the test to age it by hand."""
    Database(path).close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


# ── v1 → v2 ─────────────────────────────────────────────────────────────────


def test_v1_notebook_is_converted_by_author(sandbox):
    path = sandbox.db_file
    conn = sqlite3.connect(path)
    conn.executescript(V1_SCHEMA)
    conn.executemany("INSERT INTO projects(id, name, slug, reserved, created_at, updated_at) VALUES (?,?,?,?,?,?)", [
        (1, "Notes", "notes", "notes", T, T),        # v1's notes home: becomes General
        (2, "lantern", "lantern", "", T, T),
        (3, "orchard", "orchard", "", T, T),         # nothing but pieces of old .txt files
    ])
    conn.executemany("INSERT INTO scopes(id, project_id, name, created_at, updated_at) VALUES (?,?,?,?,?)",
                     [(1, 2, "Main", T, T), (2, 2, "wicks", T, T)])
    conn.executemany("INSERT INTO lists(id, project_id, name, kind, created_at) VALUES (?,?,?,?,?)", [
        (1, 2, "Responses", "responses", T), (2, 2, "Important", "important", T),
        (3, 2, "Things to do later", "custom", T), (4, 2, "Recipes", "custom", T),
        (5, 1, "Notes", "notes", T), (6, 3, "Responses", "responses", T),
    ])
    entry = ("INSERT INTO entries(id, project_id, list_id, scope_id, title, body, starred, source_file,"
             " source_ord, source_key, occurred_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)")
    conn.executemany(entry, [
        (1, 2, 1, 1, "", "Trim the wick to a flat edge.", 0, "s1.jsonl", 0, "claude:s1:u1", T, T, T),
        (2, 2, 1, 1, "", "Use lamp oil, never petrol.", 1, "s1.jsonl", 0, "claude:s1:u2", T + 1, T, T),
        (3, 2, 2, 1, "", "Buy more lamp oil", 0, "", 0, "", T + 2, T, T),
        (4, 2, 3, 1, "Tonight", "Refill the lantern before dusk", 0, "", 0, "", T + 3, T, T),
        (5, 2, 4, 2, "Beeswax wicks", "Two parts beeswax\r\none part cotton", 0, "", 0, "", T + 4, T, T),
        (6, 1, 5, None, "", "A general thought about light", 0, "", 0, "", T + 5, T, T),
        (7, 3, 6, None, "", "Pears ripen off the tree.", 0, "orchard/pears.txt", 0, "", T + 6, T, T),
        (8, 3, 6, None, "", "Pick them hard and green.", 0, "orchard/pears.txt", 1, "", T + 7, T, T),
    ])
    conn.execute("INSERT INTO tags(id, name) VALUES (1, 'oil')")
    conn.execute("INSERT INTO entry_tags(entry_id, tag_id) VALUES (2, 1)")
    conn.executemany("INSERT INTO settings(key, value) VALUES (?, ?)",
                     [("theme", '"light"'), ("v1_only_setting", '"gone"')])
    conn.commit()
    conn.close()

    db = Database(path)
    assert db.migrated["responses"] == 2 and db.migrated["todos"] == 1
    assert db.migrated["shelved_projects"] == 1
    assert db.settings()["theme"] == "light"
    db.close()

    # The v1 file was snapshotted before a row changed.
    assert len(list((sandbox.data / "backups").glob("*pre-v2*.db"))) == 1
    tables = {r["name"] for r in query(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert not tables & {"entries", "lists", "scopes", "entry_tags"}
    assert "reserved" not in {r["name"] for r in query(path, "PRAGMA table_info(projects)")}
    assert not query(path, "SELECT 1 FROM settings WHERE key = 'v1_only_setting'")

    # Projects: the notes home is General now, orchard became a note.
    assert [r["name"] for r in query(path, "SELECT name FROM projects")] == ["lantern"]
    responses = query(path, "SELECT * FROM responses ORDER BY occurred_at")
    assert [r["origin"] for r in responses] == ["claude", "claude"]
    assert responses[0]["source_key"] == "claude:s1:u1"
    # Starred meant Important; 3.16 then made the mark a tag, beside the old one.
    assert tags_of(path, "response", responses[1]["id"]) == {"oil", "important"}

    notes = {r["body"]: r for r in query(path, "SELECT n.*, f.name AS folder FROM notes n"
                                               " JOIN note_folders f ON f.id = n.folder_id")}
    oil = notes["Buy more lamp oil"]
    assert oil["project_id"] is not None and oil["folder"] == "Scratch"
    assert tags_of(path, "note", oil["id"]) == {"important"}
    wax = notes["Two parts beeswax\none part cotton"]       # \r\n stored as \n
    assert wax["folder"] == "Recipes" and wax["title"] == "Beeswax wicks"
    assert tags_of(path, "note", wax["id"]) == {"wicks"}    # a scope other than Main
    general = notes["A general thought about light"]
    assert general["project_id"] is None and general["folder"] == "Scratch"
    assert all(n["plain"] == 1 for n in notes.values())     # no markdown in any of them

    todo = query(path, "SELECT * FROM todos")
    assert [t["text"] for t in todo] == ["Tonight\nRefill the lantern before dusk"]

    # The pieces of pears.txt are one file again, and that file a note.
    doc = query(path, "SELECT n.*, f.name AS folder FROM notes n"
                      " JOIN note_folders f ON f.id = n.folder_id WHERE f.name = 'Library'")
    assert [(d["title"], d["project_id"]) for d in doc] == [("orchard / pears.txt", None)]
    assert doc[0]["body"] == "Pears ripen off the tree.\n\n***\n\nPick them hard and green."

    reopen_changes_nothing(path)


# ── 3.17: the Library becomes notes ─────────────────────────────────────────


def shelf(path, *, shown):
    """A 3.16 notebook with files in its Library: one loose, one nested."""
    from sijil import legacy
    conn = fresh(path)
    for statement in legacy._LIBRARY_TABLES.split(";"):
        conn.execute(statement)
    conn.execute("INSERT INTO library_folders(id, parent_id, name, created_at) VALUES (1, NULL, 'Old', ?)", (T,))
    conn.execute("INSERT INTO library_folders(id, parent_id, name, created_at) VALUES (2, 1, 'work', ?)", (T,))
    conn.executemany("INSERT INTO library_docs(folder_id, name, body, separator, written_at, imported_at, updated_at)"
                     " VALUES (?,?,?,?,?,?,?)",
                     [(2, "plan.txt", "one\n***\n# two", "***", T, T + 9, T + 9), (None, "loose.md", "# hi", "", 0, T + 5, T + 5)])
    conn.execute("INSERT INTO settings(key, value) VALUES ('show_library', ?)", ("true" if shown else "false",))
    conn.commit()
    conn.close()


def test_library_files_become_notes(sandbox):
    path = sandbox.db_file
    shelf(path, shown=True)
    Database(path).close()
    rows = query(path, "SELECT n.*, f.name AS folder FROM notes n JOIN note_folders f ON f.id = n.folder_id ORDER BY n.id")
    assert [(r["title"], r["body"], r["created_at"], r["folder"], r["plain"], r["archived"]) for r in rows] == [
        ("work / plan.txt", "one\n***\n# two", T, "Library", 1, 0), ("loose.md", "# hi", T + 5, "Library", 1, 0)]
    assert not query(path, "SELECT 1 FROM sqlite_master WHERE name LIKE 'library_%'")
    assert len(list((sandbox.data / "backups").glob("*pre-3.17*.db"))) == 1
    db = Database(path)                                     # and they are found by search
    assert [g["total"] for g in db.search_all("plan") if g["kind"] == "note"] == [1]
    db.close()
    reopen_changes_nothing(path)


def test_a_library_out_of_sight_stays_out_of_sight(sandbox):
    shelf(sandbox.db_file, shown=False)
    Database(sandbox.db_file).close()
    assert [r["archived"] for r in query(sandbox.db_file, "SELECT archived FROM notes")] == [1, 1]


# ── 3.17: tabs inside Commands are groups ────────────────────────────────────


def test_command_tabs_become_groups(sandbox):
    path = sandbox.db_file
    conn = fresh(path)
    conn.execute("INSERT INTO projects(id, name, slug, created_at, updated_at) VALUES (5, 'tidepool', 'tidepool', ?, ?)", (T, T))
    conn.executemany("INSERT INTO command_tabs(id, project_id, name, sort_order, created_at) VALUES (?,?,?,?,?)",
                     [(1, 5, "Deploy", 0, T), (2, 5, "Build", 1, T), (3, None, "Empty", 0, T)])
    conn.executemany("INSERT INTO command_groups(id, project_id, tab_id, name, sort_order, created_at) VALUES (?,?,?,?,?,?)",
                     [(1, 5, 1, "Servers", 0, T), (2, 5, None, "build", 1, T)])
    conn.executemany("INSERT INTO commands(project_id, group_id, tab_id, body, created_at, updated_at) VALUES (5,?,?,?,?,?)",
                     [(None, None, "top", T, T), (None, 1, "push", T, T), (1, 1, "restart", T, T), (None, 2, "make", T, T)])
    conn.commit()
    conn.close()
    Database(path).close()
    db = Database(path)
    names = {g["id"]: g["name"] for g in db.command_groups(5)}
    # Main's groups first, then each tab's own commands and its groups.
    assert list(names.values()) == ["build", "Deploy", "Servers"]
    assert {c["body"]: names.get(c["group_id"]) for c in db.commands(5)} == {
        "top": None, "push": "Deploy", "restart": "Servers", "make": "build"}
    assert not db.command_groups(None)
    db.close()
    reopen_changes_nothing(path)


# ── 3.17: a picture has a caption, and no title or pin ───────────────────────


def test_picture_titles_join_the_caption(sandbox):
    path = sandbox.db_file
    conn = fresh(path)
    conn.executemany("INSERT INTO media(sha, ext, width, height, bytes, title, caption, pinned, occurred_at,"
                     " created_at, updated_at) VALUES (?,'.png',1,1,1,?,?,?,?,?,?)",
                     [("a", "Login", "", 1, T, T, T), ("b", "Login", "The old one", 0, T, T, T),
                      ("c", "Login", "Login, at night", 0, T, T, T), ("d", "", "Only this", 0, T, T, T)])
    conn.commit()
    conn.close()
    Database(path).close()
    assert [(r["caption"], r["title"], r["pinned"]) for r in query(path, "SELECT * FROM media ORDER BY id")] == [
        ("Login", "", 0), ("Login\nThe old one", "", 0), ("Login, at night", "", 0), ("Only this", "", 0)]
    reopen_changes_nothing(path)


# ── 2.5: scratch becomes notes ──────────────────────────────────────────────


def test_scratch_table_becomes_notes_in_a_scratch_folder(sandbox):
    path = sandbox.db_file
    on_disk = sandbox.work / "deploy log.txt"
    on_disk.write_bytes(b"step one\r\nstep two\r\n")
    conn = fresh(path)
    conn.execute("INSERT INTO projects(id, name, slug, created_at, updated_at) VALUES (5, 'tidepool', 'tidepool', ?, ?)", (T, T))
    # 2.4's table, before `file_path` was added to it in 2.4.1.
    conn.executescript("""
        CREATE TABLE scratch (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
            title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
            source_response_id INTEGER REFERENCES responses(id) ON DELETE SET NULL,
            created_at REAL NOT NULL, updated_at REAL NOT NULL);
    """)
    conn.executemany("INSERT INTO scratch(project_id, title, body, created_at, updated_at) VALUES (?,?,?,?,?)", [
        (5, "", "# not a heading\n| not | a table |", T, T + 10),
        (None, "loose", "General scratch\r\npage", T, T + 20),
    ])
    conn.commit()
    conn.close()

    db = Database(path)
    assert db.merged == {"pages": 2, "places": 2, "files": 0}
    db.close()
    notes = query(path, "SELECT n.*, f.name AS folder FROM notes n JOIN note_folders f ON f.id = n.folder_id"
                        " ORDER BY n.id")
    assert [(n["project_id"], n["folder"], n["plain"]) for n in notes] == [(5, "Scratch", 1), (None, "Scratch", 1)]
    assert notes[0]["body"] == "# not a heading\n| not | a table |" and notes[0]["updated_at"] == T + 10
    assert notes[1]["title"] == "loose" and notes[1]["body"] == "General scratch\npage"
    tables = {r["name"] for r in query(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "scratch" not in tables
    assert len(list((sandbox.data / "backups").glob("*pre-notes*.db"))) == 1
    reopen_changes_nothing(path)

    # 2.4.1: a scratch page could be a file on disk. 2.5 made it a note
    # backed by the file, and 3.16 takes the file's text into the note.
    other = sandbox.data / "older.db"
    conn = fresh(other)
    conn.executescript("""
        CREATE TABLE scratch (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
            title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '',
            source_response_id INTEGER REFERENCES responses(id) ON DELETE SET NULL,
            file_path TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL, updated_at REAL NOT NULL);
    """)
    conn.execute("INSERT INTO scratch(project_id, title, body, file_path, created_at, updated_at)"
                 " VALUES (NULL, '', '', ?, ?, ?)", (str(on_disk), T, T))
    conn.commit()
    conn.close()
    Database(other).close()
    note = query(other, "SELECT * FROM notes")[0]
    assert note["body"] == "step one\nstep two\n" and note["file_path"] == ""
    assert note["title"] == "deploy log.txt"
    assert on_disk.read_bytes() == b"step one\r\nstep two\r\n"   # the file is left alone
    reopen_changes_nothing(other)


# ── 3.16: marks and a response's pin become tags; claude_mem goes ──────────


def test_pre_316_marks_become_tags_and_claude_mem_hides_its_tab(sandbox):
    path = sandbox.db_file
    conn = fresh(path)
    for key in ("v316_marks", "v316_cmem"):
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))
    conn.execute("INSERT INTO projects(id, name, slug, created_at, updated_at) VALUES (7, 'lantern', 'lantern', ?, ?)", (T, T))
    folder = conn.execute("INSERT INTO note_folders(project_id, name, created_at) VALUES (7, 'Scratch', ?)", (T,)).lastrowid
    rows = [  # (body, remember, important, later, pinned)
        ("a turn worth remembering", 1, 0, 0, 0),
        ("an important and pinned turn", 0, 1, 0, 1),
        ("an unmarked turn", 0, 0, 0, 0),
    ]
    for i, (body, rem, imp, later, pin) in enumerate(rows):
        conn.execute("INSERT INTO responses(project_id, body, source_key, remember, important, later, pinned,"
                     " occurred_at, created_at, updated_at) VALUES (7,?,?,?,?,?,?,?,?,?)",
                     (body, f"claude:s9:u{i}", rem, imp, later, pin, T + i, T, T))
    conn.execute("INSERT INTO notes(project_id, folder_id, body, later, pinned, created_at, updated_at)"
                 " VALUES (7, ?, 'a note for later, pinned', 1, 1, ?, ?)", (folder, T, T))
    # claude-mem was switched off, and a project had its own hidden tabs.
    conn.executemany("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", [
        ("claude_mem", "false"),
        ("hidden_tabs", json.dumps(["media"])),
        ("place_overrides", json.dumps({"7": {"hidden_tabs": ["pad"]}, "8": {"note_margins": "none"}})),
    ])
    conn.commit()
    conn.close()

    db = Database(path)
    settings = db.settings()
    db.close()
    by_body = {r["body"]: r["id"] for r in query(path, "SELECT id, body FROM responses")}
    assert tags_of(path, "response", by_body["a turn worth remembering"]) == {"remember"}
    assert tags_of(path, "response", by_body["an important and pinned turn"]) == {"important", "pinned"}
    assert tags_of(path, "response", by_body["an unmarked turn"]) == set()
    note = query(path, "SELECT id, pinned FROM notes")[0]
    # A note's pin stays a pin - it puts the note on top - and is not a tag.
    assert tags_of(path, "note", note["id"]) == {"later"} and note["pinned"] == 1
    # The columns stay, so an older Sijil still opens the notebook.
    assert query(path, "SELECT remember FROM responses WHERE id = ?", (by_body["a turn worth remembering"],))[0][0] == 1

    assert settings["hidden_tabs"] == ["media", "cmem"]
    assert settings["place_overrides"] == {"7": {"hidden_tabs": ["pad", "cmem"]}, "8": {"note_margins": "none"}}
    assert not query(path, "SELECT 1 FROM settings WHERE key = 'claude_mem'")
    reopen_changes_nothing(path)


# ── v3: notes are text unless they use Markdown ─────────────────────────────


def test_v3_decides_each_old_notes_format_once(sandbox):
    path = sandbox.db_file
    conn = fresh(path)
    conn.execute("DELETE FROM settings WHERE key = 'v3_note_formats'")
    bodies = {
        "## Setup\nrun it": 0,                      # a heading stays Markdown
        "use `make ship` to deploy": 0,             # inline code
        "| a | b |\n|---|---|\n| 1 | 2 |": 0,       # a table
        "just a shopping list\n- eggs\n- milk": 1,  # reads the same either way: text
        "plain words, nothing more": 1,
    }
    for body in bodies:
        # Before v3 every note was Markdown (`plain` 0), and had no folder.
        conn.execute("INSERT INTO notes(project_id, folder_id, body, plain, created_at, updated_at)"
                     " VALUES (NULL, NULL, ?, 0, ?, ?)", (body, T, T))
    conn.commit()
    conn.close()

    db = Database(path)
    assert db.formats == {"markdown": 3, "text": 2}
    db.close()
    got = {r["body"]: r["plain"] for r in query(path, "SELECT body, plain FROM notes")}
    assert got == bodies
    # Every note is in a folder now: General's Scratch, made for them.
    folders = {r["folder_id"] for r in query(path, "SELECT folder_id FROM notes")}
    assert len(folders) == 1 and None not in folders
    reopen_changes_nothing(path)

    # Decided once: a note the user switches back to Markdown stays so.
    conn = sqlite3.connect(path)
    conn.execute("UPDATE notes SET plain = 0 WHERE body = 'plain words, nothing more'")
    conn.commit()
    conn.close()
    Database(path).close()
    assert query(path, "SELECT plain FROM notes WHERE body = 'plain words, nothing more'")[0][0] == 0
