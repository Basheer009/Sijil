"""SQLite persistence for Sijil.

One file holds everything. A single shared connection behind a re-entrant lock
is enough - every statement here is a point lookup or a small LIMITed scan
against a database on the user's own disk, so serialising them costs less than
a connection pool would.

Shape of the notebook
---------------------
The split is by *author*, which is the whole of the v2 design:

    project            a body of work ("tidepool", "pantry")
      responses        what Claude wrote. Filed by session sync, read-only:
                       tag it, move it, delete it - never edit.
      notes            what the user wrote, in folders. Markdown - or, for a
                       pasted log, read as plain text; kept inside Sijil, or
                       the text of a file on disk. Scratch was a table of its
                       own until 2.5; its pages are notes like any other.
      todos            work not done yet, linked to the notes that explain it.
      media            screenshots and images - pasted, dropped, picked up
                       from the screenshot folder, or shown to Claude in a
                       prompt. The pixels live on disk (`media.py`).

Notes, todos and media with `project_id IS NULL` are "General" - the ones
that belong to no project. Responses always belong to one.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import cmdline
from .config import COLOR_ORDER, COLORS, DB_FILE, DEFAULTS, coerce

_SCHEMA = """
-- Groups of projects in the rail (3.8). A project is in one or none.
CREATE TABLE IF NOT EXISTS project_groups (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    slug        TEXT NOT NULL UNIQUE,
    color       TEXT NOT NULL DEFAULT 'tan',
    description TEXT NOT NULL DEFAULT '',
    sort_order  INTEGER NOT NULL DEFAULT 0,
    archived    INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);

-- What Claude wrote. There is no title column: a response is not a document
-- someone named, and the question that produced it (`prompt`) says more about
-- it than any first-line guess could.
CREATE TABLE IF NOT EXISTS responses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    body        TEXT NOT NULL,
    prompt      TEXT NOT NULL DEFAULT '',
    session     TEXT NOT NULL DEFAULT '',      -- the session's own title
    source_key  TEXT NOT NULL DEFAULT '',      -- claude:<session>:<first uuid>
    origin      TEXT NOT NULL DEFAULT 'claude', -- claude | imported
    pinned      INTEGER NOT NULL DEFAULT 0,
    remember    INTEGER NOT NULL DEFAULT 0,
    important   INTEGER NOT NULL DEFAULT 0,
    later       INTEGER NOT NULL DEFAULT 0,
    char_count  INTEGER NOT NULL DEFAULT 0,
    occurred_at REAL NOT NULL,                  -- when the work happened
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_responses_project ON responses(project_id, occurred_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_responses_key ON responses(source_key) WHERE source_key != '';
-- What is only counted is answered from here (3.20.1). A row's own columns come
-- after its text, so a count by model read every response there is, 25 MB of
-- them. In `_NUMBERS_INDEX`, made once `model` is there.

-- What Claude did in each turn lives in a file of its own: _STEPS_SCHEMA.

-- One Claude Code session log as last read (3.4): what the History's session
-- view shows, and `size`/`mtime`, so a sync opens only a file that changed.
CREATE TABLE IF NOT EXISTS claude_sessions (
    session_id  TEXT PRIMARY KEY,
    cwd         TEXT NOT NULL DEFAULT '',
    title       TEXT NOT NULL DEFAULT '',
    branch      TEXT NOT NULL DEFAULT '',
    model       TEXT NOT NULL DEFAULT '',       -- the one most of its answers came from
    models      TEXT NOT NULL DEFAULT '',       -- every model, comma separated
    started_at  REAL NOT NULL DEFAULT 0,
    ended_at    REAL NOT NULL DEFAULT 0,
    path        TEXT NOT NULL DEFAULT '',
    size        INTEGER NOT NULL DEFAULT 0,
    mtime       REAL NOT NULL DEFAULT 0
);

-- What each session used (3.20), by day and model; its agents' apart. In the
-- notebook, since Claude Code deletes the logs it is counted from. `write5`,
-- `write1`: put in the cache for 5 minutes, for an hour. `tier`: '' | fast |
-- long, a price of its own (`tokens.py`). `peak`: the largest context.
CREATE TABLE IF NOT EXISTS token_use (
    session_id  TEXT NOT NULL,
    day         TEXT NOT NULL,                  -- YYYY-MM-DD, local
    model       TEXT NOT NULL,
    tier        TEXT NOT NULL DEFAULT '',
    agent       INTEGER NOT NULL DEFAULT 0,
    calls       INTEGER NOT NULL DEFAULT 0,
    input       INTEGER NOT NULL DEFAULT 0,
    write5      INTEGER NOT NULL DEFAULT 0,
    write1      INTEGER NOT NULL DEFAULT 0,
    read        INTEGER NOT NULL DEFAULT 0,
    output      INTEGER NOT NULL DEFAULT 0,
    peak        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (session_id, day, model, tier, agent)
) WITHOUT ROWID;

-- What a session loaded before its first answer: the total as measured, and
-- the size - never the text - of each part, as JSON.
CREATE TABLE IF NOT EXISTS token_starts (
    session_id  TEXT PRIMARY KEY,
    at          REAL NOT NULL DEFAULT 0,
    model       TEXT NOT NULL DEFAULT '',
    total       INTEGER NOT NULL DEFAULT 0,
    parts       TEXT NOT NULL DEFAULT '[]'
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS note_folders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_folders_project ON note_folders(project_id, sort_order);

CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    folder_id   INTEGER REFERENCES note_folders(id) ON DELETE SET NULL,
    title       TEXT NOT NULL DEFAULT '',
    body        TEXT NOT NULL DEFAULT '',
    pinned      INTEGER NOT NULL DEFAULT 0,
    remember    INTEGER NOT NULL DEFAULT 0,
    important   INTEGER NOT NULL DEFAULT 0,
    later       INTEGER NOT NULL DEFAULT 0,
    archived    INTEGER NOT NULL DEFAULT 0,
    -- The todo whose completion archived this note, so reopening the todo can
    -- bring back exactly those and not one the user archived by hand.
    archived_by INTEGER,
    source_response_id INTEGER REFERENCES responses(id) ON DELETE SET NULL,
    char_count  INTEGER NOT NULL DEFAULT 0,
    -- Read as plain text: the Read view shows it as typed, never as
    -- markdown - a pasted log full of # and | would turn into headings and
    -- broken tables. Editing is the same for every note.
    plain       INTEGER NOT NULL DEFAULT 0,
    -- Until 3.16 a note could be a file on disk. Always '' now: the file's
    -- text is taken into the note on open (`legacy.files_into_notes`).
    file_path   TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_project ON notes(project_id, archived, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_notes_source ON notes(source_response_id);
CREATE INDEX IF NOT EXISTS idx_notes_folder ON notes(folder_id, archived, updated_at);

-- `project_id IS NULL` is the General list.
CREATE TABLE IF NOT EXISTS todos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    text       TEXT NOT NULL,
    done       INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    done_at    REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_todos_project ON todos(project_id, done, sort_order);

-- A todo points at the notes that explain it and the responses it came from.
-- One table for both, keyed by kind, so "what does this todo link to" is one
-- query; the triggers below keep it from pointing at something deleted.
CREATE TABLE IF NOT EXISTS todo_links (
    todo_id   INTEGER NOT NULL REFERENCES todos(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL,                 -- note | response | media
    target_id INTEGER NOT NULL,
    PRIMARY KEY (todo_id, kind, target_id)
);
CREATE INDEX IF NOT EXISTS idx_todo_links_target ON todo_links(kind, target_id);

-- A todo given to Claude (4.0, `runs.py`): a background session of Claude
-- Code's own, by its id there. The newest of a todo is the one on screen.
CREATE TABLE IF NOT EXISTS todo_runs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    todo_id    INTEGER NOT NULL REFERENCES todos(id) ON DELETE CASCADE,
    job_id     TEXT NOT NULL DEFAULT '',      -- what `claude agents` calls it
    session_id TEXT NOT NULL DEFAULT '',
    folder     TEXT NOT NULL DEFAULT '',      -- the project's, where it was started
    mode       TEXT NOT NULL DEFAULT 'look',  -- look | change
    model      TEXT NOT NULL DEFAULT '',      -- '' is the project's own
    sent       TEXT NOT NULL DEFAULT '',      -- the last message it was given
    worktree   TEXT NOT NULL DEFAULT '',      -- its copy of the project, and
    base       TEXT NOT NULL DEFAULT '',      -- the commit that copy began on
    state      TEXT NOT NULL DEFAULT 'working', -- working | asks | answered | failed | stopped | gone
    waits      TEXT NOT NULL DEFAULT '',      -- what it asks leave for
    said       TEXT NOT NULL DEFAULT '',      -- its answer
    changes    TEXT NOT NULL DEFAULT '[]',    -- JSON: the files it changed
    context    INTEGER NOT NULL DEFAULT 0,    -- tokens in front of it at its last step
    started_at REAL NOT NULL,
    asked_at   REAL NOT NULL,                 -- when `sent` went
    ended_at   REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_todo_runs_todo ON todo_runs(todo_id);

-- Every request Sijil made of a model (Claude through `claude -p`, or a local
-- one through Ollama): what was asked, the text sent, what came back. The
-- user asked to see exactly what went through. The newest AI_LOG_KEEP stay.
CREATE TABLE IF NOT EXISTS ai_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          REAL NOT NULL,
    task        TEXT NOT NULL DEFAULT '',     -- title | command | todos | ask (to 3.16: digest, related, link, commands)
    target      TEXT NOT NULL DEFAULT '',     -- what it was about, in words
    provider    TEXT NOT NULL DEFAULT '',     -- claude | ollama
    model       TEXT NOT NULL DEFAULT '',
    instruction TEXT NOT NULL DEFAULT '',
    sent        TEXT NOT NULL DEFAULT '',
    cut         INTEGER NOT NULL DEFAULT 0,   -- characters left off the end
    answer      TEXT NOT NULL DEFAULT '',
    error       TEXT NOT NULL DEFAULT '',
    ms          INTEGER NOT NULL DEFAULT 0
);

-- Every tool call a Claude Code session made through SijilMCP (3.12): which
-- tool, what it asked, from which folder, and the head of what it was told.
-- The newest MCP_LOG_KEEP stay. A call made while Sijil was closed never
-- reaches it - SijilMCP told the session so itself.
CREATE TABLE IF NOT EXISTS mcp_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          REAL NOT NULL,
    tool        TEXT NOT NULL DEFAULT '',
    arguments   TEXT NOT NULL DEFAULT '',     -- JSON, as sent
    cwd         TEXT NOT NULL DEFAULT '',     -- the session's folder
    place       TEXT NOT NULL DEFAULT '',     -- the project it read as, by name then
    client      TEXT NOT NULL DEFAULT '',     -- "claude-code 2.1.3"
    answer      TEXT NOT NULL DEFAULT '',     -- the first MCP_LOG_CHARS
    answer_chars INTEGER NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    ms          INTEGER NOT NULL DEFAULT 0
);

-- Claude Code's settings files as last seen (3.15), flat and with secrets
-- hidden, and every difference found since. Not the files themselves.
CREATE TABLE IF NOT EXISTS claude_files (
    path        TEXT PRIMARY KEY,
    picture     TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS claude_changes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          REAL NOT NULL,                -- when the file was written
    kind        TEXT NOT NULL DEFAULT '',     -- user | local | project | mcp | claude | plugins
    path        TEXT NOT NULL DEFAULT '',
    folder      TEXT NOT NULL DEFAULT '',     -- '' is everywhere
    key         TEXT NOT NULL DEFAULT '[]',   -- JSON: the value's path in the file
    old         TEXT,                         -- JSON, NULL when it was not there
    new         TEXT,
    by_sijil    INTEGER NOT NULL DEFAULT 0
);

-- Tabs inside Commands (3.6 to 3.16): groups do the job since 3.17. Empty,
-- and kept for the `tab_id` columns that point at it.
CREATE TABLE IF NOT EXISTS command_tabs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);

-- A place's groups of commands (3.5): Build, Tests, the server - named by
-- the user, or "From sessions" for the ones kept from History. A command in
-- none sits at the top, under no heading.
CREATE TABLE IF NOT EXISTS command_groups (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    tab_id      INTEGER REFERENCES command_tabs(id) ON DELETE SET NULL,
    name        TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);

-- Commands the user keeps for a place: a command line (`body`, run by
-- `shell`) or a file to run (`body` is its path), and the folder it has to
-- run in - `cwd` '' is the place's own folder. `project_id IS NULL` is General.
CREATE TABLE IF NOT EXISTS commands (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    group_id    INTEGER REFERENCES command_groups(id) ON DELETE SET NULL,
    tab_id      INTEGER REFERENCES command_tabs(id) ON DELETE SET NULL,
    kind        TEXT NOT NULL DEFAULT 'command',   -- command | file
    title       TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    body        TEXT NOT NULL DEFAULT '',
    cwd         TEXT NOT NULL DEFAULT '',
    shell       TEXT NOT NULL DEFAULT 'powershell', -- powershell | cmd | bash
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL,
    last_run_at REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_commands_project ON commands(project_id, sort_order);

-- Suggested commands the user said no to, by `commands.suggestion_key`, so
-- the project's docs do not offer them again. Suggestions are a project's
-- only: General has no folder to read.
CREATE TABLE IF NOT EXISTS command_ignores (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    key        TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (project_id, key)
);

-- Files in Claude Code's session scratchpads the user kept or skipped, by
-- their path there. A kept file is copied, as it was, to `copy` (relative to
-- the data folder's `scratchpad` folder), so it outlives Windows clearing %TEMP%;
-- the rest of the row describes it for when the original is gone.
CREATE TABLE IF NOT EXISTS pad_files (
    path       TEXT PRIMARY KEY,
    state      TEXT NOT NULL,                -- kept | skipped
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    folder     TEXT NOT NULL DEFAULT '',     -- the Claude folder (mangled cwd)
    session    TEXT NOT NULL DEFAULT '',
    name       TEXT NOT NULL DEFAULT '',
    kind       TEXT NOT NULL DEFAULT '',     -- text | image | file | dir
    bytes      INTEGER NOT NULL DEFAULT 0,
    mtime      REAL NOT NULL DEFAULT 0,
    copy       TEXT NOT NULL DEFAULT '',
    decided_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name  TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT 'tan'
);

CREATE TABLE IF NOT EXISTS item_tags (
    kind    TEXT NOT NULL,                   -- response | note
    item_id INTEGER NOT NULL,
    tag_id  INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (kind, item_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_item_tags_tag ON item_tags(tag_id);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- A response deleted here must not come back on the next sync. The row is
-- gone, so its `source_key` has nowhere left to live - it lives here.
CREATE TABLE IF NOT EXISTS source_tombstones (
    source_key TEXT PRIMARY KEY,
    deleted_at REAL NOT NULL
);

-- One row per Claude Code working directory ever seen. `project_id` is the
-- Sijil project its responses land in; linked=0 means "seen and ignored".
CREATE TABLE IF NOT EXISTS session_links (
    cwd         TEXT PRIMARY KEY,
    folder      TEXT NOT NULL DEFAULT '',
    label       TEXT NOT NULL DEFAULT '',
    project_id  INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    linked      INTEGER NOT NULL DEFAULT 1,
    last_sync   REAL NOT NULL DEFAULT 0,
    last_seen   REAL NOT NULL DEFAULT 0
);

-- A picture, once per place. The file is `media/<sha><ext>`; two places that
-- keep the same screenshot share it. `origin` is how it arrived:
-- paste | file | screenshot | claude.
CREATE TABLE IF NOT EXISTS media (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    sha         TEXT NOT NULL,
    ext         TEXT NOT NULL,
    width       INTEGER NOT NULL DEFAULT 0,
    height      INTEGER NOT NULL DEFAULT 0,
    bytes       INTEGER NOT NULL DEFAULT 0,
    title       TEXT NOT NULL DEFAULT '',       -- until 3.16, as `pinned`: unread
    caption     TEXT NOT NULL DEFAULT '',
    origin      TEXT NOT NULL DEFAULT 'paste',
    source_path TEXT NOT NULL DEFAULT '',
    pinned      INTEGER NOT NULL DEFAULT 0,
    occurred_at REAL NOT NULL,                  -- when it was taken or shown
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_media_place ON media(IFNULL(project_id, 0), sha);
CREATE INDEX IF NOT EXISTS idx_media_when ON media(project_id, occurred_at DESC);

-- The responses a picture was shown to Claude in. Many to many: the same
-- screenshot pasted into three prompts answers three times.
CREATE TABLE IF NOT EXISTS media_links (
    media_id  INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL,                 -- response
    target_id INTEGER NOT NULL,
    PRIMARY KEY (media_id, kind, target_id)
);
CREATE INDEX IF NOT EXISTS idx_media_links_target ON media_links(kind, target_id);

CREATE TRIGGER IF NOT EXISTS responses_unmedia AFTER DELETE ON responses BEGIN
    DELETE FROM media_links WHERE kind = 'response' AND target_id = old.id;
END;
CREATE TRIGGER IF NOT EXISTS media_unlink AFTER DELETE ON media BEGIN
    DELETE FROM todo_links WHERE kind = 'media' AND target_id = old.id;
END;

CREATE TRIGGER IF NOT EXISTS responses_unlink AFTER DELETE ON responses BEGIN
    DELETE FROM todo_links WHERE kind = 'response' AND target_id = old.id;
    DELETE FROM item_tags WHERE kind = 'response' AND item_id = old.id;
END;
CREATE TRIGGER IF NOT EXISTS notes_unlink AFTER DELETE ON notes BEGIN
    DELETE FROM todo_links WHERE kind = 'note' AND target_id = old.id;
    DELETE FROM item_tags WHERE kind = 'note' AND item_id = old.id;
END;
"""

# One FTS index per searchable table, each kept in step by triggers.
_FTS = {
    "responses": ("response_fts", ("prompt", "body")),
    "notes": ("note_fts", ("title", "body")),
}


# What Claude did in a turn besides answering (3.4): the commands it ran,
# the agents it launched and the messages it sent (3.5), with an agent's
# report or a session's reply once it came back. Read from the session log
# with the turn, replaced whole each time the log is read again;
# `responses.commands` / `.agents` / `.messages` count them, for the filters.
#
# Since 3.5 in a file of its own beside the notebook (`sijil-steps.db`,
# attached as `steps`): it is most of the bytes - command output and long
# command lines, well over half the bytes of a busy notebook - and all of it is read
# from Claude's logs, not written by anyone. The launch backups copy the
# notebook only, and Settings can empty it. No foreign key reaches across
# files: a temporary trigger deletes a response's steps with it, and every
# open drops steps whose response is gone (a restored notebook).
_STEPS_SCHEMA = """
CREATE TABLE IF NOT EXISTS steps.response_steps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    response_id INTEGER NOT NULL,
    ord         INTEGER NOT NULL DEFAULT 0,
    kind        TEXT NOT NULL,                  -- command | agent | message
    tool        TEXT NOT NULL DEFAULT '',       -- Bash | PowerShell | the agent's type | who a message went to
    title       TEXT NOT NULL DEFAULT '',       -- the description (a message's summary) Claude gave it
    body        TEXT NOT NULL DEFAULT '',       -- the command line, the agent's prompt, the message
    background  INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT '',       -- a background task's last word; where a message went
    report      TEXT NOT NULL DEFAULT '',       -- what an agent answered, or the reply to a message
    output      TEXT NOT NULL DEFAULT '',       -- a command's output, its start and end
    failed      INTEGER NOT NULL DEFAULT 0,     -- the command said it failed, the message was not sent
    at          REAL NOT NULL DEFAULT 0,
    cmd         TEXT                            -- a command as `command_words` reads it (3.6); NULL: not yet
);
CREATE INDEX IF NOT EXISTS steps.idx_steps_response ON response_steps(response_id, ord);
CREATE INDEX IF NOT EXISTS steps.idx_steps_kind ON response_steps(kind, response_id);
CREATE INDEX IF NOT EXISTS steps.idx_steps_output ON response_steps(kind) WHERE output != '';

-- Which session a message was counted in (3.20): the same one stands in the
-- log of a copied or forked conversation too. Both are digests (`_short`).
-- Out of the notebook, whose backups it would only make heavier.
CREATE TABLE IF NOT EXISTS steps.token_ids (
    id          INTEGER PRIMARY KEY,
    session     INTEGER NOT NULL
);
"""

# After the `cmd` column exists (3.6): the hidden-commands filter reads only
# the index - a step's row carries its output, and reading 25,000 of them
# to look at one short column took the commands view from 0.1 s to 0.9 s.
# Since 3.20.1 it holds all that the list of commands reads of a step: without
# `failed` and `title` SQLite went to the rows after all, 220 MB of them.
_STEPS_INDEX = """
CREATE INDEX IF NOT EXISTS steps.idx_steps_said ON response_steps(kind, response_id, cmd, at, failed, title);
DROP INDEX IF EXISTS steps.idx_steps_cmd;
"""
_NUMBERS_INDEX = ("CREATE INDEX IF NOT EXISTS idx_responses_numbers"
                  " ON responses(project_id, occurred_at DESC, model, source_key)")

_STEP_SAYS = "kind, tool, title, body, background, status, report, output, failed, at"
_STEP_COLUMNS = f"id, response_id, ord, {_STEP_SAYS}"


def _step_row(s: dict[str, Any]) -> tuple[Any, ...]:
    """A step as its row has it, in the order of `_STEP_SAYS`."""
    return (s["kind"], s.get("tool", ""), s.get("title", ""), s.get("body", ""), 1 if s.get("background") else 0,
            s.get("status", ""), s.get("report", ""), s.get("output", ""), 1 if s.get("failed") else 0,
            float(s.get("at") or 0))


def turn_mark(turn: dict[str, Any]) -> int:
    """A turn of a session as one number, to tell whether the log says
    anything new of it. Good for this run of Sijil only."""
    return hash((turn["chars"], turn["prompt"], turn.get("model", ""),
                 tuple((i["sha"], i["source_path"]) for i in turn.get("images", [])),
                 tuple(_step_row(s) for s in turn.get("steps", []))))


def _fts_schema() -> str:
    parts = []
    for table, (fts, cols) in _FTS.items():
        names = ", ".join(cols)
        new = ", ".join(f"new.{c}" for c in cols)
        old = ", ".join(f"old.{c}" for c in cols)
        parts.append(f"""
CREATE VIRTUAL TABLE IF NOT EXISTS {fts} USING fts5(
    {names}, content='{table}', content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);
CREATE TRIGGER IF NOT EXISTS {fts}_ai AFTER INSERT ON {table} BEGIN
    INSERT INTO {fts}(rowid, {names}) VALUES (new.id, {new});
END;
CREATE TRIGGER IF NOT EXISTS {fts}_ad AFTER DELETE ON {table} BEGIN
    INSERT INTO {fts}({fts}, rowid, {names}) VALUES ('delete', old.id, {old});
END;
CREATE TRIGGER IF NOT EXISTS {fts}_au AFTER UPDATE OF {names} ON {table} BEGIN
    INSERT INTO {fts}({fts}, rowid, {names}) VALUES ('delete', old.id, {old});
    INSERT INTO {fts}(rowid, {names}) VALUES (new.id, {new});
END;""")
    return "\n".join(parts)


def _short(text: str) -> int:
    """A text as a whole number SQLite can key on."""
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big", signed=True)


def slugify(text: str, fallback: str = "item") -> str:
    """A URL-ish, ASCII-ish key. Arabic names keep their letters."""
    text = unicodedata.normalize("NFKC", text).strip().lower()
    text = re.sub(r"[\s_/\\]+", "-", text)
    text = re.sub(r"[^\w\-؀-ۿ]", "", text, flags=re.UNICODE)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text or fallback


# What `response_steps.cmd` holds; PRAGMA steps.user_version. 1: `command_words`
# reads every command of a line (3.6.1). 2: `~once` marks what cannot be run
# again; `timeout N` and `cmd /c` are read through (3.7).
_CMD_FORM = 2

# When a step ran: its own time, or its turn's for one from before 3.4's times.
_STEP_WHEN = "CASE WHEN s.at > 0 THEN s.at ELSE r.occurred_at END"
_STEPS_JOINED = "FROM steps.response_steps s JOIN responses r ON r.id = s.response_id"
# A list of commands this long is worth shortening to the ones run twice.
_ONCE_FOLD_OVER = 30


def _log_name(cwd: str) -> str:
    """The name Claude Code gives a folder's logs, lower-cased."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd).lower()


def _as_folder(path: str) -> str:
    """A folder as Git Bash or Windows writes it, compared alike: `/c/x/` and
    `C:\\x` are `c:/x`. Same length as the path it came from, trimmed."""
    path = path.strip().replace("\\", "/")
    drive = re.match(r"^/([a-zA-Z])(?=/|$)", path)
    if drive:
        path = f"{drive.group(1)}:{path[2:]}"
    return path.rstrip("/").lower()


def _inside(cwd: str, folders: Iterable[str]) -> str:
    """A command's folder as the project sees it: '' for the project's own
    folder, `frontend` for one inside it, anything else as it was."""
    if not cwd:
        return cwd
    here = _as_folder(cwd)
    for folder in folders:
        base = _as_folder(folder)
        if here == base:
            return ""
        if base and here.startswith(base + "/"):
            return cwd.strip().replace("\\", "/")[len(base) + 1:].rstrip("/")
    return cwd


def command_words(body: str) -> str:
    """A command line as the hidden_commands setting reads it: the commands
    it runs (`cmdline.parts`), a line each - `cd x && C:\\bin\\rg.exe Foo | head`
    is `rg foo`. Kept beside each step (`cmd`), so the filter stays SQL over
    tens of thousands of commands (3.6)."""
    return "\n".join(cmdline.parts(body))


def hide_entries(hide: Iterable[str]) -> list[str]:
    """The hidden_commands setting, each entry as `cmdline` would write it:
    the entry `cat >` is the `cat>` of a cat that writes a file. What can only
    have run once goes with any list; an empty one, *Hide none*, hides nothing."""
    entries = [re.sub(r"\s+>", ">", " ".join(h.lower().split())) for h in hide if h and h.strip()]
    return [*entries, cmdline.ONCE] if entries else []


@functools.lru_cache(maxsize=8)
def _entry_kinds(entries: tuple[str, ...]) -> tuple[frozenset[str], tuple[str, ...]]:
    """One-word entries, which a set answers, and the rest."""
    return frozenset(e for e in entries if " " not in e), tuple(e for e in entries if " " in e)


def words_hidden(words: str, entries: Iterable[str]) -> bool:
    """An entry hides a command whose words are it or start with it and a
    space: `sed -n` hides `sed -n 1,5p x` and not `sed -i …`. A line is hidden
    only when every command in it is."""
    if not words:
        return False
    ones, many = _entry_kinds(tuple(entries))
    for part in words.split("\n"):
        if part.split(" ", 1)[0] not in ones and not any(part == e or part.startswith(e + " ") for e in many):
            return False
    return True


def session_of(source_key: str) -> str:
    """The Claude session a response came from: `claude:<session>:<uuid>`."""
    parts = (source_key or "").split(":")
    return parts[1] if len(parts) >= 3 and parts[0] == "claude" else ""


_PICTURE_LINE = re.compile(r"^\s*\[Image[ :#][^\]]*\]\s*")


_SUMMARY = "This session is being continued from a previous conversation"


def _said(prompt: str, limit: int = 200) -> str:
    """The first line of a prompt the user typed, past a picture's marks -
    or nothing, for the summary Claude Code writes after a compaction."""
    if prompt.lstrip().startswith(_SUMMARY):
        return ""
    for line in prompt.splitlines():
        line = _PICTURE_LINE.sub("", line).strip()
        if line:
            return first_line(line, limit)
    return ""


def first_line(body: str, limit: int = 96) -> str:
    """First meaningful line of a text, trimmed to something list-sized.

    Leading bullet glyphs and markdown heading marks are stripped: a column of
    identical `●` or `#` prefixes carries no information.
    """
    for raw in (body or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^[#>\-*•●○◆▪·•\s]+", "", line).strip()
        if not line or re.fullmatch(r"[^\w؀-ۿ]+", line):
            continue
        return line[:limit].rstrip() + ("…" if len(line) > limit else "")
    return ""


# A search box is not FTS5 syntax: what the user types is *data*. The one piece
# of syntax worth honouring is the pair they already know from every other
# search box - "a quoted phrase" and a leading - to exclude.
_TERM_RE = re.compile(r'"([^"]*)"|(\S+)')
# A thing named by its number, as SijilMCP's refs name it: note:12, todo 7.
_REF_RE = re.compile(r"^\s*(note|todo|turn|response)\s*[:#]?\s*#?(\d+)\s*$", re.IGNORECASE)
# A token with no letter and no digit in it is dropped rather than quoted: `"?"`
# is an empty FTS5 phrase, and an empty phrase is a syntax error.
_HAS_WORD = re.compile(r"\w", re.UNICODE)


def parse_search(raw: str) -> tuple[list[str], list[str]]:
    """Split a search box into the phrases to find and the ones to exclude.

    `alpha "two words" -beta` -> (["alpha", "two words"], ["beta"]). The
    frontend highlighter parses the box with the same two rules, so what gets
    marked on screen is exactly what was asked for.
    """
    want: list[str] = []
    dont: list[str] = []
    for quoted, bare in _TERM_RE.findall(raw or ""):
        term = quoted or bare
        target = want
        if not quoted and term.startswith("-") and len(term) > 1:
            term, target = term[1:], dont
        term = term.strip()
        if term and _HAS_WORD.search(term):
            target.append(term)
    return want, dont


def _fts_query(raw: str) -> str:
    """Turn a human search box into an FTS5 MATCH expression.

    Every term is quoted, so punctuation a user types is data rather than FTS
    syntax - without it, searching `ABC-6` raises `fts5: syntax error near
    "-"`. A trailing `*` on the last bare word gives prefix search while typing.
    """
    want, dont = parse_search(raw)
    if not want:
        return ""
    parts = []
    for i, term in enumerate(want):
        safe = term.replace('"', '""')
        typing = i == len(want) - 1 and " " not in term and len(term) >= 2
        parts.append(f'"{safe}"*' if typing else f'"{safe}"')
    match = " ".join(parts)
    if dont:
        excl = " OR ".join('"' + t.replace('"', '""') + '"' for t in dont)
        match = f"({match}) NOT ({excl})"
    return match


def _like_pattern(term: str) -> str:
    safe = term.replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_")
    return f"%{safe}%"


def _matched_how(mode: str, query: str) -> str:
    """Which path a query took - "words", "substring", or "" for none.

    Derived the way the filter derives it rather than from the requested mode:
    an FTS query can produce no expression at all (`***`), and then even
    `mode="fts"` ends up scanning.
    """
    if not query.strip():
        return ""
    return "words" if mode != "like" and _fts_query(query) else "substring"


def _text_filter(table: str, alias: str, query: str, mode: str
                 ) -> tuple[list[str], list[str], list[Any]]:
    """The search predicate for one table: FTS when it can, LIKE when it cannot.

    The LIKE branch serves the two queries the index cannot. FTS5 only knows
    whole words, so `ipboard` never finds `clipboard`; and a query of pure
    punctuation tokenizes to nothing, which without this branch adds no
    predicate at all and returns the entire table as a "result".
    """
    if not query.strip():
        return [], [], []
    fts, cols = _FTS[table]
    match = "" if mode == "like" else _fts_query(query)
    if match:
        return ([f"JOIN {fts} x ON x.rowid = {alias}.id"], [f"{fts} MATCH ?"], [match])
    where, args = _like_filter(alias, cols, query)
    return [], where, args


def _like_filter(alias: str, cols: tuple[str, ...], query: str) -> tuple[list[str], list[Any]]:
    """Every wanted term somewhere in one of `cols`, no excluded term in any."""
    where: list[str] = []
    args: list[Any] = []
    want, dont = parse_search(query)
    if not want and not dont:
        want = [query.strip()]
    for term in want:
        where.append("(" + " OR ".join(f"{alias}.{c} LIKE ? ESCAPE '\\'" for c in cols) + ")")
        args += [_like_pattern(term)] * len(cols)
    for term in dont:
        where.append("(" + " AND ".join(f"{alias}.{c} NOT LIKE ? ESCAPE '\\'" for c in cols) + ")")
        args += [_like_pattern(term)] * len(cols)
    return where, args


def snippet(text: str, query: str, width: int = 220) -> str:
    """The stretch of `text` around the first thing the query asked for, on
    one line. A search result that shows the first 200 characters of a 12 KB
    answer shows the wrong 200 characters."""
    text = text or ""
    low = text.lower()
    want, _ = parse_search(query)
    hits = [i for i in (low.find(t.lower()) for t in want) if i >= 0]
    start = max(0, min(hits) - width // 3) if hits else 0
    if start:
        # Start on a word, not halfway through one.
        space = text.find(" ", start, start + 24)
        if space != -1:
            start = space + 1
    piece = " ".join(text[start:start + width].split())
    return ("…" if start else "") + piece + ("…" if start + width < len(text) else "")


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def clean_text(text: str) -> str:
    """Stored text uses `\n` only. A paste from a Windows terminal arrives with
    `\r\n`, and a stray `\r` shows up as a blank line in a textarea."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


class Database:
    def __init__(self, path: Path = DB_FILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        # What Claude did in each turn, beside the notebook (see _STEPS_SCHEMA).
        self.steps_path = path.with_name(f"{path.stem}-steps{path.suffix}")
        self._lock = threading.RLock()
        self.migrated: dict[str, Any] = {}
        # What the 2.5 upgrade moved from scratch into notes.
        self.merged: dict[str, Any] = {}
        # What v3 decided about the notes from before: how many stayed
        # Markdown and how many became text.
        self.formats: dict[str, int] = {}
        self._open()

    def forget_written(self) -> None:
        """Take nothing as written already: the next sync looks at the rows."""
        # By source key: a turn as it was last filed (`sessions._sync`).
        self.turns_filed: dict[str, int] = {}
        # By response: its model and counts, and a mark for each of its steps.
        self._steps_written: dict[int, tuple[tuple[Any, ...], list[int]]] = {}
        # By session: its messages it was counted for, and those another was.
        self._tokens_mine: dict[str, tuple[set[int], set[int]]] = {}

    def _open(self) -> None:
        self.forget_written()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.create_function("command_words", 1, lambda b: command_words(str(b or "")),
                                   deterministic=True)
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("ATTACH DATABASE ? AS steps", (str(self.steps_path),))
            self._conn.execute("PRAGMA steps.journal_mode=WAL")
            self._conn.executescript(_STEPS_SCHEMA)
            if "cmd" not in {r[1] for r in self._conn.execute("PRAGMA steps.table_info(response_steps)")}:
                self._conn.execute("ALTER TABLE steps.response_steps ADD COLUMN cmd TEXT")
            self._conn.executescript(_STEPS_INDEX)
            from . import legacy
            legacy_file = legacy.is_legacy(self._conn)
            if legacy_file:
                # Snapshot the v1 file before a single row of it changes.
                self._snapshot("pre-v2")
            self._conn.executescript(_SCHEMA)
            for fts, _ in _FTS.values():
                # Until 3.20.1 any change to a row put its whole text into the
                # search index again.
                was = self._conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                                         (f"{fts}_au",)).fetchone()
                if was and "UPDATE OF" not in was[0]:
                    self._conn.execute(f"DROP TRIGGER {fts}_au")
            self._conn.executescript(_fts_schema())
            # Columns added after a table first shipped. `CREATE TABLE IF NOT
            # EXISTS` never alters a table that is already there.
            for table, column, kind in (
                    ("notes", "plain", "INTEGER NOT NULL DEFAULT 0"),
                    ("notes", "file_path", "TEXT NOT NULL DEFAULT ''"),
                    ("responses", "model", "TEXT NOT NULL DEFAULT ''"),
                    ("responses", "commands", "INTEGER NOT NULL DEFAULT 0"),
                    ("responses", "agents", "INTEGER NOT NULL DEFAULT 0"),
                    ("responses", "messages", "INTEGER NOT NULL DEFAULT 0"),
                    ("commands", "group_id", "INTEGER REFERENCES command_groups(id) ON DELETE SET NULL"),
                    ("commands", "tab_id", "INTEGER REFERENCES command_tabs(id) ON DELETE SET NULL"),
                    ("command_groups", "tab_id", "INTEGER REFERENCES command_tabs(id) ON DELETE SET NULL"),
                    ("projects", "group_id", "INTEGER REFERENCES project_groups(id) ON DELETE SET NULL"),
                    # 'claude' for what a session wrote through MCP (3.11).
                    ("notes", "author", "TEXT NOT NULL DEFAULT ''"),
                    ("todos", "author", "TEXT NOT NULL DEFAULT ''"),
                    # A digest of the text as Claude left it (3.19): while the
                    # note still has it, nothing in it is the user's.
                    ("notes", "claude_text", "TEXT NOT NULL DEFAULT ''"),
                    # A reminder (3.18, todo 50): when, 0 for none; and when it
                    # was last told, so it is told once.
                    ("todos", "remind_at", "REAL NOT NULL DEFAULT 0"),
                    ("todos", "reminded_at", "REAL NOT NULL DEFAULT 0"),
                    ("scratch", "file_path", "TEXT NOT NULL DEFAULT ''")):
                have = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")}
                if have and column not in have:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            self._conn.execute(_NUMBERS_INDEX)
            # 2.5.0 marked a Scratch folder with `role` and kept scratchpad
            # files as notes; 2.5.1 has neither (see legacy.py).
            legacy.undo_250(self._conn)
            if legacy_file:
                self.migrated = legacy.convert(self._conn)
            self._conn.commit()
            # 2.0 filed the old notes folder as a project; 2.1 gave it back its
            # files (the Library, notes since 3.17). Snapshotted first.
            shelved = False
            if not legacy_file and legacy.has_old_notes_project(self._conn):
                self._snapshot("pre-library")
                legacy.old_notes_to_library(self._conn, self.path.parent)
                self._conn.commit()
                shelved = True
            # 2.5 folds scratch into notes: each place's scratch becomes plain
            # pages in its Scratch folder. Snapshotted first.
            merged = False
            if legacy.has_scratch_table(self._conn):
                if not legacy_file:
                    self._snapshot("pre-notes")
                self.merged = legacy.scratch_to_notes(self._conn)
                self._conn.commit()
                merged = True
            # 3.4 kept the steps in the notebook itself; 3.5 moves them out.
            moved = self._steps_out_of_main()
            if legacy_file or shelved or merged or moved:
                # Dropped tables and deleted rows leave their pages behind.
                self._conn.execute("VACUUM main")
            self._steps_follow_responses()
            # v3: every note is in a folder (a place's Scratch by default),
            # and a note is text unless it is Markdown - decided once for the
            # notes from before. Both idempotent.
            formats = legacy.note_formats_v3(self._conn)
            if formats:
                self.formats = formats
            legacy.file_unfiled(self._conn)
            legacy.drop_made_descriptions(self._conn)
            legacy.spread_colors(self._conn)
            legacy.more_hidden_commands(self._conn)
            legacy.marks_to_tags(self._conn)
            legacy.files_into_notes(self._conn)
            legacy.claude_mem_tab(self._conn)
            legacy.sessions_read_again(self._conn, _log_name)
            self._conn.commit()
            self._simpler_317(legacy)

    def _simpler_317(self, legacy: Any) -> None:
        """What 3.17 took away, and where the things kept in it went. A
        notebook with none of it is left alone; one with any is copied first."""
        todo = [step for needed, step in (
            (legacy.has_library, legacy.library_to_notes),
            (legacy.has_command_tabs, legacy.command_tabs_to_groups),
            (legacy.has_picture_extras, legacy.pictures_keep_a_caption),
        ) if needed(self._conn)]
        if todo:
            self._snapshot("pre-3.17")
            for step in todo:
                step(self._conn)
            self._conn.commit()
            self._conn.execute("VACUUM main")
        else:
            # An empty shelf still has its tables.
            legacy.library_to_notes(self._conn)
            self._conn.commit()

    def _steps_out_of_main(self) -> bool:
        """3.4's steps, out of the notebook and into the steps file. A
        response's steps already there are replaced, so a move cut short -
        or a 3.4 Sijil that wrote steps into the notebook again - only ever
        repeats itself."""
        have = self._conn.execute(
            "SELECT 1 FROM main.sqlite_master WHERE type = 'table' AND name = 'response_steps'").fetchone()
        if not have:
            return False
        self._conn.execute("DELETE FROM steps.response_steps WHERE response_id IN"
                           " (SELECT DISTINCT response_id FROM main.response_steps)")
        self._conn.execute(
            f"INSERT INTO steps.response_steps({_STEP_COLUMNS.replace('id, ', '', 1)})"
            f" SELECT {_STEP_COLUMNS.replace('id, ', '', 1)} FROM main.response_steps ORDER BY id")
        self._conn.commit()
        self._conn.execute("DROP TABLE main.response_steps")
        self._conn.commit()
        # 50 MB went through the steps file's write-ahead log: fold it in now
        # rather than leave a log the size of the file beside it.
        self._conn.execute("PRAGMA steps.wal_checkpoint(TRUNCATE)")
        return True

    def _steps_follow_responses(self) -> None:
        """What a foreign key would do across the two files. A temporary
        trigger is the one kind that may reach into an attached database;
        it lives as long as this connection, so every open makes it. Inside a
        trigger a table cannot be named with its database; the notebook has
        no `response_steps` of its own by now (`_steps_out_of_main`), so the
        bare name is the steps file's."""
        self._conn.execute(
            "CREATE TEMP TRIGGER IF NOT EXISTS steps_follow_responses AFTER DELETE ON main.responses"
            " BEGIN DELETE FROM response_steps WHERE response_id = old.id; END")
        # A restored notebook - or one an older Sijil deleted responses from -
        # leaves steps behind whose response is gone, and a new response could
        # take its id.
        self._conn.execute("DELETE FROM steps.response_steps WHERE response_id NOT IN"
                           " (SELECT id FROM main.responses)")
        # Steps written before 3.6 (moved out of a 3.4 notebook just now
        # too), or by an older Sijil since: their `cmd`, once each. 3.6.1 reads
        # every command of a line, so a file from before it is read again -
        # the steps file says which, since it is not restored with the notebook.
        old = int(self._conn.execute("PRAGMA steps.user_version").fetchone()[0]) < _CMD_FORM
        self._conn.execute("UPDATE steps.response_steps SET cmd = command_words(body)"
                           " WHERE kind = 'command'" + ("" if old else " AND cmd IS NULL"))
        if old:
            self._conn.execute(f"PRAGMA steps.user_version = {_CMD_FORM}")
        self._conn.commit()

    # ── plumbing ────────────────────────────────────────────────────────────
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _all(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args))]

    def _one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    def _run(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, tuple(args))
            self._conn.commit()
            return cur

    def _scalar(self, sql: str, args: Iterable[Any] = (), default: Any = 0) -> Any:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return row[0] if row and row[0] is not None else default

    # Public aliases for sessions.py, which drives the same connection - two
    # writers on one SQLite file is how you earn "database is locked" under WAL.
    query = _all
    query_one = _one
    execute = _run
    scalar = _scalar

    @contextlib.contextmanager
    def batch(self):
        """Hold the lock across many statements and commit once at the end."""
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                self.forget_written()
                raise

    @staticmethod
    def _owner(project_id: Optional[int], alias: str = "") -> tuple[str, list[Any]]:
        """`project_id = ?`, or `IS NULL` for General (0 or None)."""
        col = f"{alias}.project_id" if alias else "project_id"
        if project_id:
            return f"{col} = ?", [int(project_id)]
        return f"{col} IS NULL", []

    # ── settings ────────────────────────────────────────────────────────────
    def settings(self) -> dict[str, Any]:
        stored = {r["key"]: r["value"] for r in self._all("SELECT key, value FROM settings")}
        out = dict(DEFAULTS)
        for key, default in DEFAULTS.items():
            if key in stored:
                try:
                    out[key] = coerce(key, json.loads(stored[key]))
                except (ValueError, TypeError):
                    out[key] = default
        return out

    def set_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key, value in values.items():
                if key not in DEFAULTS:
                    continue
                self._conn.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, json.dumps(coerce(key, value))),
                )
            self._conn.commit()
        return self.settings()

    # ── projects ────────────────────────────────────────────────────────────
    def projects(self, include_archived: bool = False,
                 order: str = "activity") -> list[dict[str, Any]]:
        """Every project with its live counts, most recently worked on first.

        `occurred_at` is the message timestamp of a synced response, so the
        rail is in the order the work happened rather than the order it was
        filed. Counts are correlated subqueries: a LEFT JOIN across four tables
        multiplies the rows and needs a DISTINCT to undo.
        """
        where = "" if include_archived else "WHERE p.archived = 0"
        order_sql = {
            "manual": "p.sort_order, p.name COLLATE NOCASE",
            "name": "p.name COLLATE NOCASE",
            "size": "response_count DESC, p.name COLLATE NOCASE",
        }.get(order, "last_activity IS NULL, last_activity DESC, p.name COLLATE NOCASE")
        return self._all(f"""
            SELECT p.*,
                   (SELECT COUNT(*) FROM responses r WHERE r.project_id = p.id)           AS response_count,
                   (SELECT COUNT(*) FROM notes n WHERE n.project_id = p.id AND n.archived = 0) AS note_count,
                   (SELECT COUNT(*) FROM todos t WHERE t.project_id = p.id AND t.done = 0)  AS todo_count,
                   (SELECT MAX(r.occurred_at) FROM responses r WHERE r.project_id = p.id)  AS last_activity
            FROM projects p {where}
            ORDER BY {order_sql}
        """)

    def project(self, project_id: int) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM projects WHERE id = ?", (project_id,))

    def project_by_slug(self, slug: str) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM projects WHERE slug = ?", (slug,))

    def unique_slug(self, name: str) -> str:
        base = slugify(name, "project")
        slug, n = base, 2
        while self.project_by_slug(slug):
            slug = f"{base}-{n}"
            n += 1
        return slug

    def next_color(self, avoid: str = "") -> str:
        """The colour a new project gets: the least used, so projects stop
        all being tan (49 of 51 were, when 3.2 came)."""
        used = dict(self._conn.execute("SELECT color, COUNT(*) FROM projects GROUP BY color").fetchall())
        return pick_color(used, avoid)

    def create_project(self, name: str, color: str = "",
                       description: str = "") -> dict[str, Any]:
        now = time.time()
        color = color if color in COLORS else self.next_color()
        order = int(self._scalar("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM projects"))
        cur = self._run(
            "INSERT INTO projects(name, slug, color, description, sort_order,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (name.strip() or "Untitled", self.unique_slug(name), color, description,
             order, now, now),
        )
        return self.project(int(cur.lastrowid))  # type: ignore[return-value]

    def update_project(self, project_id: int, **fields: Any) -> Optional[dict[str, Any]]:
        allowed = {"name", "color", "description", "archived", "sort_order", "group_id"}
        sets, args = [], []
        for key, value in fields.items():
            if key not in allowed or (key == "color" and value not in COLORS):
                continue
            if key == "group_id":
                # 0 or None is out of every group; a group that is gone is too.
                value = int(value or 0) or None
                if value and not self._one("SELECT id FROM project_groups WHERE id = ?", (value,)):
                    value = None
                sets.append("group_id = ?")
                args.append(value)
                continue
            sets.append(f"{key} = ?")
            args.append(int(value) if key in ("archived", "sort_order") else value)
        if sets:
            sets.append("updated_at = ?")
            args.extend([time.time(), project_id])
            self._run(f"UPDATE projects SET {', '.join(sets)} WHERE id = ?", args)
        return self.project(project_id)

    def delete_project(self, project_id: int) -> None:
        """Delete a project and everything in it.

        The responses are tombstoned first: their transcripts are still on
        disk, and without the tombstones the next sync would recreate the
        project and refill it.
        """
        with self._lock:
            now = time.time()
            self._conn.execute(
                "INSERT OR REPLACE INTO source_tombstones(source_key, deleted_at)"
                " SELECT source_key, ? FROM responses WHERE project_id = ? AND source_key != ''",
                (now, project_id))
            self._conn.execute(
                "UPDATE session_links SET linked = 0 WHERE project_id = ?", (project_id,))
            self._conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            self._conn.commit()

    def join_projects(self, source: int, into: int) -> None:
        """Put everything of one project into another, and let the first go
        (3.19: a folder moved by hand had started a second project)."""
        with self.batch() as conn:
            # The same folder in both becomes one; the rest move as they are.
            here = {r["name"].lower(): r["id"] for r in
                    conn.execute("SELECT id, name FROM note_folders WHERE project_id = ?", (into,))}
            for row in conn.execute("SELECT id, name FROM note_folders WHERE project_id = ?", (source,)).fetchall():
                same = here.get(row["name"].lower())
                if same:
                    conn.execute("UPDATE notes SET folder_id = ? WHERE folder_id = ?", (same, row["id"]))
                    conn.execute("DELETE FROM note_folders WHERE id = ?", (row["id"],))
            # A picture is once in a place: what named the second names the first.
            for row in conn.execute("SELECT a.id AS old, b.id AS new FROM media a JOIN media b ON b.sha = a.sha"
                                    " WHERE a.project_id = ? AND b.project_id = ?", (source, into)).fetchall():
                conn.execute("UPDATE notes SET body = replace(body, ?, ?) WHERE instr(body, ?)",
                             (f"(media:{row['old']})", f"(media:{row['new']})", f"(media:{row['old']})"))
                conn.execute("UPDATE OR IGNORE todo_links SET target_id = ? WHERE kind = 'media' AND target_id = ?",
                             (row["new"], row["old"]))
                conn.execute("DELETE FROM todo_links WHERE kind = 'media' AND target_id = ?", (row["old"],))
                conn.execute("DELETE FROM media WHERE id = ?", (row["old"],))
            conn.execute("UPDATE OR IGNORE command_ignores SET project_id = ? WHERE project_id = ?", (into, source))
            for table in ("responses", "notes", "note_folders", "todos", "media", "commands", "command_groups",
                          "command_tabs", "pad_files", "session_links"):
                conn.execute(f"UPDATE {table} SET project_id = ? WHERE project_id = ?", (into, source))
            conn.execute("DELETE FROM projects WHERE id = ?", (source,))

    def move_folder(self, pairs: list[tuple[str, str, str, str, str]], moved: Callable[[str], Optional[str]]) -> None:
        """A project's folder moved (3.19): everything here that says where it
        was. `pairs`: (old, new, Claude's name for new, old logs, new logs) for
        it and each folder inside it Claude was opened in; `moved` takes a path."""
        with self.batch() as conn:
            links = {os.path.normcase(r["cwd"]): dict(r) for r in conn.execute("SELECT * FROM session_links")}
            for old, new, name, _, _ in pairs:
                row, there = links.get(os.path.normcase(old)), links.get(os.path.normcase(new))
                if row and there:
                    # Its label stays the old folder's name: `follow_moves` reads
                    # from that that the project may take the new one.
                    conn.execute("DELETE FROM session_links WHERE cwd = ?", (row["cwd"],))
                    conn.execute("UPDATE session_links SET label = ? WHERE cwd = ?", (row["label"], there["cwd"]))
                elif row:
                    conn.execute("UPDATE session_links SET cwd = ?, folder = ? WHERE cwd = ?", (new, name, row["cwd"]))
            for row in conn.execute("SELECT session_id, cwd, path FROM claude_sessions").fetchall():
                cwd, path = moved(row["cwd"]), row["path"]
                for _, _, _, before, after in pairs:
                    if os.path.normcase(os.path.dirname(path)) == os.path.normcase(before):
                        path = os.path.join(after, os.path.basename(path))
                        break
                if cwd or path != row["path"]:
                    conn.execute("UPDATE claude_sessions SET cwd = ?, path = ? WHERE session_id = ?",
                                 (cwd or row["cwd"], path, row["session_id"]))
            for table, column in (("commands", "cwd"), ("commands", "body"), ("media", "source_path"), ("claude_files", "path"),
                                  ("claude_changes", "path"), ("claude_changes", "folder"),
                                  ("todo_runs", "folder"), ("todo_runs", "worktree")):
                only = " AND kind = 'file'" if column == "body" else ""       # a command line is the user's text
                for row in conn.execute(f"SELECT DISTINCT {column} AS at FROM {table} WHERE {column} != ''{only}").fetchall():
                    to = moved(row["at"])
                    if to:
                        conn.execute(f"UPDATE OR IGNORE {table} SET {column} = ? WHERE {column} = ?{only}", (to, row["at"]))
        gone = self.settings().get("gone_folders") or []
        if any(moved(p) for p in gone):
            self.set_settings({"gone_folders": [p for p in gone if not moved(p)]})

    def reorder_projects(self, ids: list[int]) -> None:
        with self._lock:
            for order, item_id in enumerate(ids):
                self._conn.execute("UPDATE projects SET sort_order = ? WHERE id = ?",
                                   (order, int(item_id)))
            self._conn.commit()

    # ── project groups (3.8) ────────────────────────────────────────────────
    def project_groups(self) -> list[dict[str, Any]]:
        return self._all("SELECT g.*, (SELECT COUNT(*) FROM projects p WHERE p.group_id = g.id"
                         " AND p.archived = 0) AS project_count FROM project_groups g"
                         " ORDER BY g.sort_order, g.id")

    def create_project_group(self, name: str, project_ids: Optional[list[int]] = None) -> dict[str, Any]:
        name = " ".join(str(name or "").split())
        if not name:
            raise ValueError("A group needs a name.")
        with self._lock:
            order = int(self._conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM project_groups").fetchone()[0])
            cur = self._conn.execute("INSERT INTO project_groups(name, sort_order, created_at)"
                                     " VALUES (?, ?, ?)", (name, order, time.time()))
            gid = int(cur.lastrowid)
            for pid in project_ids or []:
                self._conn.execute("UPDATE projects SET group_id = ? WHERE id = ?", (gid, int(pid)))
            self._conn.commit()
        return self._one("SELECT * FROM project_groups WHERE id = ?", (gid,))  # type: ignore[return-value]

    def rename_project_group(self, group_id: int, name: str) -> Optional[dict[str, Any]]:
        name = " ".join(str(name or "").split())
        if not name:
            raise ValueError("A group needs a name.")
        self._run("UPDATE project_groups SET name = ? WHERE id = ?", (name, group_id))
        return self._one("SELECT * FROM project_groups WHERE id = ?", (group_id,))

    def delete_project_group(self, group_id: int) -> int:
        """The group goes; its projects stay, in no group. Says how many."""
        with self._lock:
            moved = self._conn.execute("UPDATE projects SET group_id = NULL WHERE group_id = ?",
                                       (group_id,)).rowcount
            self._conn.execute("DELETE FROM project_groups WHERE id = ?", (group_id,))
            self._conn.commit()
        return moved

    def reorder_project_groups(self, ids: list[int]) -> None:
        with self._lock:
            for order, item_id in enumerate(ids):
                self._conn.execute("UPDATE project_groups SET sort_order = ? WHERE id = ?",
                                   (order, int(item_id)))
            self._conn.commit()

    def summary(self, project_id: Optional[int]) -> dict[str, Any]:
        """The counts a project header and its tabs draw, in one call."""
        owner, args = self._owner(project_id)
        out: dict[str, Any] = {
            "notes": int(self._scalar(
                f"SELECT COUNT(*) FROM notes WHERE {owner} AND archived = 0", args)),
            "todos": int(self._scalar(
                f"SELECT COUNT(*) FROM todos WHERE {owner} AND done = 0", args)),
            "media": int(self._scalar(f"SELECT COUNT(*) FROM media WHERE {owner}", args)),
            "commands": int(self._scalar(f"SELECT COUNT(*) FROM commands WHERE {owner}", args)),
        }
        if project_id:
            row = self._one("""
                SELECT COUNT(*) AS responses, MAX(occurred_at) AS last_activity
                FROM responses WHERE project_id = ?""", (project_id,)) or {}
            out.update({k: int(v or 0) for k, v in row.items() if k != "last_activity"})
            out["last_activity"] = row.get("last_activity") or 0
        return out

    def export_counts(self, project_id: Optional[int]) -> dict[str, int]:
        """What an export of a place would hold (3.9): counted, not read -
        a project's History can be tens of megabytes."""
        owner, args = self._owner(project_id)
        one = lambda sql: int(self._scalar(sql, args) or 0)  # noqa: E731
        out = {
            "notes": one(f"SELECT COUNT(*) FROM notes WHERE {owner}"),
            "archived": one(f"SELECT COUNT(*) FROM notes WHERE {owner} AND archived = 1"),
            "todos": one(f"SELECT COUNT(*) FROM todos WHERE {owner}"),
            "todos_done": one(f"SELECT COUNT(*) FROM todos WHERE {owner} AND done = 1"),
            "commands": one(f"SELECT COUNT(*) FROM commands WHERE {owner}"),
            "media": one(f"SELECT COUNT(*) FROM media WHERE {owner}"),
            "history": 0, "sessions": 0,
        }
        if project_id:
            out["history"] = int(self._scalar("SELECT COUNT(*) FROM responses WHERE project_id = ?", (project_id,)) or 0)
            keys = self._all("SELECT source_key FROM responses WHERE project_id = ?", (project_id,))
            out["sessions"] = len({session_of(r["source_key"] or "") for r in keys})
        return out

    # ── tags ────────────────────────────────────────────────────────────────
    def tags(self) -> list[dict[str, Any]]:
        return self._all("""
            SELECT t.*, (SELECT COUNT(*) FROM item_tags it WHERE it.tag_id = t.id) AS use_count
            FROM tags t ORDER BY use_count DESC, t.name COLLATE NOCASE
        """)

    def response_tags(self, project_id: int) -> list[dict[str, Any]]:
        """The tags on a project's responses, most used first - to filter by."""
        return self._all(
            "SELECT t.name, COUNT(*) AS n FROM item_tags it JOIN tags t ON t.id = it.tag_id"
            " JOIN responses r ON r.id = it.item_id WHERE it.kind = 'response' AND r.project_id = ?"
            " GROUP BY t.id ORDER BY n DESC, t.name COLLATE NOCASE", (project_id,))

    def item_tags(self, kind: str, item_id: int) -> list[str]:
        return [r["name"] for r in self._all(
            "SELECT t.name FROM tags t JOIN item_tags it ON it.tag_id = t.id"
            " WHERE it.kind = ? AND it.item_id = ? ORDER BY t.name", (kind, item_id))]

    def _tags_for(self, kind: str, ids: list[int]) -> dict[int, list[str]]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        out: dict[int, list[str]] = {}
        for r in self._all(
                f"SELECT it.item_id, t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id"
                f" WHERE it.kind = ? AND it.item_id IN ({marks}) ORDER BY t.name",
                [kind, *ids]):
            out.setdefault(int(r["item_id"]), []).append(r["name"])
        return out

    def set_item_tags(self, kind: str, item_id: int, names: list[str],
                      conn: Optional[sqlite3.Connection] = None) -> None:
        clean = [n.strip().lstrip("#") for n in names if n and n.strip()]
        with self._lock:
            c = conn or self._conn
            c.execute("DELETE FROM item_tags WHERE kind = ? AND item_id = ?", (kind, item_id))
            for name in dict.fromkeys(clean):
                c.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
                row = c.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
                if row:
                    c.execute("INSERT OR IGNORE INTO item_tags(kind, item_id, tag_id)"
                              " VALUES (?,?,?)", (kind, item_id, row[0]))
            # Tags nobody uses any more would otherwise pile up in the filter
            # for the rest of the database's life.
            c.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)")
            if conn is None:
                self._conn.commit()

    # ── responses ───────────────────────────────────────────────────────────
    def _response_filters(
        self, *, mode: str = "fts", query: str = "", project_id: Optional[int] = None,
        tag: str = "", since: float = 0.0, origin: str = "",
        session: str = "", has: str = "",
    ) -> tuple[list[str], list[str], list[Any]]:
        """The one WHERE clause the feed and the search counts share.

        Built once and reused so a count can never disagree with the rows it is
        counting - "8 more this month" is the same predicate with one filter
        dropped, and nothing else.
        """
        joins, where, args = _text_filter("responses", "r", query, mode)
        where = ["1=1", *where]
        if tag:
            joins.append("JOIN item_tags it ON it.kind = 'response' AND it.item_id = r.id"
                         " JOIN tags t ON t.id = it.tag_id")
            where.append("t.name = ?")
            args.append(tag)
        if project_id:
            where.append("r.project_id = ?")
            args.append(int(project_id))
        if origin:
            where.append("r.origin = ?")
            args.append(origin)
        if since:
            where.append("r.occurred_at >= ?")
            args.append(float(since))
        if session:
            # One Claude session's turns: their keys share its prefix, and a
            # range on the key uses its index.
            prefix = f"claude:{session}:"
            where.append("r.source_key >= ? AND r.source_key < ? AND r.source_key != ''")
            args.extend([prefix, prefix + "\uffff"])
        if has in ("commands", "agents", "messages"):
            where.append(f"r.{has} > 0")
        return joins, where, args

    def responses(self, *, project_id: Optional[int] = None,
                  query: str = "", tag: str = "", since: float = 0.0,
                  sort: str = "newest", limit: int = 40, offset: int = 0,
                  heads: bool = False,
                  session: str = "", has: str = "") -> dict[str, Any]:
        """The feed. When the index finds nothing, the same query runs again as
        a substring scan, and `matched` says which of the two the rows came from
        - a box that finds nothing for `ions` while `sessions` is on screen is
        what makes a search feel broken."""
        common = dict(query=query, project_id=project_id, tag=tag, since=since,
                      session=session, has=has)
        page = self._responses_page("fts", sort, limit, offset, common)
        if page["matched"] == "words" and not page["total"]:
            loose = self._responses_page("like", sort, limit, offset, common)
            if loose["total"]:
                page = loose
        if heads:
            mode = "like" if page["matched"] == "substring" else "fts"
            # The feed's session headings (3.5; its only grouping since 3.11,
            # when the day counts went): turns per session in the window, its
            # title and its first and last turn.
            joins, where, args = self._response_filters(mode=mode, **common)
            page["sessions"] = self._session_counts(
                f"SELECT r.source_key AS key, 1 AS n, r.occurred_at AS first_at,"
                f" r.occurred_at AS last_at FROM responses r {' '.join(joins)}"
                f" WHERE {' AND '.join(where)} AND r.source_key LIKE 'claude:%'", args)
        return page

    def _responses_page(self, mode: str, sort: str, limit: int, offset: int,
                        filters: dict[str, Any]) -> dict[str, Any]:
        joins, where, args = self._response_filters(mode=mode, **filters)
        join_sql, where_sql = " ".join(joins), " AND ".join(where)
        order = {
            "oldest": "r.occurred_at ASC, r.id ASC",
            "longest": "r.char_count DESC",
        }.get(sort, "r.occurred_at DESC, r.id DESC")
        matched = _matched_how(mode, str(filters.get("query") or ""))
        # A relevance sort only means anything when FTS actually ran: the
        # substring scan has no `x` to take a rank from.
        if sort == "relevance" and matched == "words":
            order = "x.rank"
        total = int(self._scalar(
            f"SELECT COUNT(*) FROM responses r {join_sql} WHERE {where_sql}", args))
        rows = self._all(f"""
            SELECT r.*, p.name AS project_name, p.color AS project_color,
                   (SELECT COUNT(*) FROM notes n WHERE n.source_response_id = r.id)
                 + (SELECT COUNT(*) FROM todo_links l WHERE l.kind = 'response' AND l.target_id = r.id)
                     AS copies
            FROM responses r {join_sql}
            JOIN projects p ON p.id = r.project_id
            WHERE {where_sql}
            ORDER BY {order}
            LIMIT ? OFFSET ?
        """, [*args, int(limit), int(offset)])
        tags = self._tags_for("response", [int(r["id"]) for r in rows])
        pictures = self.media_for_responses([int(r["id"]) for r in rows])
        for row in rows:
            row["tags"] = tags.get(int(row["id"]), [])
            row["media"] = pictures.get(int(row["id"]), [])
            row["session_id"] = session_of(row["source_key"])
        return {"items": rows, "total": total, "offset": offset, "limit": limit,
                "matched": matched}

    def response_search_counts(self, query: str, project_id: Optional[int] = None,
                               tag: str = "",
                               since: float = 0.0, session: str = "",
                               has: str = "") -> dict[str, Any]:
        """What the query finds here, and what it would find with each filter off.

        A search that lands on nothing because the window is still on "this
        week" looks exactly like one that found nothing anywhere. These are the
        numbers behind "8 more this month · 30 in other projects"; each is the
        same predicate with one filter dropped, so an offer can never promise
        rows that are not there.
        """
        mode = "fts"

        def count(**over: Any) -> int:
            base: dict[str, Any] = dict(mode=mode, query=query, project_id=project_id,
                                        tag=tag, since=since,
                                        session=session, has=has)
            base.update(over)
            joins, where, args = self._response_filters(**base)
            return int(self._scalar(
                f"SELECT COUNT(*) FROM responses r {' '.join(joins)}"
                f" WHERE {' AND '.join(where)}", args))

        here = count()
        if _matched_how(mode, query) == "words" and not here:
            mode = "like"
            here = count()
        return {
            "mode": _matched_how(mode, query),
            "here": here,
            "all_time": count(since=0.0),
            "untagged": count(since=0.0, tag=""),
            "everywhere": count(since=0.0, tag="", project_id=None),
        }

    def media_for_responses(self, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
        """The pictures each response was shown, for the thumbnails on its card."""
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        out: dict[int, list[dict[str, Any]]] = {}
        for row in self._all(f"""
                SELECT l.target_id, m.id, m.width, m.height, m.caption
                FROM media_links l JOIN media m ON m.id = l.media_id
                WHERE l.kind = 'response' AND l.target_id IN ({marks})
                ORDER BY m.occurred_at, m.id""", [int(i) for i in ids]):
            rid = int(row.pop("target_id"))
            out.setdefault(rid, []).append(row)
        return out

    def response(self, response_id: int) -> Optional[dict[str, Any]]:
        row = self._one("""
            SELECT r.*, p.name AS project_name, p.color AS project_color
            FROM responses r JOIN projects p ON p.id = r.project_id WHERE r.id = ?
        """, (response_id,))
        if row:
            row["tags"] = self.item_tags("response", response_id)
            row["copied_to"] = self.copies_of(response_id)
            row["media"] = self.media_for_responses([response_id]).get(response_id, [])
            row["session_id"] = session_of(row["source_key"])
        return row

    # ── what Claude did in a turn, and its session (3.4) ────────────────────
    def response_steps(self, response_id: int) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM steps.response_steps WHERE response_id = ? ORDER BY ord",
                         (response_id,))

    def set_response_steps(self, conn: sqlite3.Connection, response_id: int,
                           model: str, steps: list[dict[str, Any]]) -> None:
        """A turn's steps, as the log reads now. An agent's report arrives in
        a later record than the turn that launched it, so every step is looked
        at - and only one that says something else is written (3.20.1): a turn
        of 300 steps that got one more was written again whole, twice a minute."""
        rows = [_step_row(s) for s in steps]
        marks = [hash(r) for r in rows]
        head = (model, *(sum(1 for s in steps if s["kind"] == k) for k in ("command", "agent", "message")))
        had_head, had = self._steps_written.get(response_id) or self._steps_there(conn, response_id)
        for n, row in enumerate(rows):
            if n < len(had) and had[n] == marks[n]:
                continue
            if n < len(had):
                conn.execute("DELETE FROM steps.response_steps WHERE response_id = ? AND ord = ?", (response_id, n))
            conn.execute(
                f"INSERT INTO steps.response_steps(response_id, ord, {_STEP_SAYS}, cmd)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (response_id, n, *row, command_words(row[3]) if row[0] == "command" else None))
        if len(had) > len(rows):
            conn.execute("DELETE FROM steps.response_steps WHERE response_id = ? AND ord >= ?",
                         (response_id, len(rows)))
        if had_head != head:
            conn.execute("UPDATE responses SET model = ?, commands = ?, agents = ?, messages = ? WHERE id = ?",
                         (*head, response_id))
        if len(self._steps_written) > 5000:
            self._steps_written.clear()
        self._steps_written[response_id] = (head, marks)

    def _steps_there(self, conn: sqlite3.Connection, response_id: int) -> tuple[tuple[Any, ...], list[int]]:
        """What the notebook holds of a turn's steps, as `set_response_steps`
        compares it. Steps numbered with a gap count as none."""
        head = conn.execute("SELECT model, commands, agents, messages FROM responses WHERE id = ?",
                            (response_id,)).fetchone()
        rows = conn.execute(f"SELECT ord, {_STEP_SAYS} FROM steps.response_steps WHERE response_id = ? ORDER BY ord",
                            (response_id,)).fetchall()
        if [r[0] for r in rows] != list(range(len(rows))):
            conn.execute("DELETE FROM steps.response_steps WHERE response_id = ?", (response_id,))
            rows = []
        return tuple(head or ()), [hash(tuple(r)[1:]) for r in rows]

    def _command_where(self, project_id: Optional[int], since: float, query: str,
                       session: str) -> tuple[str, list[Any]]:
        """A place's commands, as `WHERE`: the window, one session, words in
        the line or its description."""
        where, args = ["s.kind = 'command'"], []
        if project_id:
            where.append("r.project_id = ?")
            args.append(int(project_id))
        if since:
            where.append("r.occurred_at >= ?")
            args.append(float(since))
        if session:
            prefix = f"claude:{session}:"
            where.append("r.source_key >= ? AND r.source_key < ? AND r.source_key != ''")
            args.extend([prefix, prefix + "\uffff"])
        for word in (query or "").split()[:8]:
            where.append("(s.body LIKE ? OR s.title LIKE ?)")
            args.extend([f"%{word}%"] * 2)
        return " AND ".join(where), args

    def command_steps(self, project_id: Optional[int], *, since: float = 0.0, query: str = "",
                      session: str = "", limit: int = 60, offset: int = 0,
                      heads: bool = False) -> dict[str, Any]:
        """Every command Claude ran in a place, newest first (a session's in
        order): History's *Every command*. Each comes with the turn it was
        part of - its prompt's first line and its session - so a row can lead
        back there."""
        condition, args = self._command_where(project_id, since, query, session)
        when = _STEP_WHEN
        base = f"{_STEPS_JOINED} WHERE {condition}"
        way = "ASC" if session else "DESC"
        rows = self._all(
            f"SELECT s.*, {when} AS at, r.project_id, r.source_key, r.occurred_at,"
            f" substr(r.prompt, 1, 200) AS prompt {base}"
            f" ORDER BY {when} {way}, s.ord {way} LIMIT ? OFFSET ?", [*args, int(limit), int(offset)])
        for row in rows:
            row["session_id"] = session_of(row.pop("source_key"))
        out: dict[str, Any] = {"items": rows, "offset": offset, "limit": limit,
                               "total": int(self._scalar(f"SELECT COUNT(*) {base}", args))}
        if heads and not offset:
            out["sessions"] = self._session_counts(
                f"SELECT r.source_key AS key, COUNT(*) AS n, MIN({when}) AS first_at,"
                f" MAX({when}) AS last_at {base} GROUP BY r.source_key", args)
        return out

    def reusable_commands(self, project_id: Optional[int], *, since: float = 0.0, query: str = "",
                          session: str = "", limit: int = 60, offset: int = 0, sort: str = "runs",
                          once: bool = False, hide: Iterable[str] = ()) -> dict[str, Any]:
        """History's *Commands*: what could be run again, each command once
        however often it ran, without the `cd`, the `| tail` and the commits
        around it. `hide` is the hidden_commands setting; `~once` always goes.

        Read from `cmd` in Python, a command at a time, because a line can be
        half hidden (`npm run build && git add .` is `npm run build`). Only the
        page's rows have their lines parsed again, for how they were written.

        A long list leaves out what ran only once (`once` shows them): a
        project's test of one file, tried and done. A search never does."""
        entries = [*hide_entries(hide), cmdline.ONCE]
        ones, many = _entry_kinds(tuple(entries))
        condition, args = self._command_where(project_id, since, query, session)
        words = [w.lower() for w in (query or "").split()[:8]]
        seen: dict[str, dict[str, Any]] = {}
        lines = hidden = 0
        # Every project's: the steps' index alone. A place's: its responses
        # first, or SQLite looks up the response of every step there is.
        joined = ("FROM responses r CROSS JOIN steps.response_steps s ON s.response_id = r.id" if args
                  else "FROM steps.response_steps s")
        for row in self._all(
                # In no order: sorting them all took a temporary file of 14 MB.
                f"SELECT s.id, s.cmd, s.title, s.failed, {_STEP_WHEN if args else 's.at'} AS at {joined}"
                f" WHERE {condition}", args):
            lines += 1
            kept = False
            for nth, part in enumerate((row["cmd"] or "").split("\n")):
                if not part or part.split(" ", 1)[0] in ones or any(part == e or part.startswith(e + " ") for e in many):
                    continue
                kept = True
                if words and not all(w in part or w in (row["title"] or "").lower() for w in words):
                    continue
                key = cmdline.reuse_key(part)
                got = seen.get(key)
                if got is None:
                    got = seen[key] = {"key": key, "step": 0, "n": 0, "failed": 0, "at": -1.0}
                if (row["at"], row["id"]) > (got["at"], got["step"]):
                    # The last time it ran speaks for it.
                    got.update(step=row["id"], at=row["at"], nth=nth, last_failed=row["failed"],
                               # Claude describes a line, not each command in it.
                               alone="\n" not in (row["cmd"] or ""))
                got["n"] += 1
                got["failed"] += int(row["failed"])
            hidden += 0 if kept else 1
        found = list(seen.values())
        repeated = [c for c in found if c["n"] > 1]
        apart = 0
        if not once and not query and not session and len(found) > _ONCE_FOLD_OVER and repeated:
            apart = len(found) - len(repeated)
            found = repeated
        if sort == "recent":
            found.sort(key=lambda c: (-float(c["at"] or 0), -c["step"], c["nth"]))
        else:
            found.sort(key=lambda c: (-c["n"], -float(c["at"] or 0), -c["step"], c["nth"]))
        page = found[int(offset):int(offset) + int(limit)]
        details = {r["id"]: r for r in self._all(
            f"SELECT s.id, s.body, s.title, s.tool, s.output, s.status, s.background, s.response_id,"
            f" r.project_id, r.source_key, substr(r.prompt, 1, 200) AS prompt {_STEPS_JOINED}"
            f" WHERE s.id IN ({', '.join('?' * len(page)) or 'NULL'})", [c["step"] for c in page])}
        folders: dict[int, list[str]] = {}
        for link in self.session_links().values():
            if link["linked"] and link["project_id"]:
                folders.setdefault(int(link["project_id"]), []).append(link["cwd"])
        for c in page:
            d = details.get(c["step"]) or {}
            c.update(d, session_id=session_of(d.get("source_key") or ""))
            c.pop("source_key", None)
            c.pop("nth")
            written = next((x for x in cmdline.commands(d.get("body") or "")
                            if cmdline.reuse_key(x.words) == c["key"]), None)
            c.update(body=written.text if written else d.get("body") or "",
                     cwd=_inside(written.cwd, folders.get(int(d.get("project_id") or 0), [])) if written else "",
                     title=d.get("title", "") if c.pop("alone") else "")
        return {"items": page, "offset": offset, "limit": limit, "total": len(found), "once": apart,
                "hidden": hidden, "lines": lines}

    def _session_counts(self, select: str, args: list[Any]) -> dict[str, dict[str, Any]]:
        """Per-session counts for the headings of a feed grouped by session.
        `select` yields `key, n, first_at, last_at` per turn; the session is
        read out of the key in Python, and its title from `claude_sessions`
        (or the responses' own, for a session filed before 3.4)."""
        out: dict[str, dict[str, Any]] = {}
        for r in self._all(select, args):
            sid = session_of(r["key"])
            if not sid:
                continue
            got = out.setdefault(sid, {"n": 0, "first_at": 0.0, "last_at": 0.0, "title": "", "model": ""})
            got["n"] += int(r["n"])
            first, last = float(r["first_at"] or 0), float(r["last_at"] or 0)
            got["first_at"] = min(got["first_at"], first) if got["first_at"] else first
            got["last_at"] = max(got["last_at"], last)
        ids = list(out)
        for at in range(0, len(ids), 500):
            chunk = ids[at:at + 500]
            for t in self._all(f"SELECT session_id, title, model FROM claude_sessions"
                               f" WHERE session_id IN ({', '.join('?' * len(chunk))})", chunk):
                out[t["session_id"]].update(title=t["title"] or "", model=t["model"] or "")
        for sid in [s for s, v in out.items() if not v["title"]]:
            prefix = f"claude:{sid}:"
            out[sid]["title"] = str(self._scalar(
                "SELECT session FROM responses WHERE source_key >= ? AND source_key < ?"
                " AND source_key != '' AND session != '' LIMIT 1", (prefix, prefix + "￿"), ""))
        return out

    def top_commands(self, project_id: Optional[int], everywhere: bool = False,
                     limit: int = 10, hide: Iterable[str] = ()) -> list[dict[str, Any]]:
        """The commands Claude ran most often in a place, for the Dashboard:
        History's *Commands* (`reusable_commands`), the ones that ran twice or
        more. General has none - no session runs there."""
        if not everywhere and not project_id:
            return []
        found = self.reusable_commands(None if everywhere else project_id, limit=limit, once=True, hide=hide)
        return [{"body": c["body"], "tool": c.get("tool", ""), "n": c["n"], "failed": c["failed"],
                 "last_at": c["at"], "cwd": c["cwd"], "title": c.get("title", "")}
                for c in found["items"] if c["n"] > 1]

    def steps_stats(self) -> dict[str, Any]:
        """What the steps file holds, for Settings."""
        row = self._one(
            "SELECT COUNT(*) AS steps, COALESCE(SUM(kind = 'command'), 0) AS commands,"
            " COALESCE(SUM(kind = 'agent'), 0) AS agents, COALESCE(SUM(kind = 'message'), 0) AS messages,"
            " (SELECT COUNT(*) FROM steps.response_steps WHERE output != '') AS with_output"
            " FROM steps.response_steps") or {}
        files = [Path(f"{self.steps_path}{x}") for x in ("", "-wal")]
        return {**row, "bytes": sum(f.stat().st_size for f in files if f.exists()),
                "path": str(self.steps_path)}

    def clear_steps(self, output_only: bool) -> dict[str, Any]:
        """Empty the steps file - only the commands' output, or everything.
        A log read again (a rescan, a session that grows) brings back what
        it still holds; Claude Code deletes its logs after 30 days."""
        with self._lock:
            if output_only:
                self._conn.execute("UPDATE steps.response_steps SET output = '' WHERE output != ''")
            else:
                self._conn.execute("DELETE FROM steps.response_steps")
                self._conn.execute("UPDATE responses SET commands = 0, agents = 0, messages = 0"
                                   " WHERE commands > 0 OR agents > 0 OR messages > 0")
            self._conn.commit()
            self.forget_written()
            self._conn.execute("VACUUM steps")
            self._conn.execute("PRAGMA steps.wal_checkpoint(TRUNCATE)")
        return self.steps_stats()

    def claude_session_files(self) -> dict[str, tuple[int, float]]:
        """Session id -> (size, mtime) of its log when it was last filed."""
        return {r["session_id"]: (int(r["size"]), float(r["mtime"]))
                for r in self._all("SELECT session_id, size, mtime FROM claude_sessions")}

    def claude_session_logs(self) -> dict[str, dict[str, Any]]:
        """Session id -> its folder and its log, as last filed."""
        return {r["session_id"]: r for r in self._all("SELECT session_id, cwd, path, size, mtime FROM claude_sessions")}

    def follow_session(self, session_id: str, old: str, new: str, project_id: int, pictures: set[str]) -> None:
        """A session went on in another folder (3.20.1): what was filed of it
        under the old one's project goes along to `project_id` - not what the
        user has moved to a project of their own choosing."""
        link = self._one("SELECT project_id FROM session_links WHERE cwd = ?", (old,)) or {}
        source = link.get("project_id")
        if not source or source == project_id:
            return
        prefix = f"claude:{session_id}:"
        with self.batch() as conn:
            conn.execute("UPDATE responses SET project_id = ? WHERE project_id = ?"
                         " AND source_key >= ? AND source_key < ? AND source_key != ''",
                         (project_id, source, prefix, prefix + "\uffff"))
        for row in self._all("SELECT id, sha FROM media WHERE project_id = ? AND origin = 'claude'", (source,)):
            if row["sha"] in pictures:
                self.update_media(row["id"], project_id=project_id)

    def leave_folder(self, cwd: str, forget: bool) -> None:
        """No session is filed under this folder any more. `forget`: nor will
        one be again, so its link goes - and the project the sync had made for
        it, when nothing at all is in it and it still has the name it got."""
        if self._one("SELECT 1 FROM claude_sessions WHERE cwd = ? LIMIT 1", (cwd,)):
            return
        link = self._one("SELECT * FROM session_links WHERE cwd = ?", (cwd,))
        if not link:
            return
        if not forget:
            # Filed while the log lay with another folder's, it took that name.
            self._run("UPDATE session_links SET folder = ? WHERE cwd = ?", (re.sub(r"[^A-Za-z0-9]", "-", cwd), cwd))
            return
        self._run("DELETE FROM session_links WHERE cwd = ?", (cwd,))
        project = self.project(int(link["project_id"])) if link["project_id"] else None
        if not project or project["name"] != link["label"]:
            return
        for table in ("session_links", "responses", "notes", "note_folders", "todos", "media", "commands",
                      "command_groups", "pad_files"):
            if self._one(f"SELECT 1 FROM {table} WHERE project_id = ? LIMIT 1", (project["id"],)):
                return
        self._run("DELETE FROM projects WHERE id = ?", (project["id"],))

    def claude_session_paths(self) -> dict[str, str]:
        """Session id -> where its log was when it was last filed."""
        return {r["session_id"]: r["path"] for r in self._all("SELECT session_id, path FROM claude_sessions")}

    def claude_session_folders(self) -> dict[str, str]:
        """Session id -> the folder it ran in. A session whose log sits with
        another folder's was carried along when its folder moved: it goes by
        where the log is, so it is never taken for the old folder's."""
        return {r["session_id"]: r["cwd"] for r in self._all("SELECT session_id, cwd, path FROM claude_sessions")
                if r["cwd"] and _log_name(r["cwd"]) == os.path.basename(os.path.dirname(r["path"])).lower()}

    def claude_session_titles(self, ids: Iterable[str]) -> dict[str, str]:
        """The titles of the sessions that were filed, by id."""
        wanted = set(ids)
        return {r["session_id"]: r["title"] for r in self._all("SELECT session_id, title FROM claude_sessions")
                if r["session_id"] in wanted}

    def turns_of_sessions(self, ids: Iterable[str]) -> list[dict[str, Any]]:
        """The responses of these sessions, newest first, only their heads."""
        out: list[dict[str, Any]] = []
        for sid in ids:
            prefix = f"claude:{sid}:"
            out += self._all(
                "SELECT r.id, r.occurred_at, substr(r.prompt, 1, 300) AS prompt, substr(r.body, 1, 300) AS head,"
                " p.name AS project_name FROM responses r LEFT JOIN projects p ON p.id = r.project_id"
                " WHERE r.source_key >= ? AND r.source_key < ? AND r.source_key != ''", (prefix, prefix + "\uffff"))
        return sorted(out, key=lambda r: -r["occurred_at"])

    def upsert_claude_session(self, conn: sqlite3.Connection, **row: Any) -> None:
        cols = ("session_id", "cwd", "title", "branch", "model", "models", "started_at",
                "ended_at", "path", "size", "mtime")
        conn.execute(
            f"INSERT OR REPLACE INTO claude_sessions({', '.join(cols)})"
            f" VALUES ({', '.join('?' * len(cols))})", [row.get(c, "") for c in cols])

    # ── tokens (3.20) ───────────────────────────────────────────────────────
    def set_token_use(self, conn: sqlite3.Connection, session_id: str, messages: dict[str, dict[str, Any]],
                      start: Optional[dict[str, Any]]) -> None:
        """What a session used, as its log reads now: replaced whole. A
        message another session was counted for already is left out."""
        me = _short(session_id)
        ids = {_short(mid): mid for mid in messages}
        if len(self._tokens_mine) > 200:
            self._tokens_mine.clear()
        # An id is given once and for all: only new ones are asked about.
        mine, theirs = self._tokens_mine.setdefault(session_id, (set(), set()))
        keys = [k for k in ids if k not in mine and k not in theirs]
        for i in range(0, len(keys), 500):
            some = keys[i:i + 500]
            theirs |= {r[0] for r in conn.execute(
                f"SELECT id FROM steps.token_ids WHERE id IN ({','.join('?' * len(some))}) AND session != ?", [*some, me])}
        mine.update(k for k in keys if k not in theirs)
        conn.executemany("INSERT OR IGNORE INTO steps.token_ids(id, session) VALUES (?, ?)",
                         [(k, me) for k in keys if k not in theirs])
        rows: dict[tuple[Any, ...], list[int]] = {}
        for key, mid in ids.items():
            if key in theirs:
                continue
            m = messages[mid]
            day = time.strftime("%Y-%m-%d", time.localtime(m["at"]))
            row = rows.setdefault((day, m["model"], m["tier"], int(m["agent"])), [0] * 7)
            for n, value in enumerate((1, m["input"], m["write5"], m["write1"], m["read"], m["output"])):
                row[n] += value
            row[6] = max(row[6], m["context"])
        columns = "session_id, day, model, tier, agent, calls, input, write5, write1, read, output, peak"
        now = {(session_id, *key, *row) for key, row in rows.items()}
        had = {tuple(r) for r in conn.execute(f"SELECT {columns} FROM token_use WHERE session_id = ?", (session_id,))}
        if now != had:
            conn.execute("DELETE FROM token_use WHERE session_id = ?", (session_id,))
            conn.executemany(f"INSERT INTO token_use({columns}) VALUES ({','.join('?' * 12)})", sorted(now))
        # A fork's log begins with the start of the session it came from.
        if start and _short(start["first"]) not in theirs and not conn.execute(
                "SELECT 1 FROM token_starts WHERE session_id = ? AND at = ? AND total = ?",
                (session_id, start["at"], start["total"])).fetchone():
            conn.execute("INSERT OR REPLACE INTO token_starts(session_id, at, model, total, parts) VALUES (?,?,?,?,?)",
                         (session_id, start["at"], start["model"], start["total"],
                          json.dumps(start["parts"], ensure_ascii=False)))

    def uncounted_sessions(self) -> list[tuple[str, str]]:
        """Session id and log of every session with no tokens counted yet."""
        return [(r["session_id"], r["path"]) for r in self._all(
            "SELECT session_id, path FROM claude_sessions WHERE path != ''"
            " AND session_id NOT IN (SELECT session_id FROM token_use) ORDER BY mtime DESC, ended_at DESC")]

    def token_counted(self, session_id: str) -> bool:
        return bool(self._one("SELECT 1 FROM token_use WHERE session_id = ? LIMIT 1", (session_id,)))

    # A session is its folder's project's: a turn moved to another by hand
    # does not take the tokens along.
    _TOKENS_OF = ("claude_sessions s JOIN session_links l ON l.cwd = s.cwd JOIN projects p ON p.id = l.project_id")

    def token_use(self, project_id: Optional[int] = None, since: str = "", until: str = "") -> list[dict[str, Any]]:
        """The rows of a project - or of all - from day `since` up to, and
        without, day `until`."""
        where, args = ["u.day >= ?"], [since]
        if until:
            where.append("u.day < ?")
            args.append(until)
        if project_id:
            where.append("p.id = ?")
            args.append(project_id)
        return self._all("SELECT u.*, p.id AS project_id, s.title, s.ended_at"
                         f" FROM {self._TOKENS_OF} JOIN token_use u ON u.session_id = s.session_id"
                         f" WHERE {' AND '.join(where)}", args)

    def token_first_day(self) -> str:
        """The day Sijil's count begins: nothing is known of before it."""
        return str(self._scalar("SELECT MIN(day) FROM token_use", default=""))

    def token_use_of(self, session_id: str) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM token_use WHERE session_id = ?", (session_id,))

    def token_starts(self, project_id: Optional[int] = None) -> dict[int, dict[str, Any]]:
        """How the last session started in each project - or in one."""
        out: dict[int, dict[str, Any]] = {}
        for row in self._all(f"SELECT t.*, p.id AS project_id FROM {self._TOKENS_OF} JOIN token_starts t"
                             " ON t.session_id = s.session_id" + (" WHERE p.id = ?" if project_id else "")
                             + " ORDER BY t.at", [project_id] if project_id else []):
            out[row.pop("project_id")] = {**row, "parts": json.loads(row["parts"])}
        return out

    def claude_session(self, session_id: str) -> Optional[dict[str, Any]]:
        """A session as History heads it: its title, models, branch and
        dates, and what of it is filed here."""
        row = self._one("SELECT * FROM claude_sessions WHERE session_id = ?", (session_id,))
        prefix = f"claude:{session_id}:"
        counts = self._one(
            "SELECT COUNT(*) AS turns, COALESCE(SUM(commands), 0) AS commands,"
            " COALESCE(SUM(agents), 0) AS agents, COALESCE(SUM(messages), 0) AS messages,"
            " MIN(occurred_at) AS first_at,"
            " MAX(occurred_at) AS last_at, MAX(session) AS filed_title FROM responses"
            " WHERE source_key >= ? AND source_key < ? AND source_key != ''",
            (prefix, prefix + "\uffff")) or {}
        if not row and not counts.get("turns"):
            return None
        out = dict(row or {"session_id": session_id, "title": "", "model": "", "models": "",
                           "branch": "", "cwd": "", "started_at": 0, "ended_at": 0})
        out["title"] = out.get("title") or counts.get("filed_title") or ""
        out.update({k: counts.get(k) or 0 for k in ("turns", "commands", "agents", "messages", "first_at", "last_at")})
        return out

    def copies_of(self, response_id: int) -> list[dict[str, Any]]:
        """Everything made out of one response, so its card can say so."""
        out = [{"kind": "note", "id": r["id"], "title": r["title"] or first_line(r["body"])}
               for r in self._all("SELECT id, title, body FROM notes WHERE source_response_id = ?",
                                  (response_id,))]
        out += [{"kind": "todo", "id": r["id"], "title": first_line(r["text"])}
                for r in self._all("SELECT t.id, t.text FROM todos t JOIN todo_links l"
                                   " ON l.todo_id = t.id WHERE l.kind = 'response'"
                                   " AND l.target_id = ?", (response_id,))]
        return out

    def update_response(self, response_id: int, **fields: Any) -> Optional[dict[str, Any]]:
        """Everything a response allows: its tags and its project.

        The text is not on the list. A response is what Claude said, and the
        moment it can be edited it stops being a record of that.
        """
        sets: list[str] = []
        args: list[Any] = []
        if fields.get("project_id"):
            sets.append("project_id = ?")
            args.append(int(fields["project_id"]))
        if "tags" in fields:
            self.set_item_tags("response", response_id, fields["tags"] or [])
        if sets:
            sets.append("updated_at = ?")
            args.extend([time.time(), response_id])
            self._run(f"UPDATE responses SET {', '.join(sets)} WHERE id = ?", args)
        return self.response(response_id)

    def delete_responses(self, ids: list[int]) -> int:
        """Delete responses, and remember them so sync does not re-file them.

        The transcript still holds a deleted response and always will, so a
        plain DELETE lasts until the next sync. The tombstone makes it stick.
        """
        if not ids:
            return 0
        marks = ",".join("?" * len(ids))
        clean = [int(i) for i in ids]
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO source_tombstones(source_key, deleted_at)"
                f" SELECT source_key, ? FROM responses WHERE id IN ({marks}) AND source_key != ''",
                [time.time(), *clean])
            cur = self._conn.execute(f"DELETE FROM responses WHERE id IN ({marks})", clean)
            self._conn.commit()
        return int(cur.rowcount or 0)

    def tombstoned_keys(self, prefix: str) -> set[str]:
        return {r["source_key"] for r in self._all(
            "SELECT source_key FROM source_tombstones WHERE source_key >= ? AND source_key < ?",
            (prefix, prefix + "￿"))}

    def forget_tombstones(self, prefix: str = "") -> int:
        """Let deleted responses come back on the next sync. Never automatic."""
        self.forget_written()
        if prefix:
            cur = self._run(
                "DELETE FROM source_tombstones WHERE source_key >= ? AND source_key < ?",
                (prefix, prefix + "￿"))
        else:
            cur = self._run("DELETE FROM source_tombstones")
        return int(cur.rowcount or 0)

    def response_keys(self, prefix: str, only: Optional[list[str]] = None) -> dict[str, tuple[int, bool]]:
        """Source key -> (stored length, has a prompt), for one session's run,
        or for these keys of it.

        The length tells a re-sync the difference between a turn it already
        has and the same turn after the session carried on and grew; the prompt
        flag lets a rescan fill in the question for rows filed before prompts
        were kept. One scan of a partial index beats a lookup per message.
        """
        return {
            # Reported as missing, so a rescan files it again: a prompt that is
            # only an image's file name (filed before sessions.py knew that
            # record is not the question), one cut at the old 2,000, and a
            # message from another session that said only that it was one.
            r["source_key"]: (int(r["char_count"]),
                              bool(r["prompt"]) and not r["prompt"].startswith("[Image: source:")
                              and len(r["prompt"]) != 2000
                              and r["prompt"] != "(a message from another Claude session)")
            for r in self._all(
                # `!= ''` is the partial index's own condition: without it
                # SQLite cannot use the index and reads every response - 13 ms
                # a log, most of a minute over a few thousand logs.
                "SELECT source_key, char_count, prompt FROM responses"
                " WHERE source_key >= ? AND source_key < ? AND source_key != ''"
                + (f" AND source_key IN ({','.join('?' * len(only))})" if only and len(only) <= 500 else ""),
                (prefix, prefix + "￿", *(only if only and len(only) <= 500 else ())))
        }

    def claude_sessions(self, project_id: int) -> list[str]:
        """The Claude Code session ids whose responses were filed here
        (`claude:<session id>:<turn>`)."""
        return [r["sid"] for r in self._all(
            "SELECT DISTINCT substr(source_key, 8, instr(substr(source_key, 8), ':') - 1) AS sid"
            " FROM responses WHERE project_id = ? AND source_key LIKE 'claude:%'", (project_id,))
            if r["sid"]]

    # ── related ─────────────────────────────────────────────────────────────
    def related(self, text: str, *, note_id: int = 0, response_id: int = 0,
                 limit: int = 5) -> dict[str, Any]:
        """Notes, responses and todos about the same thing as `text`, best first,
        from every project: a note about a deploy finds the answer that explained
        it. The item itself is left out.

        The index is asked for any of the telling words, which alone matched a
        note that shared one common word ("testing") with this one. So each
        candidate must share a third of them, never fewer than two (all of
        them when there are fewer) - two of eight still let in a note about
        Arabic text for sharing "window" and "testing" - and says which
        (`shared`), most shared first."""
        terms = key_terms(text)
        if not terms:
            return {"terms": [], "notes": [], "responses": [], "todos": []}
        need = min(len(terms), max(2, (len(terms) + 2) // 3))
        match = " OR ".join('"' + t.replace('"', '') + '"' for t in terms)
        pool = max(limit * 8, 40)

        def best(rows: list[dict[str, Any]], *fields: str) -> list[dict[str, Any]]:
            kept = []
            for rank, row in enumerate(rows):
                shared = shared_terms(" ".join(str(row.pop(f, "") or "") for f in fields), terms)
                if len(shared) >= need:
                    kept.append((-len(shared), rank, {**row, "shared": shared}))
            return [row for *_, row in sorted(kept, key=lambda k: k[:2])[:limit]]

        notes = best(self._all("""
            SELECT n.id, n.project_id, n.title, substr(n.body, 1, 240) AS body, n.archived, n.updated_at,
                   p.name AS project_name, bm25(note_fts) AS score,
                   n.title AS _t, substr(n.body, 1, 60000) AS _b
            FROM note_fts x JOIN notes n ON n.id = x.rowid LEFT JOIN projects p ON p.id = n.project_id
            WHERE note_fts MATCH ? AND n.id != ? AND n.archived = 0
            ORDER BY score LIMIT ?""", (match, int(note_id), pool)), "_t", "_b")
        responses = best(self._all("""
            SELECT r.id, r.project_id, substr(r.prompt, 1, 240) AS prompt, substr(r.body, 1, 240) AS body,
                   r.occurred_at, p.name AS project_name, bm25(response_fts) AS score,
                   substr(r.prompt, 1, 20000) AS _p, substr(r.body, 1, 60000) AS _b
            FROM response_fts x JOIN responses r ON r.id = x.rowid LEFT JOIN projects p ON p.id = r.project_id
            WHERE response_fts MATCH ? AND r.id != ?
            ORDER BY score LIMIT ?""", (match, int(response_id), pool)), "_p", "_b")
        likes = " OR ".join("t.text LIKE ?" for _ in terms)
        todos = best(self._all(f"""
            SELECT t.id, t.project_id, t.text, t.done, p.name AS project_name, t.text AS _x
            FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            WHERE t.done = 0 AND ({likes}) ORDER BY t.id DESC LIMIT ?""",
            [*(f"%{t}%" for t in terms), pool]), "_x")
        return {"terms": terms, "notes": notes, "responses": responses, "todos": todos}

    # ── the AI log ──────────────────────────────────────────────────────────
    AI_LOG_KEEP = 300

    def ai_log_add(self, entry: dict[str, Any]) -> None:
        with self.batch():
            self._run("""INSERT INTO ai_log(at, task, target, provider, model, instruction, sent, cut,
                         answer, error, ms) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      (time.time(), entry.get("task", ""), entry.get("target", ""),
                       entry.get("provider", ""), entry.get("model", ""), entry.get("instruction", ""),
                       entry.get("sent") or entry.get("input", ""), int(entry.get("cut") or 0),
                       entry.get("answer", ""), entry.get("error", ""), int(entry.get("ms") or 0)))
            self._run("DELETE FROM ai_log WHERE id <= (SELECT MAX(id) FROM ai_log) - ?", (self.AI_LOG_KEEP,))

    def ai_log(self, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        """The newest requests first, with the heads of what went and came."""
        rows = self._all("""
            SELECT id, at, task, target, provider, model, cut, error, ms, length(sent) AS sent_chars,
                   substr(answer, 1, 200) AS answer_head, length(answer) AS answer_chars
            FROM ai_log ORDER BY id DESC LIMIT ? OFFSET ?""", (limit, offset))
        return {"items": rows, "total": self.scalar("SELECT COUNT(*) FROM ai_log", (), 0)}

    def ai_log_entry(self, entry_id: int) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM ai_log WHERE id = ?", (entry_id,))

    def ai_log_clear(self) -> int:
        return self._run("DELETE FROM ai_log").rowcount

    # ── the MCP log (3.12) ──────────────────────────────────────────────────
    MCP_LOG_KEEP = 300
    # A `read` answer can be 60,000 characters; the log keeps what it began with.
    MCP_LOG_CHARS = 4_000

    def mcp_log_add(self, entry: dict[str, Any]) -> None:
        answer = str(entry.get("answer") or "")
        with self.batch():
            self._run("""INSERT INTO mcp_log(at, tool, arguments, cwd, place, client, answer,
                         answer_chars, error, ms) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                      (time.time(), entry.get("tool", ""), entry.get("arguments", ""),
                       entry.get("cwd", ""), entry.get("place", ""), entry.get("client", ""),
                       answer[:self.MCP_LOG_CHARS], len(answer), entry.get("error", ""),
                       int(entry.get("ms") or 0)))
            self._run("DELETE FROM mcp_log WHERE id <= (SELECT MAX(id) FROM mcp_log) - ?", (self.MCP_LOG_KEEP,))

    def mcp_log(self, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        rows = self._all("""
            SELECT id, at, tool, substr(arguments, 1, 200) AS arguments_head, cwd, place, client,
                   answer_chars, error, ms
            FROM mcp_log ORDER BY id DESC LIMIT ? OFFSET ?""", (limit, offset))
        return {"items": rows, "total": self.scalar("SELECT COUNT(*) FROM mcp_log", (), 0)}

    def mcp_log_entry(self, entry_id: int) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM mcp_log WHERE id = ?", (entry_id,))

    def mcp_log_clear(self) -> int:
        return self._run("DELETE FROM mcp_log").rowcount

    # ── Claude Code's settings (3.15) ───────────────────────────────────────
    CLAUDE_CHANGES_KEEP = 2_000

    def claude_picture(self, path: str) -> Optional[dict[str, str]]:
        row = self._one("SELECT picture FROM claude_files WHERE path = ?", (path,))
        return json.loads(row["picture"]) if row else None

    def claude_changed(self, path: str, picture: dict[str, str], changes: list[dict[str, Any]]) -> None:
        with self.batch():
            self._conn.execute("INSERT OR REPLACE INTO claude_files(path, picture) VALUES (?, ?)",
                               (path, json.dumps(picture, ensure_ascii=False)))
            for c in changes:
                self._conn.execute(
                    "INSERT INTO claude_changes(at, kind, path, folder, key, old, new, by_sijil) VALUES (?,?,?,?,?,?,?,?)",
                    (c["at"], c["kind"], path, c["folder"], c["key"], c["old"], c["new"], int(c["by_sijil"])))
            self._conn.execute(
                "DELETE FROM claude_changes WHERE id <= (SELECT MAX(id) FROM claude_changes) - ?",
                (self.CLAUDE_CHANGES_KEEP,))

    def claude_changes(self) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM claude_changes ORDER BY at DESC, id DESC")

    def claude_change(self, change_id: int) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM claude_changes WHERE id = ?", (change_id,))

    # ── note folders ────────────────────────────────────────────────────────
    def folders(self, project_id: Optional[int]) -> list[dict[str, Any]]:
        owner, args = self._owner(project_id, "f")
        return self._all(f"""
            SELECT f.*, (SELECT COUNT(*) FROM notes n
                         WHERE n.folder_id = f.id AND n.archived = 0) AS note_count,
                   COALESCE((SELECT MAX(n.updated_at) FROM notes n WHERE n.folder_id = f.id),
                            f.created_at) AS last_at
            FROM note_folders f WHERE {owner}
            ORDER BY last_at DESC, f.name COLLATE NOCASE
        """, args)

    def create_folder(self, project_id: Optional[int], name: str) -> dict[str, Any]:
        owner, args = self._owner(project_id)
        order = int(self._scalar(
            f"SELECT COALESCE(MAX(sort_order), -1) + 1 FROM note_folders WHERE {owner}", args))
        cur = self._run(
            "INSERT INTO note_folders(project_id, name, sort_order, created_at) VALUES (?,?,?,?)",
            (int(project_id) if project_id else None, name.strip() or "Folder", order, time.time()))
        return self._one("SELECT * FROM note_folders WHERE id = ?",  # type: ignore[return-value]
                         (cur.lastrowid,))


    def note_folder(self, folder_id: int) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM note_folders WHERE id = ?", (folder_id,))

    def rename_folder(self, folder_id: int, name: str) -> Optional[dict[str, Any]]:
        if name.strip():
            self._run("UPDATE note_folders SET name = ? WHERE id = ?", (name.strip(), folder_id))
        return self._one("SELECT * FROM note_folders WHERE id = ?", (folder_id,))

    def default_folder(self, project_id: Optional[int]) -> int:
        """The place's Scratch folder, made when it is missing (v3)."""
        from . import legacy
        with self._lock:
            folder = legacy.default_folder(self._conn, int(project_id) if project_id else None)
            self._conn.commit()
        return folder

    def delete_folder(self, folder_id: int) -> None:
        """Remove a folder; its notes move to the place's Scratch folder, never
        away. Scratch itself goes only once it is empty - its notes would have
        nowhere to go."""
        from . import legacy
        row = self._one("SELECT project_id, name FROM note_folders WHERE id = ?", (folder_id,))
        if not row:
            return
        with self._lock:
            count = self._conn.execute(
                "SELECT COUNT(*) FROM notes WHERE folder_id = ?", (folder_id,)).fetchone()[0]
            if count:
                target = legacy.default_folder(self._conn, row["project_id"])
                if target == folder_id:
                    raise ValueError(f"{row['name']} is where notes go when they have no other "
                                     "folder. Move its notes elsewhere first, or rename it.")
                self._conn.execute("UPDATE notes SET folder_id = ? WHERE folder_id = ?",
                                   (target, folder_id))
            self._conn.execute("DELETE FROM note_folders WHERE id = ?", (folder_id,))
            self._conn.commit()

    # ── notes ───────────────────────────────────────────────────────────────
    def notes(self, *, project_id: Optional[int] = None, folder_id: int = 0,
              archived: bool = False, query: str = "",
              tag: str = "", everywhere: bool = False, limit: int = 500,
              full: bool = False) -> dict[str, Any]:
        """A project's notes (or General.s), newest edit first, pinned on top.

        `folder_id` 0 is every folder, -1 the unfiled ones. `everywhere` ignores
        the owner entirely, for a search across all notes. A page can hold
        megabytes of pasted log, so the list carries the
        head of each body; `full` (export) carries all of it.
        """
        body = "n.body" if full else "substr(n.body, 1, 1500) AS body"
        def run(mode: str) -> tuple[list[dict[str, Any]], str]:
            joins, where, args = _text_filter("notes", "n", query, mode)
            where = [*where]
            if not everywhere:
                owner, owner_args = self._owner(project_id, "n")
                where.append(owner)
                args += owner_args
            where.append("n.archived = ?")
            args.append(1 if archived else 0)
            if folder_id > 0:
                where.append("n.folder_id = ?")
                args.append(folder_id)
            elif folder_id < 0:
                where.append("n.folder_id IS NULL")
            if tag:
                joins.append("JOIN item_tags it ON it.kind = 'note' AND it.item_id = n.id"
                             " JOIN tags t ON t.id = it.tag_id")
                where.append("t.name = ?")
                args.append(tag)
            rows = self._all(f"""
                SELECT n.id, n.project_id, n.folder_id, n.title, {body}, n.pinned,
                       n.archived, n.archived_by, n.source_response_id,
                       n.char_count, n.plain, n.author, n.created_at, n.updated_at,
                       f.name AS folder_name, p.name AS project_name, p.color AS project_color
                FROM notes n {' '.join(joins)}
                LEFT JOIN note_folders f ON f.id = n.folder_id
                LEFT JOIN projects p ON p.id = n.project_id
                WHERE {' AND '.join(where) or '1=1'}
                ORDER BY n.pinned DESC, n.updated_at DESC
                LIMIT ?
            """, [*args, int(limit)])
            return rows, _matched_how(mode, query)

        rows, matched = run("fts")
        if matched == "words" and not rows:
            loose, how = run("like")
            if loose:
                rows, matched = loose, how
        tags = self._tags_for("note", [int(r["id"]) for r in rows])
        for row in rows:
            row["tags"] = tags.get(int(row["id"]), [])
        return {"items": rows, "total": len(rows), "matched": matched}

    def note(self, note_id: int) -> Optional[dict[str, Any]]:
        row = self._one("""
            SELECT n.*, f.name AS folder_name, p.name AS project_name
            FROM notes n LEFT JOIN note_folders f ON f.id = n.folder_id
            LEFT JOIN projects p ON p.id = n.project_id WHERE n.id = ?
        """, (note_id,))
        if row:
            row["tags"] = self.item_tags("note", note_id)
            row["todos"] = self._all(
                "SELECT t.id, t.text, t.done FROM todos t JOIN todo_links l ON l.todo_id = t.id"
                " WHERE l.kind = 'note' AND l.target_id = ? ORDER BY t.done, t.id", (note_id,))
        return row

    def create_note(self, project_id: Optional[int], body: str, title: str = "",
                    folder_id: Optional[int] = None,
                    source_response_id: Optional[int] = None,
                    tags: Optional[list[str]] = None, plain: bool = False) -> dict[str, Any]:
        now = time.time()
        body = clean_text(body)
        # Every note is in a folder: with none given, the place's Scratch.
        folder_id = folder_id or self.default_folder(project_id)
        cur = self._run(
            "INSERT INTO notes(project_id, folder_id, title, body,"
            " source_response_id, char_count, plain, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (int(project_id) if project_id else None, int(folder_id) if folder_id else None,
             title.strip(), body, source_response_id, len(body), 1 if plain else 0, now, now))
        note_id = int(cur.lastrowid)
        if tags:
            self.set_item_tags("note", note_id, tags)
        return self.note(note_id)  # type: ignore[return-value]

    def update_note(self, note_id: int, **fields: Any) -> Optional[dict[str, Any]]:
        sets: list[str] = []
        args: list[Any] = []
        for key in ("title", "body"):
            if key in fields:
                sets.append(f"{key} = ?")
                args.append(clean_text(fields[key]) if key == "body" else str(fields[key] or "").strip())
        if "body" in fields:
            sets.append("char_count = ?")
            args.append(len(clean_text(fields["body"])))
        for key in ("pinned", "archived", "plain"):
            if key in fields:
                sets.append(f"{key} = ?")
                args.append(1 if fields[key] in (True, 1, "1", "true") else 0)
        if "archived" in fields:
            # Archived or restored by hand: whatever a todo did, it no longer
            # owns this note's state.
            sets.append("archived_by = NULL")
        if "project_id" in fields:
            # A note moving project leaves its folder behind - folders belong
            # to one project - and lands in the new place's Scratch.
            place = int(fields["project_id"]) if fields["project_id"] else None
            sets += ["project_id = ?", "folder_id = ?"]
            args += [place, self.default_folder(place)]
        elif "folder_id" in fields:
            folder = int(fields["folder_id"] or 0)
            if not folder:
                owner = self._one("SELECT project_id FROM notes WHERE id = ?", (note_id,))
                folder = self.default_folder(owner["project_id"] if owner else None)
            sets.append("folder_id = ?")
            args.append(folder)
        if "tags" in fields:
            self.set_item_tags("note", note_id, fields["tags"] or [])
        if sets:
            # Pin and archive are not edits; only the text dates a note.
            if "body" in fields or "title" in fields:
                sets.append("updated_at = ?")
                args.append(time.time())
            args.append(note_id)
            self._run(f"UPDATE notes SET {', '.join(sets)} WHERE id = ?", args)
        return self.note(note_id)

    def delete_note(self, note_id: int) -> None:
        self._run("DELETE FROM notes WHERE id = ?", (note_id,))

    # ── Claude's scratchpad ─────────────────────────────────────────────────
    def pad_rows(self) -> dict[str, dict[str, Any]]:
        """Every kept or skipped scratchpad file, by its path (lowercased)."""
        return {r["path"].lower(): r for r in self._all("SELECT * FROM pad_files")}

    def pad_row(self, path: str) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM pad_files WHERE path = ? COLLATE NOCASE", (path,))

    def pad_set(self, f: dict[str, Any], state: str, copy: str = "") -> None:
        self._run("""INSERT OR REPLACE INTO pad_files(path, state, project_id, folder, session,
                     name, kind, bytes, mtime, copy, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                  (f["path"], state, f.get("project_id"), f.get("folder", ""), f.get("session", ""),
                   f.get("name", ""), f.get("kind", ""), int(f.get("bytes") or 0),
                   float(f.get("mtime") or 0), copy, time.time()))

    def pad_forget(self, path: str) -> None:
        self._run("DELETE FROM pad_files WHERE path = ? COLLATE NOCASE", (path,))

    def pad_forget_under(self, path: str) -> None:
        """Every row inside a folder - not the folder's own."""
        rows = [r["path"] for r in self._all("SELECT path FROM pad_files")]
        prefix = str(Path(path) / "_")[:-1].lower()
        with self.batch():
            for p in rows:
                if str(Path(p)).lower().startswith(prefix):
                    self.pad_forget(p)

    # ── todos ───────────────────────────────────────────────────────────────
    def todos(self, project_id: Optional[int] = None, scope: str = "project",
              include_done: bool = True) -> list[dict[str, Any]]:
        """One project's todos, General.s, or every open one.

        `scope`: `project` for one project (or General when `project_id` is
        None), `all` for every todo in the notebook. Each row carries what it
        links to, so the list can draw the chips without a call per row.
        """
        where, args = [], []
        if scope == "project":
            owner, args = self._owner(project_id, "t")
            where.append(owner)
        if not include_done:
            where.append("t.done = 0")
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        rows = self._all(f"""
            SELECT t.*, p.name AS project_name, p.color AS project_color
            FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            {where_sql}
            ORDER BY t.done, t.sort_order, t.id DESC
        """, args)
        links = self._links_for([int(r["id"]) for r in rows])
        runs = self.latest_runs()
        for row in rows:
            row["links"] = links.get(int(row["id"]), [])
            row["run"] = runs.get(int(row["id"]))
        return rows

    def _links_for(self, todo_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
        if not todo_ids:
            return {}
        marks = ",".join("?" * len(todo_ids))
        rows = self._all(f"""
            SELECT l.todo_id, l.kind, l.target_id,
                   CASE l.kind WHEN 'note' THEN n.title
                               WHEN 'media' THEN COALESCE(NULLIF(substr(m.caption, 1, 120), ''), (
                                   SELECT substr(r2.prompt, 1, 120) FROM media_links ml
                                   JOIN responses r2 ON r2.id = ml.target_id
                                   WHERE ml.media_id = m.id AND ml.kind = 'response'
                                   ORDER BY r2.occurred_at LIMIT 1), 'Image')
                               ELSE '' END AS title,
                   CASE l.kind WHEN 'note' THEN substr(n.body, 1, 300)
                               ELSE substr(r.body, 1, 300) END AS head,
                   CASE l.kind WHEN 'note' THEN n.archived ELSE 0 END AS archived,
                   COALESCE(r.project_id, m.project_id) AS response_project_id
            FROM todo_links l
            LEFT JOIN notes n ON l.kind = 'note' AND n.id = l.target_id
            LEFT JOIN responses r ON l.kind = 'response' AND r.id = l.target_id
            LEFT JOIN media m ON l.kind = 'media' AND m.id = l.target_id
            WHERE l.todo_id IN ({marks})
            ORDER BY l.kind, l.target_id
        """, todo_ids)
        out: dict[int, list[dict[str, Any]]] = {}
        for r in rows:
            out.setdefault(int(r["todo_id"]), []).append({
                "kind": r["kind"], "id": r["target_id"],
                "title": first_line(r["title"] or "", 120) or first_line(r["head"] or "", 60),
                "archived": int(r["archived"] or 0),
                "project_id": r["response_project_id"],
            })
        return out

    def todo(self, todo_id: int) -> Optional[dict[str, Any]]:
        row = self._one("SELECT * FROM todos WHERE id = ?", (todo_id,))
        if row:
            row["links"] = self._links_for([todo_id]).get(todo_id, [])
            row["run"] = self.latest_runs(todo_id).get(todo_id)
        return row

    # ── todos given to Claude (4.0) ─────────────────────────────────────────
    _RUN_FIELDS = ("job_id", "session_id", "worktree", "base", "sent", "state", "waits", "said",
                   "changes", "context", "asked_at", "ended_at")

    @staticmethod
    def _run_out(row: dict[str, Any]) -> dict[str, Any]:
        try:
            row["changes"] = json.loads(row["changes"] or "[]")
        except ValueError:
            row["changes"] = []
        return row

    def latest_runs(self, todo_id: int = 0) -> dict[int, dict[str, Any]]:
        """The newest run of each todo that has one, by the todo's id - or of
        one todo."""
        where, args = ("WHERE todo_id = ?", (todo_id,)) if todo_id else ("", ())
        return {int(r["todo_id"]): self._run_out(r) for r in self._all(
            f"SELECT * FROM todo_runs WHERE id IN (SELECT MAX(id) FROM todo_runs {where} GROUP BY todo_id)", args)}

    def open_runs(self) -> list[dict[str, Any]]:
        """Those Claude still works on, or waits in, with their todo's words."""
        return [self._run_out(r) for r in self._all(
            "SELECT r.*, t.text, t.project_id, p.name AS project_name FROM todo_runs r"
            " JOIN todos t ON t.id = r.todo_id LEFT JOIN projects p ON p.id = t.project_id"
            " WHERE r.state IN ('working', 'asks') ORDER BY r.id")]

    def add_run(self, todo_id: int, *, job_id: str, session_id: str, folder: str, mode: str, model: str,
                sent: str, worktree: str = "", at: float = 0.0) -> dict[str, Any]:
        """`at`: when it was asked - its answer is what came after."""
        now = at or time.time()
        cur = self._run(
            "INSERT INTO todo_runs(todo_id, job_id, session_id, folder, mode, model, sent, worktree,"
            " started_at, asked_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (todo_id, job_id, session_id, folder, mode, model, clean_text(sent), worktree, now, now))
        return self._run_out(self._one("SELECT * FROM todo_runs WHERE id = ?", (cur.lastrowid,)) or {})

    def update_run(self, run_id: int, **fields: Any) -> None:
        sets = [f"{k} = ?" for k in fields if k in self._RUN_FIELDS]
        if sets:
            self._run(f"UPDATE todo_runs SET {', '.join(sets)} WHERE id = ?",
                      [*(json.dumps(v) if k == "changes" else v for k, v in fields.items() if k in self._RUN_FIELDS),
                       run_id])

    def restore_run(self, todo_id: int, was: dict[str, Any]) -> None:
        """A deleted todo is back (Undo), and what Claude answered with it.
        Its job went with the todo; the conversation is still there."""
        run = self.add_run(todo_id, job_id="", at=float(was.get("asked_at") or 0), **{
            k: str(was.get(k) or "") for k in ("session_id", "folder", "mode", "model", "sent", "worktree")})
        state = str(was.get("state") or "")
        self.update_run(run["id"], state=state if state in ("answered", "failed") else "stopped",
                        said=str(was.get("said") or ""), base=str(was.get("base") or ""),
                        changes=was["changes"] if isinstance(was.get("changes"), list) else [],
                        context=int(was.get("context") or 0), ended_at=float(was.get("ended_at") or 0) or time.time())

    def run_sessions(self) -> dict[str, dict[str, Any]]:
        """Claude's sessions that are a todo's run: the todo of each."""
        return {r["session_id"]: {"id": r["todo_id"], "text": r["text"]} for r in self._all(
            "SELECT r.session_id, r.todo_id, t.text FROM todo_runs r JOIN todos t ON t.id = r.todo_id"
            " WHERE r.session_id != ''")}

    def delete_run(self, run_id: int) -> None:
        self._run("DELETE FROM todo_runs WHERE id = ?", (run_id,))

    def create_todo(self, text: str, project_id: Optional[int] = None,
                    links: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        # New todos go to the top of their pile: the thing just written down is
        # the thing being thought about.
        owner, args = self._owner(project_id)
        order = int(self._scalar(
            f"SELECT COALESCE(MIN(sort_order), 0) - 1 FROM todos WHERE {owner}", args))
        cur = self._run(
            "INSERT INTO todos(project_id, text, done, sort_order, created_at) VALUES (?,?,0,?,?)",
            (int(project_id) if project_id else None, clean_text(text).strip(), order, time.time()))
        todo_id = int(cur.lastrowid)
        for link in links or []:
            self.link_todo(todo_id, link["kind"], int(link["id"]))
        return self.todo(todo_id)  # type: ignore[return-value]

    def link_todo(self, todo_id: int, kind: str, target_id: int) -> None:
        if kind not in ("note", "response", "media"):
            raise ValueError("A todo links to a note, a response or an image.")
        self._run("INSERT OR IGNORE INTO todo_links(todo_id, kind, target_id) VALUES (?,?,?)",
                  (todo_id, kind, target_id))

    def set_author(self, kind: str, item_id: int, author: str) -> None:
        """Who wrote a note or a todo: '' the user, 'claude' a session
        through MCP (3.11)."""
        table = {"note": "notes", "todo": "todos"}[kind]
        self._run(f"UPDATE {table} SET author = ? WHERE id = ?", (author, int(item_id)))

    def only_claudes(self, note_id: int) -> bool:
        """Whether a note's text is still just as Claude left it (3.19)."""
        row = self._one("SELECT body, claude_text FROM notes WHERE id = ?", (int(note_id),))
        return bool(row) and row["claude_text"] == _digest(row["body"])

    def claude_wrote(self, note_id: int) -> None:
        """The note's text as it is now is all Claude's."""
        row = self._one("SELECT body FROM notes WHERE id = ?", (int(note_id),))
        if row:
            self._run("UPDATE notes SET claude_text = ? WHERE id = ?", (_digest(row["body"]), int(note_id)))

    def unlink_todo(self, todo_id: int, kind: str, target_id: int) -> None:
        self._run("DELETE FROM todo_links WHERE todo_id = ? AND kind = ? AND target_id = ?",
                  (todo_id, kind, target_id))

    def update_todo(self, todo_id: int, **fields: Any) -> Optional[dict[str, Any]]:
        sets, args = [], []
        done_change: Optional[int] = None
        for key, value in fields.items():
            if key == "text" and str(value).strip():
                sets.append("text = ?")
                args.append(clean_text(str(value)).strip())
            elif key == "done":
                done_change = 1 if value in (True, 1, "1", "true") else 0
                sets += ["done = ?", "done_at = ?"]
                args += [done_change, time.time() if done_change else 0]
            elif key == "project_id":
                sets.append("project_id = ?")
                args.append(int(value) if value else None)
            elif key == "sort_order":
                sets.append("sort_order = ?")
                args.append(int(value))
            elif key == "remind_at":
                # A new time is a new reminder: told again when it comes.
                sets += ["remind_at = ?", "reminded_at = 0"]
                args.append(max(0.0, float(value or 0)))
        if sets:
            args.append(todo_id)
            with self._lock:
                self._conn.execute(f"UPDATE todos SET {', '.join(sets)} WHERE id = ?", args)
                if done_change is not None:
                    self._cascade_done(todo_id, bool(done_change))
                self._conn.commit()
        return self.todo(todo_id)

    def _cascade_done(self, todo_id: int, done: bool) -> None:
        """A finished todo takes the notes that explained it with it.

        Only notes no *other* open todo still points at: a note shared by two
        todos is still needed while either is open. Reopening brings back
        exactly the notes this todo archived - `archived_by` - and never one the
        user archived by hand. Runs inside the caller's lock.
        """
        if done:
            self._conn.execute("""
                UPDATE notes SET archived = 1, archived_by = ?
                WHERE archived = 0 AND id IN (
                    SELECT target_id FROM todo_links WHERE todo_id = ? AND kind = 'note')
                  AND id NOT IN (
                    SELECT l.target_id FROM todo_links l JOIN todos t ON t.id = l.todo_id
                    WHERE l.kind = 'note' AND t.done = 0 AND t.id != ?)
            """, (todo_id, todo_id, todo_id))
        else:
            self._conn.execute(
                "UPDATE notes SET archived = 0, archived_by = NULL WHERE archived_by = ?",
                (todo_id,))

    def delete_todo(self, todo_id: int) -> None:
        self._run("DELETE FROM todos WHERE id = ?", (todo_id,))

    def clear_done_todos(self, project_id: Optional[int] = None, scope: str = "project") -> int:
        if scope == "all":
            cur = self._run("DELETE FROM todos WHERE done = 1")
        else:
            owner, args = self._owner(project_id)
            cur = self._run(f"DELETE FROM todos WHERE done = 1 AND {owner}", args)
        return int(cur.rowcount or 0)

    # ── commands ────────────────────────────────────────────────────────────
    _COMMAND_FIELDS = ("kind", "title", "description", "body", "cwd", "shell")

    def commands(self, project_id: Optional[int]) -> list[dict[str, Any]]:
        owner, args = self._owner(project_id)
        return self._all(f"SELECT * FROM commands WHERE {owner} ORDER BY sort_order, id", args)

    def command(self, command_id: int) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM commands WHERE id = ?", (command_id,))

    @staticmethod
    def _command_values(fields: dict[str, Any]) -> dict[str, Any]:
        """The fields a command may be given, checked and tidied. A command
        line keeps its inner newlines (a here-string, a continued line); the
        others are one line each."""
        out: dict[str, Any] = {}
        for key in Database._COMMAND_FIELDS:
            if key not in fields:
                continue
            value = clean_text(str(fields[key] or ""))
            if key == "kind" and value not in ("command", "file"):
                raise ValueError("A command is a command line or a file to run.")
            if key == "shell" and value not in ("powershell", "cmd", "bash"):
                raise ValueError("Run it with PowerShell, cmd or bash.")
            out[key] = value.strip() if key in ("body", "description", "cwd") else " ".join(value.split())
        return out

    def _group_of(self, project_id: Optional[int], fields: dict[str, Any]) -> Optional[int]:
        """The group a command goes in: `group_id`, or `group_name` - found
        by name in the place, made when it is not there yet (History's
        *Save to Commands* files into "From sessions" this way)."""
        name = " ".join(str(fields.get("group_name") or "").split())
        if name:
            return int(self.command_group_named(project_id, name)["id"])
        gid = fields.get("group_id")
        if not gid:
            return None
        row = self._one("SELECT project_id FROM command_groups WHERE id = ?", (int(gid),))
        if not row or (row["project_id"] or None) != (int(project_id) if project_id else None):
            raise ValueError("That group is not in this place.")
        return int(gid)

    def command_groups(self, project_id: Optional[int]) -> list[dict[str, Any]]:
        owner, args = self._owner(project_id)
        return self._all(f"SELECT * FROM command_groups WHERE {owner} ORDER BY sort_order, id", args)

    def command_group_named(self, project_id: Optional[int], name: str) -> dict[str, Any]:
        """A group of the place by name, made when there is none yet."""
        owner, args = self._owner(project_id)
        row = self._one(f"SELECT * FROM command_groups WHERE {owner} AND name = ? COLLATE NOCASE",
                        [*args, name])
        return row or self.create_command_group(project_id, name)

    def create_command_group(self, project_id: Optional[int], name: str) -> dict[str, Any]:
        name = " ".join((name or "").split())[:80]
        if not name:
            raise ValueError("A group needs a name.")
        owner, args = self._owner(project_id)
        order = int(self._scalar(
            f"SELECT COALESCE(MAX(sort_order), -1) + 1 FROM command_groups WHERE {owner}", args))
        cur = self._run("INSERT INTO command_groups(project_id, name, sort_order, created_at) VALUES (?,?,?,?)",
                        (int(project_id) if project_id else None, name, order, time.time()))
        return self._one("SELECT * FROM command_groups WHERE id = ?", (int(cur.lastrowid),)) or {}

    def rename_command_group(self, group_id: int, name: str) -> Optional[dict[str, Any]]:
        name = " ".join((name or "").split())[:80]
        if not name:
            raise ValueError("A group needs a name.")
        self._run("UPDATE command_groups SET name = ? WHERE id = ?", (name, group_id))
        return self._one("SELECT * FROM command_groups WHERE id = ?", (group_id,))

    def delete_command_group(self, group_id: int, with_commands: bool = False) -> int:
        """A group goes; its commands go with it only when asked, else they
        fall back to no group - at the top of the list."""
        with self._lock:
            gone = 0
            if with_commands:
                gone = self._conn.execute("DELETE FROM commands WHERE group_id = ?", (group_id,)).rowcount
            else:
                self._conn.execute("UPDATE commands SET group_id = NULL WHERE group_id = ?", (group_id,))
            self._conn.execute("DELETE FROM command_groups WHERE id = ?", (group_id,))
            self._conn.commit()
        return int(gone or 0)

    def reorder_command_groups(self, ids: list[int]) -> None:
        with self._lock:
            for order, item_id in enumerate(ids):
                self._conn.execute("UPDATE command_groups SET sort_order = ? WHERE id = ?", (order, int(item_id)))
            self._conn.commit()

    def create_command(self, project_id: Optional[int], **fields: Any) -> dict[str, Any]:
        # New ones go to the bottom: a list of commands is read in the order
        # the user built it - set up, run, test.
        values = {"kind": "command", "shell": "powershell", **self._command_values(fields)}
        values["group_id"] = self._group_of(project_id, fields)
        owner, args = self._owner(project_id)
        order = int(self._scalar(
            f"SELECT COALESCE(MAX(sort_order), -1) + 1 FROM commands WHERE {owner}", args))
        if "sort_order" in fields:
            order = int(fields["sort_order"])
        now = time.time()
        cols = list(values)
        cur = self._run(
            f"INSERT INTO commands(project_id, {', '.join(cols)}, sort_order, created_at, updated_at)"
            f" VALUES (?, {', '.join('?' * len(cols))}, ?, ?, ?)",
            [int(project_id) if project_id else None, *values.values(), order, now, now])
        return self.command(int(cur.lastrowid))  # type: ignore[return-value]

    def update_command(self, command_id: int, **fields: Any) -> Optional[dict[str, Any]]:
        values = self._command_values(fields)
        if "project_id" in fields:
            values["project_id"] = int(fields["project_id"]) if fields["project_id"] else None
        if "group_id" in fields or "group_name" in fields:
            row = self.command(command_id)
            place = values["project_id"] if "project_id" in values else (row["project_id"] if row else None)
            values["group_id"] = self._group_of(place, fields)
        elif "project_id" in values:
            # A group belongs to one place.
            values["group_id"] = None
        if "sort_order" in fields:
            values["sort_order"] = int(fields["sort_order"])
        if values:
            sets = ", ".join(f"{k} = ?" for k in values)
            self._run(f"UPDATE commands SET {sets}, updated_at = ? WHERE id = ?",
                      [*values.values(), time.time(), command_id])
        return self.command(command_id)

    def delete_command(self, command_id: int) -> None:
        self._run("DELETE FROM commands WHERE id = ?", (command_id,))

    def reorder_commands(self, ids: list[int]) -> None:
        with self._lock:
            for order, item_id in enumerate(ids):
                self._conn.execute("UPDATE commands SET sort_order = ? WHERE id = ?", (order, int(item_id)))
            self._conn.commit()

    def command_ran(self, command_id: int) -> None:
        self._run("UPDATE commands SET last_run_at = ? WHERE id = ?", (time.time(), command_id))

    def command_ignores(self, project_id: int) -> set[str]:
        return {r["key"] for r in self._all(
            "SELECT key FROM command_ignores WHERE project_id = ?", (project_id,))}

    def ignore_command(self, project_id: int, key: str) -> None:
        self._run("INSERT OR IGNORE INTO command_ignores(project_id, key, created_at) VALUES (?,?,?)",
                  (project_id, key, time.time()))

    def unignore_command(self, project_id: int, key: str = "") -> int:
        """Offer an ignored suggestion again - or, with no key, all of them."""
        if key:
            cur = self._run("DELETE FROM command_ignores WHERE project_id = ? AND key = ?", (project_id, key))
        else:
            cur = self._run("DELETE FROM command_ignores WHERE project_id = ?", (project_id,))
        return int(cur.rowcount or 0)

    def todo_counts(self) -> dict[str, int]:
        return {
            "open": int(self._scalar("SELECT COUNT(*) FROM todos WHERE done = 0")),
            "global_open": int(self._scalar(
                "SELECT COUNT(*) FROM todos WHERE done = 0 AND project_id IS NULL")),
        }

    # ── search everywhere ───────────────────────────────────────────────────
    SEARCH_KINDS = ("response", "note", "todo", "media")

    def search_all(self, query: str, kinds: Optional[Iterable[str]] = None,
                   limit: int = 8) -> list[dict[str, Any]]:
        """One query across every kind of thing the notebook keeps.

        Each kind is its own group with its own total, so the dialog can say
        "Notes 12" and show the best eight. Bodies never leave here: a result
        carries a one-line snippet cut around the first hit instead.
        """
        wanted = [k for k in (kinds or self.SEARCH_KINDS) if k in self.SEARCH_KINDS]
        groups = [{"kind": kind, **getattr(self, f"_search_{kind}")(query, int(limit))}
                  for kind in wanted]
        # "note 12", "todo:7", "turn #3345" (3.13): the thing a Claude Code
        # session named, by the number it used, first in its group.
        ref = _REF_RE.match(query or "")
        if ref:
            kind = {"turn": "response"}.get(ref[1].lower(), ref[1].lower())
            item = self._search_ref(kind, int(ref[2]))
            for g in groups:
                if item and g["kind"] == kind:
                    rest = [x for x in g["items"] if x["id"] != item["id"]]
                    g["total"] += len(rest) == len(g["items"])
                    g["items"] = [item, *rest][:max(int(limit), 1)]
            # Its group first: it is what was asked for.
            groups.sort(key=lambda g: not (item and g["kind"] == kind))
        return groups

    def _search_ref(self, kind: str, item_id: int) -> Optional[dict[str, Any]]:
        """One note, todo or response by its id, shaped as a search hit."""
        if kind == "note":
            n = self._one("""
                SELECT n.id, n.project_id, n.title, n.archived, n.updated_at, n.pinned, n.plain,
                       substr(n.body, 1, 400) AS head,
                       p.name AS project_name, p.color AS project_color, f.name AS folder_name
                FROM notes n LEFT JOIN projects p ON p.id = n.project_id
                LEFT JOIN note_folders f ON f.id = n.folder_id WHERE n.id = ?""", (item_id,))
            if not n:
                return None
            return {"id": n["id"], "project_id": n["project_id"], "project_name": n["project_name"],
                    "project_color": n["project_color"], "at": n["updated_at"],
                    "title": n["title"] or first_line(n["head"], 140) or "Untitled",
                    "snippet": " ".join((n["head"] or "").split())[:220], "archived": n["archived"],
                    "folder_name": n["folder_name"], "pinned": n["pinned"], "plain": n["plain"],
                    "ref": True}
        if kind == "todo":
            t = self._one("""
                SELECT t.id, t.project_id, t.text, t.done, t.created_at,
                       p.name AS project_name, p.color AS project_color
                FROM todos t LEFT JOIN projects p ON p.id = t.project_id WHERE t.id = ?""", (item_id,))
            if not t:
                return None
            return {"id": t["id"], "project_id": t["project_id"], "project_name": t["project_name"],
                    "project_color": t["project_color"], "at": t["created_at"],
                    "title": first_line(t["text"], 140) or t["text"][:140],
                    "snippet": " ".join(t["text"].split("\n", 1)[1].split())[:220] if "\n" in t["text"] else "",
                    "done": t["done"], "ref": True}
        if kind == "response":
            r = self._one("""
                SELECT r.id, r.project_id, r.occurred_at, substr(r.prompt, 1, 400) AS prompt,
                       substr(r.body, 1, 400) AS body, p.name AS project_name, p.color AS project_color
                FROM responses r LEFT JOIN projects p ON p.id = r.project_id WHERE r.id = ?""", (item_id,))
            if not r:
                return None
            return {"id": r["id"], "project_id": r["project_id"], "project_name": r["project_name"],
                    "project_color": r["project_color"], "at": r["occurred_at"],
                    "title": first_line(r["prompt"] or r["body"], 140),
                    "snippet": " ".join((r["body"] or "").split())[:220], "ref": True}
        return None

    def _search_table(self, table: str, alias: str, select: str, joins: list[str],
                      query: str, order: str, limit: int) -> tuple[list[dict[str, Any]], int]:
        """FTS first, a substring scan when the index finds nothing - the same
        fallback the feed uses, so a result here is never missing there."""
        def run(mode: str) -> tuple[list[dict[str, Any]], int, str]:
            fts_joins, where, args = _text_filter(table, alias, query, mode)
            join_sql = " ".join([*fts_joins, *joins])
            where_sql = " AND ".join(where) or "1=1"
            total = int(self._scalar(
                f"SELECT COUNT(*) FROM {table} {alias} {join_sql} WHERE {where_sql}", args))
            rows = self._all(f"""
                SELECT {select} FROM {table} {alias} {join_sql} WHERE {where_sql}
                ORDER BY {'x.rank' if fts_joins else order} LIMIT ?""", [*args, limit])
            return rows, total, _matched_how(mode, query)

        rows, total, how = run("fts")
        if how == "words" and not total:
            loose = run("like")
            if loose[1]:
                return loose[0], loose[1]
        return rows, total

    def _search_response(self, query: str, limit: int) -> dict[str, Any]:
        page = self.responses(query=query, sort="relevance", limit=limit)
        items = [{
            "id": r["id"], "project_id": r["project_id"], "project_name": r["project_name"],
            "project_color": r["project_color"], "at": r["occurred_at"],
            "title": first_line(r["prompt"] or r["body"], 140),
            "snippet": snippet(r["body"], query),
        } for r in page["items"]]
        return {"total": page["total"], "items": items}

    def _search_note(self, query: str, limit: int) -> dict[str, Any]:
        # A page can hold megabytes of log, so the window around the first
        # hit is cut in SQL rather than the whole body read out for it.
        want, _ = parse_search(query)
        needle = want[0].lower() if want else ""
        rows, total = self._search_table(
            "notes", "n",
            "n.id, n.project_id, n.title, n.archived, n.updated_at, n.pinned, n.plain,"
            " substr(n.body, 1, 200) AS head,"
            f" substr(n.body, max(1, instr(lower(n.body), {self._quote(needle)}) - 120), 480) AS part,"
            " p.name AS project_name, p.color AS project_color, f.name AS folder_name",
            ["LEFT JOIN projects p ON p.id = n.project_id",
             "LEFT JOIN note_folders f ON f.id = n.folder_id"],
            query, "n.archived, n.updated_at DESC", limit)
        items = [{
            "id": n["id"], "project_id": n["project_id"], "project_name": n["project_name"],
            "project_color": n["project_color"], "at": n["updated_at"],
            "title": n["title"] or first_line(n["head"], 140) or "Untitled",
            "snippet": snippet(n["part"], query), "archived": n["archived"],
            "folder_name": n["folder_name"], "pinned": n["pinned"], "plain": n["plain"],
        } for n in rows]
        return {"total": total, "items": items}

    def _search_media(self, query: str, limit: int) -> dict[str, Any]:
        """A picture by its caption, the file it came from, or the prompts
        it was shown to Claude in. Every word has to be in one of them."""
        prompts = ("IFNULL((SELECT group_concat(r.prompt, ' ') FROM media_links l"
                   " JOIN responses r ON r.id = l.target_id"
                   " WHERE l.media_id = m.id AND l.kind = 'response'), '')")
        text = f"(m.caption || ' ' || m.source_path || ' ' || {prompts})"
        want, avoid = parse_search(query)
        where, args = [], []
        for word in want:
            where.append(f"{text} LIKE ? ESCAPE '\\'")
            args.append(_like_pattern(word))
        for word in avoid:
            where.append(f"{text} NOT LIKE ? ESCAPE '\\'")
            args.append(_like_pattern(word))
        if not where:
            return {"total": 0, "items": []}
        where_sql = " AND ".join(where)
        total = int(self._scalar(f"SELECT COUNT(*) FROM media m WHERE {where_sql}", args))
        rows = self._all(f"""
            SELECT m.id, m.project_id, m.caption, m.origin, m.occurred_at,
                   m.width, m.height, {prompts} AS prompts,
                   p.name AS project_name, p.color AS project_color
            FROM media m LEFT JOIN projects p ON p.id = m.project_id
            WHERE {where_sql} ORDER BY m.occurred_at DESC LIMIT ?""", [*args, limit])
        items = [{
            "id": m["id"], "project_id": m["project_id"], "project_name": m["project_name"],
            "project_color": m["project_color"], "at": m["occurred_at"],
            "title": first_line(m["caption"], 140) or first_line(m["prompts"] or "", 140) or {
                "screenshot": "Screenshot", "claude": "Shown to Claude"}.get(m["origin"], "Image"),
            "snippet": snippet(m["caption"] or m["prompts"] or "", query),
            "size": f"{m['width']}×{m['height']}",
        } for m in rows]
        return {"total": total, "items": items}

    def _search_todo(self, query: str, limit: int) -> dict[str, Any]:
        where, args = _like_filter("t", ("text",), query)
        where_sql = " AND ".join(where) or "1=1"
        total = int(self._scalar(f"SELECT COUNT(*) FROM todos t WHERE {where_sql}", args))
        rows = self._all(f"""
            SELECT t.id, t.project_id, t.text, t.done, t.created_at,
                   p.name AS project_name, p.color AS project_color
            FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            WHERE {where_sql} ORDER BY t.done, t.id DESC LIMIT ?""", [*args, limit])
        items = [{
            "id": t["id"], "project_id": t["project_id"], "project_name": t["project_name"],
            "project_color": t["project_color"], "at": t["created_at"],
            "title": first_line(t["text"], 140) or t["text"][:140],
            "snippet": snippet("\n".join(t["text"].split("\n")[1:]), query) if "\n" in t["text"] else "",
            "done": t["done"],
        } for t in rows]
        return {"total": total, "items": items}

    @staticmethod
    def _quote(text: str) -> str:
        """A string literal for SQL. Only for text that has been through
        `parse_search` and ends up inside `instr()`, never as a predicate."""
        return "'" + text.replace("'", "''") + "'"

    # ── dashboard ───────────────────────────────────────────────────────────
    def dashboard(self, place: Optional[int] = None, everywhere: bool = True,
                  days: int = 30, hide: Iterable[str] = ()) -> dict[str, Any]:
        """Everything the Dashboard draws, in one call.

        `everywhere` is every project and General together; otherwise `place`
        is one project, or General (None). Days are local calendar days, keyed
        `YYYY-MM-DD` the way the feed's day headings are, so a bar and a day
        heading always agree. Responses are dated by when the work happened
        (`occurred_at`), notes by their last edit, todos by when they were done.
        """
        import datetime as _dt

        midnight = _dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        week = (midnight - _dt.timedelta(days=6)).timestamp()
        prev_week = (midnight - _dt.timedelta(days=13)).timestamp()
        since = (midnight - _dt.timedelta(days=days - 1)).timestamp()

        def own(alias: str) -> tuple[str, list[Any]]:
            if everywhere:
                return "1=1", []
            return self._owner(place, alias)

        r_own, r_args = own("r")
        n_own, n_args = own("n")
        t_own, t_args = own("t")
        m_own, m_args = own("m")

        def count(sql: str, args: list[Any]) -> int:
            return int(self._scalar(sql, args))

        totals = {
            "responses": count(f"SELECT COUNT(*) FROM responses r WHERE {r_own}", r_args),
            "responses_week": count(
                f"SELECT COUNT(*) FROM responses r WHERE {r_own} AND r.occurred_at >= ?",
                [*r_args, week]),
            "responses_prev_week": count(
                f"SELECT COUNT(*) FROM responses r WHERE {r_own} AND r.occurred_at >= ?"
                " AND r.occurred_at < ?", [*r_args, prev_week, week]),
            "sessions_week": count(
                f"SELECT COUNT(DISTINCT substr(r.source_key, 1, 44)) FROM responses r"
                f" WHERE {r_own} AND r.occurred_at >= ? AND r.source_key LIKE 'claude:%'",
                [*r_args, week]),
            "notes": count(f"SELECT COUNT(*) FROM notes n WHERE {n_own} AND n.archived = 0", n_args),
            "notes_week": count(
                f"SELECT COUNT(*) FROM notes n WHERE {n_own} AND n.updated_at >= ?",
                [*n_args, week]),
            "todos_open": count(f"SELECT COUNT(*) FROM todos t WHERE {t_own} AND t.done = 0", t_args),
            "todos_done_week": count(
                f"SELECT COUNT(*) FROM todos t WHERE {t_own} AND t.done = 1 AND t.done_at >= ?",
                [*t_args, week]),
            "todos_added_week": count(
                f"SELECT COUNT(*) FROM todos t WHERE {t_own} AND t.created_at >= ?",
                [*t_args, week]),
            "media": count(f"SELECT COUNT(*) FROM media m WHERE {m_own}", m_args),
            "media_week": count(
                f"SELECT COUNT(*) FROM media m WHERE {m_own} AND m.occurred_at >= ?",
                [*m_args, week]),
        }
        def per_day(sql: str, args: list[Any]) -> dict[str, int]:
            return {r["day"]: int(r["n"]) for r in self._all(sql, args)}

        responses_by_day = per_day(
            f"SELECT date(r.occurred_at, 'unixepoch', 'localtime') AS day, COUNT(*) AS n"
            f" FROM responses r WHERE {r_own} AND r.occurred_at >= ? GROUP BY day",
            [*r_args, since])
        notes_by_day = per_day(
            f"SELECT date(n.updated_at, 'unixepoch', 'localtime') AS day, COUNT(*) AS n"
            f" FROM notes n WHERE {n_own} AND n.updated_at >= ? GROUP BY day", [*n_args, since])
        done_by_day = per_day(
            f"SELECT date(t.done_at, 'unixepoch', 'localtime') AS day, COUNT(*) AS n"
            f" FROM todos t WHERE {t_own} AND t.done = 1 AND t.done_at >= ? GROUP BY day",
            [*t_args, since])
        activity = []
        for back in range(days - 1, -1, -1):
            day = (midnight - _dt.timedelta(days=back)).strftime("%Y-%m-%d")
            activity.append({"day": day, "responses": responses_by_day.get(day, 0),
                             "notes": notes_by_day.get(day, 0), "done": done_by_day.get(day, 0)})

        # Days in a row with work in them, ending today - or yesterday, so the
        # count does not read 0 every morning before the first answer.
        worked = {r["day"] for r in self._all(
            f"SELECT DISTINCT date(r.occurred_at, 'unixepoch', 'localtime') AS day"
            f" FROM responses r WHERE {r_own} AND r.occurred_at >= ?",
            [*r_args, (midnight - _dt.timedelta(days=400)).timestamp()])}
        streak, cursor = 0, midnight
        if cursor.strftime("%Y-%m-%d") not in worked:
            cursor -= _dt.timedelta(days=1)
        while cursor.strftime("%Y-%m-%d") in worked:
            streak += 1
            cursor -= _dt.timedelta(days=1)

        hours = [0] * 24
        for r in self._all(
                f"SELECT CAST(strftime('%H', r.occurred_at, 'unixepoch', 'localtime') AS INTEGER) AS h,"
                f" COUNT(*) AS n FROM responses r WHERE {r_own} AND r.occurred_at >= ? GROUP BY h",
                [*r_args, (midnight - _dt.timedelta(days=89)).timestamp()]):
            hours[int(r["h"])] = int(r["n"])

        projects = []
        if everywhere:
            projects = self._all("""
                SELECT p.id, p.name, p.color,
                       (SELECT COUNT(*) FROM responses r WHERE r.project_id = p.id
                          AND r.occurred_at >= ?) AS responses_week,
                       (SELECT COUNT(*) FROM responses r WHERE r.project_id = p.id
                          AND r.occurred_at >= ? AND r.occurred_at < ?) AS responses_prev_week,
                       (SELECT COUNT(*) FROM responses r WHERE r.project_id = p.id) AS responses,
                       (SELECT COUNT(*) FROM todos t WHERE t.project_id = p.id AND t.done = 0) AS todos_open,
                       (SELECT COUNT(*) FROM notes n WHERE n.project_id = p.id AND n.archived = 0) AS notes,
                       (SELECT COUNT(*) FROM media m WHERE m.project_id = p.id) AS media,
                       (SELECT MAX(r.occurred_at) FROM responses r WHERE r.project_id = p.id) AS last_activity
                FROM projects p WHERE p.archived = 0
                ORDER BY responses_week DESC, last_activity DESC
            """, [week, prev_week, week])
            for row in projects:
                row["last_activity"] = row["last_activity"] or 0

        todos = self._all(f"""
            SELECT t.id, t.project_id, t.text, t.created_at,
                   (SELECT COUNT(*) FROM todo_links l WHERE l.todo_id = t.id) AS links,
                   p.name AS project_name, p.color AS project_color
            FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            WHERE {t_own} AND t.done = 0 AND (p.id IS NULL OR p.archived = 0)
            ORDER BY t.project_id IS NULL, p.name COLLATE NOCASE, t.sort_order, t.id DESC
            LIMIT 200""", t_args)
        notes = self._all(f"""
            SELECT n.id, n.project_id, n.title, substr(n.body, 1, 400) AS head, n.plain,
                   n.updated_at, n.created_at, n.pinned, f.name AS folder_name,
                   p.name AS project_name, p.color AS project_color
            FROM notes n LEFT JOIN note_folders f ON f.id = n.folder_id
            LEFT JOIN projects p ON p.id = n.project_id
            WHERE {n_own} AND n.archived = 0
            ORDER BY n.updated_at DESC LIMIT 40""", n_args)
        for row in notes:
            row["title"] = row["title"] or first_line(row["head"] or "", 90) or "Untitled"
        media = self._all(f"""
            SELECT m.id, m.project_id, m.caption, m.origin, m.occurred_at, m.width, m.height,
                   p.name AS project_name, p.color AS project_color
            FROM media m LEFT JOIN projects p ON p.id = m.project_id
            WHERE {m_own} ORDER BY m.occurred_at DESC LIMIT 12""", m_args)
        return {"totals": totals, "activity": activity, "streak": streak, "hours": hours,
                "projects": projects, "todos": todos, "notes": notes,
                "media": media, "top_commands": self.top_commands(place, everywhere, hide=hide),
                "models": self.top_models(place, everywhere, since)}

    # ── Home (3.18) ─────────────────────────────────────────────────────────
    def pickup(self, days: int = 14, limit: int = 6) -> list[dict[str, Any]]:
        """Home's *Pick up where you left off*: the projects worked in lately,
        the latest first, each with its last turn - what was asked, when, in
        which session - and its open todos. The folder and what git says of
        it are the server's to add."""
        since = time.time() - days * 86400
        rows = self._all("""
            SELECT p.id, p.name, p.color, MAX(r.occurred_at) AS last_at
            FROM responses r JOIN projects p ON p.id = r.project_id
            WHERE p.archived = 0 AND r.occurred_at >= ?
            GROUP BY p.id ORDER BY last_at DESC LIMIT ?""", [since, int(limit)])
        for row in rows:
            # The last turn the user asked something in: a turn opened by
            # Claude Code's own summary, after a compaction, is passed over.
            turns = self._all("""
                SELECT r.id, r.prompt, r.occurred_at, r.source_key, r.session
                FROM responses r WHERE r.project_id = ?
                ORDER BY r.occurred_at DESC LIMIT 6""", (row["id"],))
            said = next((t for t in turns if _said(str(t.get("prompt") or ""))), {})
            # The session is the newest turn's all the same: Resume goes there.
            last = turns[0] if turns else {}
            key = str(last.get("source_key") or "")
            sid = key.split(":")[1] if key.startswith("claude:") and key.count(":") >= 2 else ""
            known = self._one("SELECT title FROM claude_sessions WHERE session_id = ?", (sid,)) if sid else None
            row.update({
                "response_id": last.get("id"),
                "prompt": _said(str(said.get("prompt") or "")),
                "session_id": sid,
                "session_title": str((known or {}).get("title") or last.get("session") or ""),
                "todos_open": int(self._scalar(
                    "SELECT COUNT(*) FROM todos WHERE project_id = ? AND done = 0", (row["id"],))),
            })
        return rows

    # ── one day (4.0, `morning.py`) ─────────────────────────────────────────
    def day_projects(self, start: float, end: float) -> list[dict[str, Any]]:
        """The projects worked in between two moments, the busiest first. By
        the index on (project, when) alone: no text is read."""
        return self._all("""
            SELECT * FROM (SELECT p.id, p.name, p.color, (
                SELECT COUNT(*) FROM responses r
                WHERE r.project_id = p.id AND r.occurred_at >= ? AND r.occurred_at < ?) AS turns
            FROM projects p WHERE p.archived = 0) WHERE turns > 0 ORDER BY turns DESC, name""", (start, end))

    def day_turns(self, project_id: int, start: float, end: float) -> list[dict[str, Any]]:
        """What was asked in a project then, and how each answer began."""
        return [{"asked": _said(str(r["prompt"] or ""), 300), "head": r["head"]} for r in self._all(
            "SELECT substr(prompt, 1, 2000) AS prompt, substr(body, 1, 1200) AS head FROM responses"
            " WHERE project_id = ? AND occurred_at >= ? AND occurred_at < ? ORDER BY occurred_at",
            (project_id, start, end))]

    def day_todos(self, start: float, end: float) -> dict[str, Any]:
        """How many todos were ticked then, their words, and how many Claude
        answered."""
        done = [r["text"] for r in self._all(
            "SELECT text FROM todos WHERE done = 1 AND done_at >= ? AND done_at < ? ORDER BY done_at", (start, end))]
        return {"done": len(done), "done_words": done[:12], "answered": int(self._scalar(
            "SELECT COUNT(*) FROM todo_runs WHERE state = 'answered' AND ended_at >= ? AND ended_at < ?", (start, end)))}

    def home_todos(self, limit: int = 8) -> dict[str, Any]:
        """Home's *Todos*: the open ones everywhere - those with a reminder
        first, the soonest first, then the newest - and how many there are.
        The ones already due are Home's *Needs you* (`due`)."""
        now = time.time()
        due = self._all("""
            SELECT t.id, t.project_id, t.text, t.created_at, t.remind_at,
                   p.name AS project_name, p.color AS project_color
            FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            WHERE t.done = 0 AND t.remind_at > 0 AND t.remind_at <= ?
              AND (p.id IS NULL OR p.archived = 0)
            ORDER BY t.remind_at""", [now])
        items = self._all("""
            SELECT t.id, t.project_id, t.text, t.created_at, t.remind_at,
                   p.name AS project_name, p.color AS project_color
            FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            WHERE t.done = 0 AND NOT (t.remind_at > 0 AND t.remind_at <= ?)
              AND (p.id IS NULL OR p.archived = 0)
            ORDER BY t.remind_at = 0, t.remind_at, t.created_at DESC, t.id DESC LIMIT ?""", [now, int(limit)])
        total = int(self._scalar("""
            SELECT COUNT(*) FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            WHERE t.done = 0 AND (p.id IS NULL OR p.archived = 0)"""))
        # A todo Claude answered (4.0) waits for the user to read it.
        answers = self._all("""
            SELECT t.id, t.project_id, t.text, r.state, r.ended_at, r.session_id,
                   p.name AS project_name, p.color AS project_color
            FROM todo_runs r JOIN todos t ON t.id = r.todo_id LEFT JOIN projects p ON p.id = t.project_id
            WHERE t.done = 0 AND r.state IN ('answered', 'failed') AND (p.id IS NULL OR p.archived = 0)
              AND r.id = (SELECT MAX(id) FROM todo_runs WHERE todo_id = t.id)
            ORDER BY r.ended_at DESC""")
        told = {r["id"] for r in answers}
        return {"items": [t for t in items if t["id"] not in told], "total": total,
                "due": [t for t in due if t["id"] not in told], "answers": answers}

    def due_reminders(self, now: float) -> list[dict[str, Any]]:
        """Open todos whose reminder has come and was not told yet."""
        return self._all("""
            SELECT t.id, t.project_id, t.text, t.remind_at, p.name AS project_name
            FROM todos t LEFT JOIN projects p ON p.id = t.project_id
            WHERE t.done = 0 AND t.remind_at > 0 AND t.remind_at <= ? AND t.reminded_at < t.remind_at
            ORDER BY t.remind_at""", [now])

    def mark_reminded(self, todo_id: int, now: float) -> None:
        self._run("UPDATE todos SET reminded_at = ? WHERE id = ?", (now, int(todo_id)))

    def top_models(self, project_id: Optional[int], everywhere: bool, since: float,
                   limit: int = 8) -> list[dict[str, Any]]:
        """The models that answered here, by turns - all time and since
        `since` (the Dashboard's 30 days). A turn's model is the one most of
        its answer came from (3.4); `<synthetic>` is Claude Code's own."""
        where, args = ["r.model != ''", "r.model NOT LIKE '<%'"], []
        if not everywhere:
            owner, more = self._owner(project_id, "r")
            where.append(owner)
            args.extend(more)
        return self._all(
            "SELECT r.model, COUNT(*) AS n, COALESCE(SUM(r.occurred_at >= ?), 0) AS recent,"
            " MAX(r.occurred_at) AS last_at FROM responses r"
            f" WHERE {' AND '.join(where)} GROUP BY r.model ORDER BY n DESC LIMIT ?",
            [since, *args, int(limit)])

    # ── stats ───────────────────────────────────────────────────────────────
    def stats(self) -> dict[str, Any]:
        return {
            "projects": int(self._scalar("SELECT COUNT(*) FROM projects")),
            "responses": int(self._scalar("SELECT COUNT(*) FROM responses")),
            "notes": int(self._scalar("SELECT COUNT(*) FROM notes")),
            "todos": int(self._scalar("SELECT COUNT(*) FROM todos WHERE done = 0")),
            "media": int(self._scalar("SELECT COUNT(*) FROM media")),
            "db_path": str(self.path),
            "db_bytes": self.path.stat().st_size if self.path.exists() else 0,
        }

    # ── media ───────────────────────────────────────────────────────────────
    _MEDIA_VIEWS = {
        "claude": "EXISTS (SELECT 1 FROM media_links l WHERE l.media_id = m.id AND l.kind = 'response')",
        "screenshots": "m.origin = 'screenshot'",
    }

    def media_items(self, project_id: Optional[int] = None, view: str = "",
                    query: str = "") -> dict[str, Any]:
        """A place's pictures, newest first, with what each is linked to.

        A search reads the caption, the file it came from and the prompts
        it was shown in - "the login screenshot" is usually findable
        by what the user asked about it.
        """
        owner, args = self._owner(project_id, "m")
        args = list(args)
        where = [owner]
        if view in self._MEDIA_VIEWS:
            where.append(self._MEDIA_VIEWS[view])
        for term in parse_search(query)[0]:
            like = _like_pattern(term)
            where.append("""(m.caption LIKE ? ESCAPE '\\'
                OR m.source_path LIKE ? ESCAPE '\\'
                OR EXISTS (SELECT 1 FROM media_links l JOIN responses r ON r.id = l.target_id
                           WHERE l.media_id = m.id AND l.kind = 'response'
                           AND r.prompt LIKE ? ESCAPE '\\'))""")
            args += [like] * 3
        rows = self._all(f"""
            SELECT m.*,
                   (SELECT COUNT(*) FROM media_links l WHERE l.media_id = m.id
                     AND l.kind = 'response') AS response_count,
                   (SELECT COUNT(*) FROM todo_links t WHERE t.kind = 'media'
                     AND t.target_id = m.id) AS todo_count,
                   (SELECT substr(r.prompt, 1, 200) FROM media_links l JOIN responses r
                     ON r.id = l.target_id WHERE l.media_id = m.id AND l.kind = 'response'
                     ORDER BY r.occurred_at LIMIT 1) AS prompt
            FROM media m WHERE {' AND '.join(where)}
            ORDER BY m.occurred_at DESC, m.id DESC""", args)
        base_args = self._owner(project_id)[1]
        counts = {"all": int(self._scalar(f"SELECT COUNT(*) FROM media m WHERE {owner}", base_args))}
        for key, cond in self._MEDIA_VIEWS.items():
            counts[key] = int(self._scalar(
                f"SELECT COUNT(*) FROM media m WHERE {owner} AND {cond}", base_args))
        return {"items": rows, "counts": counts}

    def media_one(self, media_id: int) -> Optional[dict[str, Any]]:
        """One picture and everything that points at it, or that it points at."""
        row = self._one("""
            SELECT m.*, p.name AS project_name, p.color AS project_color
            FROM media m LEFT JOIN projects p ON p.id = m.project_id WHERE m.id = ?""",
                        (media_id,))
        if not row:
            return None
        row["responses"] = self._all("""
            SELECT r.id, r.project_id, r.prompt, r.occurred_at, r.session,
                   substr(r.body, 1, 400) AS head, p.name AS project_name
            FROM media_links l JOIN responses r ON r.id = l.target_id
            JOIN projects p ON p.id = r.project_id
            WHERE l.media_id = ? AND l.kind = 'response'
            ORDER BY r.occurred_at""", (media_id,))
        row["todos"] = self._all("""
            SELECT t.id, t.text, t.done, t.project_id FROM todo_links l JOIN todos t ON t.id = l.todo_id
            WHERE l.kind = 'media' AND l.target_id = ? ORDER BY t.done, t.id DESC""", (media_id,))
        # A note shows a picture by writing ![...](media:12) - so "used in" is
        # a search for that, not a table that could fall out of step with it.
        row["notes"] = self._all("""
            SELECT id, title, project_id, archived FROM notes
            WHERE body LIKE ? ORDER BY updated_at DESC""", (f"%(media:{int(media_id)})%",))
        return row

    def media_tombstone(self, project_id: Optional[int], sha: str) -> str:
        return f"media:{int(project_id or 0)}:{sha}"

    def add_media(self, project_id: Optional[int], stored: dict[str, Any], *, origin: str,
                  caption: str = "", source_path: str = "", occurred_at: float = 0.0,
                  response_id: Optional[int] = None,
                  conn: Optional[sqlite3.Connection] = None) -> tuple[Optional[int], bool]:
        """File a stored picture in a place. Returns `(id, created)`.

        The same picture twice in one place is one row: pasting it again, or
        Claude being shown a screenshot that is already here, only adds the
        link. A picture deleted here does not come back from a session log -
        but adding it again by hand is the user changing their mind.
        """
        own = conn is None
        if own:
            self._lock.acquire()
            conn = self._conn
        try:
            key = self.media_tombstone(project_id, stored["sha"])
            if origin == "claude":
                if conn.execute("SELECT 1 FROM source_tombstones WHERE source_key = ?",
                                (key,)).fetchone():
                    return None, False
            else:
                conn.execute("DELETE FROM source_tombstones WHERE source_key = ?", (key,))
            now = time.time()
            cur = conn.execute(
                "INSERT OR IGNORE INTO media(project_id, sha, ext, width, height, bytes, caption,"
                " origin, source_path, occurred_at, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (int(project_id) if project_id else None, stored["sha"], stored["ext"],
                 stored["width"], stored["height"], stored["bytes"], caption.strip(), origin,
                 source_path, occurred_at or now, now, now))
            created = bool(cur.rowcount)
            media_id = int(conn.execute(
                "SELECT id FROM media WHERE IFNULL(project_id, 0) = ? AND sha = ?",
                (int(project_id or 0), stored["sha"])).fetchone()[0])
            if not created and source_path:
                conn.execute("UPDATE media SET source_path = ? WHERE id = ? AND source_path = ''",
                             (source_path, media_id))
            if response_id:
                conn.execute("INSERT OR IGNORE INTO media_links(media_id, kind, target_id)"
                             " VALUES (?, 'response', ?)", (media_id, int(response_id)))
            if own:
                conn.commit()
            return media_id, created
        finally:
            if own:
                self._lock.release()

    def update_media(self, media_id: int, **fields: Any) -> Optional[dict[str, Any]]:
        """Its caption, and the place it belongs to.

        Moving a picture to a place that already has it merges the two: the
        links come along and one row is left.
        """
        row = self._one("SELECT * FROM media WHERE id = ?", (media_id,))
        if not row:
            return None
        sets, args = [], []
        if "caption" in fields:
            sets.append("caption = ?")
            args.append(clean_text(str(fields["caption"] or "")).strip())
        with self._lock:
            if "project_id" in fields:
                target = int(fields["project_id"] or 0) or None
                twin = self._conn.execute(
                    "SELECT id FROM media WHERE IFNULL(project_id, 0) = ? AND sha = ? AND id != ?",
                    (int(target or 0), row["sha"], media_id)).fetchone()
                if twin:
                    twin_id = int(twin[0])
                    self._conn.execute(
                        "INSERT OR IGNORE INTO media_links(media_id, kind, target_id)"
                        " SELECT ?, kind, target_id FROM media_links WHERE media_id = ?",
                        (twin_id, media_id))
                    self._conn.execute(
                        "UPDATE OR IGNORE todo_links SET target_id = ? WHERE kind = 'media'"
                        " AND target_id = ?", (twin_id, media_id))
                    self._conn.execute("DELETE FROM media WHERE id = ?", (media_id,))
                    self._conn.commit()
                    media_id = twin_id
                else:
                    sets.append("project_id = ?")
                    args.append(target)
            if sets:
                sets.append("updated_at = ?")
                args.extend([time.time(), media_id])
                self._conn.execute(f"UPDATE media SET {', '.join(sets)} WHERE id = ?", args)
            self._conn.commit()
        return self.media_one(media_id)

    def delete_media(self, ids: list[int]) -> int:
        """Delete pictures, tombstoned so a session log does not bring them back."""
        if not ids:
            return 0
        clean = [int(i) for i in ids]
        marks = ",".join("?" * len(clean))
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO source_tombstones(source_key, deleted_at)"
                f" SELECT 'media:' || IFNULL(project_id, 0) || ':' || sha, ? FROM media"
                f" WHERE id IN ({marks})", [time.time(), *clean])
            cur = self._conn.execute(f"DELETE FROM media WHERE id IN ({marks})", clean)
            self._conn.commit()
        return int(cur.rowcount or 0)

    def media_shas(self) -> set[str]:
        return {r["sha"] for r in self._all("SELECT DISTINCT sha FROM media")}

    def media_places(self) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
        """Where every picture is filed, by source path (lower-cased) and by
        hash - so the inbox can say "already in tidepool" about a screenshot."""
        by_path: dict[str, list[dict[str, Any]]] = {}
        by_sha: dict[str, list[dict[str, Any]]] = {}
        for r in self._all("""
                SELECT m.source_path, m.sha, IFNULL(m.project_id, 0) AS project_id,
                       IFNULL(p.name, 'General') AS name
                FROM media m LEFT JOIN projects p ON p.id = m.project_id"""):
            place = {"project_id": r["project_id"], "name": r["name"]}
            if r["source_path"]:
                by_path.setdefault(r["source_path"].lower(), []).append(place)
            by_sha.setdefault(r["sha"], []).append(place)
        return by_path, by_sha

    def response_id_for(self, source_key: str,
                        conn: Optional[sqlite3.Connection] = None) -> Optional[int]:
        row = (conn or self._conn).execute(
            # `!= ''` lets SQLite use the partial index (see response_keys).
            "SELECT id FROM responses WHERE source_key = ? AND source_key != ''",
            (source_key,)).fetchone()
        return int(row[0]) if row else None

    # ── backup & restore ────────────────────────────────────────────────────
    def _snapshot(self, label: str, folder: Optional[Path] = None) -> Path:
        """A consistent copy of the live database, safe while it is open.

        `VACUUM INTO` writes a compacted, self-contained file (WAL folded in),
        which a file copy of an open WAL database is not.
        """
        target_dir = folder or (self.path.parent / "backups")
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        target = target_dir / f"sijil_{stamp}_{label}.db"
        n = 2
        while target.exists():
            target = target_dir / f"sijil_{stamp}_{label}-{n}.db"
            n += 1
        with self._lock:
            self._conn.commit()
            self._conn.execute("VACUUM INTO ?", (str(target),))
        return target

    def backup(self, label: str = "manual", target: Optional[Path] = None) -> Path:
        if target is None:
            return self._snapshot(label)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.unlink()
        with self._lock:
            self._conn.commit()
            self._conn.execute("VACUUM INTO ?", (str(target),))
        return target

    def backups(self) -> list[dict[str, Any]]:
        folder = self.path.parent / "backups"
        if not folder.is_dir():
            return []
        out = []
        for path in sorted(folder.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
            stat = path.stat()
            out.append({"path": str(path), "name": path.name, "bytes": stat.st_size,
                        "created_at": stat.st_mtime,
                        "label": path.stem.rsplit("_", 1)[-1] if "_" in path.stem else ""})
        return out

    def prune_backups(self, keep: int, label: str = "launch") -> int:
        """Keep the newest `keep` automatic snapshots. Manual ones are the
        user's and are never removed by anything but the user."""
        auto = [b for b in self.backups() if b["label"].startswith(label)]
        gone = 0
        for b in auto[max(1, keep):]:
            with contextlib.suppress(OSError):
                Path(b["path"]).unlink()
                gone += 1
        return gone

    @staticmethod
    def check_file(path: Path) -> str:
        """'' if `path` is a Sijil database, otherwise why it is not."""
        if not path.is_file():
            return "That file does not exist."
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                names = {r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                ok = conn.execute("PRAGMA quick_check").fetchone()[0]
            finally:
                conn.close()
        except sqlite3.DatabaseError:
            return "That file is not a database."
        if ok != "ok":
            return "That database is damaged."
        if not ({"responses", "notes"} <= names or "entries" in names):
            return "That database is not a Sijil notebook."
        return ""

    def restore(self, source: Path) -> dict[str, Any]:
        """Replace the whole notebook with `source`, keeping a way back.

        The current state is snapshotted first, so a restore is itself undoable
        by restoring that snapshot. The source is copied, never moved: it may be
        the only copy the user has. A v1 file is migrated on the way in, the
        same as on a first launch.
        """
        problem = self.check_file(source)
        if problem:
            raise ValueError(problem)
        before = self._snapshot("before-restore")
        staged = self.path.with_suffix(".restoring")
        shutil.copy2(source, staged)
        with self._lock:
            self._conn.close()
            for suffix in ("-wal", "-shm"):
                with contextlib.suppress(OSError):
                    Path(str(self.path) + suffix).unlink()
            staged.replace(self.path)
            self._open()
            # The steps file is not in a backup: what it holds now belongs
            # to the notebook just replaced. The next sync reads every log
            # once more, and each turn's steps are written again.
            self._conn.execute("UPDATE claude_sessions SET size = 0, mtime = 0")
            self._conn.commit()
        return {"restored_from": str(source), "previous_saved_to": str(before),
                "migrated": self.migrated}

    # ── Claude session links ────────────────────────────────────────────────
    def session_links(self) -> dict[str, dict[str, Any]]:
        return {r["cwd"]: r for r in self._all("SELECT * FROM session_links")}

    def upsert_session_link(self, cwd: str, **fields: Any) -> dict[str, Any]:
        allowed = ("folder", "label", "project_id", "linked", "last_sync", "last_seen")
        given = {k: v for k, v in fields.items() if k in allowed}
        with self._lock:
            self._conn.execute(
                "INSERT INTO session_links(cwd) VALUES (?) ON CONFLICT(cwd) DO NOTHING", (cwd,))
            if given:
                sets = ", ".join(f"{k} = ?" for k in given)
                self._conn.execute(f"UPDATE session_links SET {sets} WHERE cwd = ?",
                                   [*given.values(), cwd])
            self._conn.commit()
        return self._one("SELECT * FROM session_links WHERE cwd = ?", (cwd,))  # type: ignore[return-value]


# ── related ─────────────────────────────────────────────────────────────────
# Words too common to say what a text is about, in the two languages the
# notebook is written in.
_STOP = set("""
a about above after again all also am an and any are as at be because been before being below between
both but by can could did do does doing done down during each few for from further get got had has have
having he her here hers him his how i if in into is it its just like make me more most my no nor not now
of off on once only or other our out over own same she should so some such than that the their them
then there these they this those through to too under until up use used using very was we were what
when where which while who why will with would you your yes ok okay want need see also still one two
file files line lines code thing things way new sijil claude note notes right something currently
think maybe really just good better show shows showing item items work works working go going
nothing anything everything something thing able made makes making let lets know knew tell told
said says say ask asked check checked please already without within again back much many every
another different instead since should would could might must take takes give gives put set try
keep kept left ready next last first time times now here there don doesn didn isn aren wasn won can
cannot same other others look looks looked find found seem seems fine sure true false
في من على الى إلى عن مع هذا هذه ذلك التي الذي ان أن او أو لا ما لم لن كان كانت هو هي هم انا أنا
""".split())


def key_terms(text: str, limit: int = 8) -> list[str]:
    """The words that say most about a text: frequent in it, long, and not
    common anywhere - a cheap stand-in for TF-IDF that needs no corpus."""
    counts: dict[str, int] = {}
    for word in re.findall(r"[\w؀-ۿ][\w؀-ۿ\-]{2,}", text.lower()):
        if word in _STOP or word.isdigit():
            continue
        counts[word] = counts.get(word, 0) + 1
    ranked = sorted(counts, key=lambda w: (counts[w] * min(len(w), 12)), reverse=True)
    return ranked[:limit]


def shared_terms(text: str, terms: list[str]) -> list[str]:
    """Which of `terms` are words of `text` - whole words, the way the index
    reads them, so `tools` is not found inside `toolset`."""
    words = set(re.findall(r"[\w؀-ۿ][\w؀-ۿ\-]*", text.lower()))
    found = []
    for term in terms:
        # A hyphenated term is several words to the index; all must be there.
        if term in words or all(part in words for part in term.split("-") if part):
            found.append(term)
    return found


def pick_color(used: dict[str, int], avoid: str = "") -> str:
    """The least used colour, ties in `COLOR_ORDER`; never `avoid` (the
    colour of the project just above) when there is any other."""
    choices = [c for c in COLOR_ORDER if c != avoid] or COLOR_ORDER
    return min(choices, key=lambda c: (used.get(c, 0), COLOR_ORDER.index(c)))
