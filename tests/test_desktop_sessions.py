"""3.20.1: sessions of Claude's desktop app. One started with no folder runs in a
scratch folder of the app's; when a folder is chosen, the log goes to that
folder's logs, and what was filed of it goes along."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fakeclaude import _stamp, answer, mangle, write_session

from sijil import relocate, sessions
from sijil.db import Database

SID = "de5c7000-0000-4000-8000-000000000001"


class Desktop:
    """The app's own scratch folder, and a session that starts in it."""

    def __init__(self, sandbox) -> None:
        base = sandbox.home / "AppData" / "Roaming" / "Claude" / "scratch-workspaces" / "acc" / "org"
        self.scratch = base / "scratch-2026-12-28-0a1b2c"
        self.scratch.mkdir(parents=True)
        self.projects = sandbox.claude / "projects"
        self.log = self.projects / mangle(self.scratch) / f"{SID}.jsonl"
        self.log.parent.mkdir(parents=True)
        self.at = datetime.now(timezone.utc) - timedelta(hours=2)
        self.n = 0

    def write(self, cwd: Path, *pairs: tuple[str, str], **more) -> None:
        with self.log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "custom-title", "customTitle": "App ideas", "sessionId": SID}) + "\n")
            for kind, text in [x for q, a in pairs for x in (("user", q), ("assistant", a))]:
                self.n += 1
                self.at += timedelta(minutes=1)
                fh.write(json.dumps({"type": kind, "cwd": str(cwd), "sessionId": SID, "uuid": f"d{self.n}",
                                     "timestamp": _stamp(self.at), "message": {
                                         "role": kind, "content": [{"type": "text", "text": text}]}}) + "\n")

    def choose(self, folder: Path) -> None:
        """What the app does (seen 28 Dec 2026): the log moves, a record says where to."""
        folder.mkdir(exist_ok=True)
        to = self.projects / mangle(folder) / self.log.name
        to.parent.mkdir(exist_ok=True)
        self.log.rename(to)
        self.log = to
        with to.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "relocated", "sessionId": SID, "relocatedCwd": str(folder)}) + "\n")


@pytest.fixture
def desktop(sandbox) -> Desktop:
    return Desktop(sandbox)


def names(db: Database) -> dict[str, int]:
    return {p["name"]: p["response_count"] for p in db.projects(include_archived=True)}


def test_a_session_that_chose_its_folder_is_that_folders(sandbox, desktop):
    db = Database()
    desktop.write(desktop.scratch, ("Look at my work", answer("the work")))
    sessions.sync(db)
    assert names(db) == {sessions.NO_FOLDER: 1}
    desktop.choose(sandbox.work / "ledger")
    desktop.write(sandbox.work / "ledger", ("Go on", answer("the rest")))
    result = sessions.sync(db)
    assert names(db) == {"ledger": 2} and result["created"] == 1 and result["updated"] == 1
    assert list(db.session_links()) == [str(sandbox.work / "ledger")]
    row = db.query("SELECT cwd, title FROM claude_sessions")[0]
    assert row == {"cwd": str(sandbox.work / "ledger"), "title": "App ideas"}
    # And it stays so.
    assert sessions.sync(db, rescan_all=True)["updated"] == 0
    assert names(db) == {"ledger": 2}


def test_it_is_seen_at_once_even_before_the_next_answer(sandbox, desktop):
    db = Database()
    desktop.write(desktop.scratch, ("Look at my work", answer("the work")))
    sessions.sync(db)
    desktop.choose(sandbox.work / "ledger")
    assert sessions.sync(db)["updated"] == 1
    assert names(db) == {"ledger": 1}


def test_a_notebook_that_filed_it_wrong_is_put_right(sandbox, desktop):
    """As 3.20 left it: a project named after the scratch folder, its link
    saying the logs are the chosen folder's, and no name for the session."""
    db = Database()
    desktop.write(desktop.scratch, ("Look at my work", answer("the work")))
    desktop.choose(sandbox.work / "ledger")
    desktop.write(sandbox.work / "ledger", ("Go on", answer("the rest")))
    sessions.sync(db)
    right = names(db)
    pid = db.projects()[0]["id"]
    stat = desktop.log.stat()
    with db.batch() as conn:
        conn.execute("UPDATE projects SET name = ?, slug = ? WHERE id = ?", (desktop.scratch.name, desktop.scratch.name, pid))
        conn.execute("UPDATE session_links SET cwd = ?, label = ?", (str(desktop.scratch), desktop.scratch.name))
        conn.execute("UPDATE claude_sessions SET cwd = ?, title = '', size = ?, mtime = ?",
                     (str(desktop.scratch), stat.st_size, stat.st_mtime))
        conn.execute("DELETE FROM settings WHERE key = 'v3201_sessions'")
    db.close()
    db = Database()
    sessions.sync(db)
    assert names(db) == right == {"ledger": 2}
    assert db.claude_session(SID)["title"] == "App ideas"
    # Once: opened again, nothing is to be read.
    db.close()
    db = Database()
    assert sessions.sync(db)["sessions"] == 0


def test_what_the_user_put_there_keeps_the_project(sandbox, desktop):
    db = Database()
    desktop.write(desktop.scratch, ("Look at my work", answer("the work")), ("More", answer("more")))
    sessions.sync(db)
    pid = db.projects()[0]["id"]
    db.create_note(pid, body="mine")
    elsewhere = db.create_project("elsewhere")["id"]
    first = db.query("SELECT id FROM responses ORDER BY occurred_at")[0]["id"]
    db.update_response(first, project_id=elsewhere)
    desktop.choose(sandbox.work / "ledger")
    sessions.sync(db)
    # The note's project stays, and the turn moved by hand is where it was put.
    assert names(db) == {sessions.NO_FOLDER: 0, "elsewhere": 1, "ledger": 1}


def test_sessions_with_no_folder_share_one_project(sandbox, desktop):
    db = Database()
    desktop.write(desktop.scratch, ("One", answer("one")))
    write_session(sandbox.claude, desktop.scratch.with_name("scratch-2026-12-29-aaaaaa"), [("Two", answer("two"))])
    sessions.sync(db)
    assert names(db) == {sessions.NO_FOLDER: 2}
    # The folder's name is not the project's: that is no sign that it moved.
    assert sessions.sync(db)["created"] == 0
    assert names(db) == {sessions.NO_FOLDER: 2} and not db.settings().get("folder_moves")


def test_a_copy_that_goes_on_leaves_the_first_its_turns(sandbox):
    db = Database()
    a, b = sandbox.work / "first", sandbox.work / "second"
    a.mkdir()
    b.mkdir()
    write_session(sandbox.claude, a, [("One", answer("one"))], session_id=SID, start=datetime(2026, 12, 20, tzinfo=timezone.utc))
    sessions.sync(db)
    write_session(sandbox.claude, b, [("One", answer("one")), ("Two", answer("two"))], session_id=SID)
    sessions.sync(db)
    assert names(db)["first"] == 1


def test_a_worktree_in_a_hidden_folder_does_not_take_the_session(sandbox, desktop):
    home = sandbox.work / "app"
    home.mkdir()
    desktop.log = desktop.projects / mangle(home) / f"{SID}.jsonl"
    desktop.log.parent.mkdir()
    desktop.write(home, ("One", answer("one")))
    tree = home / ".claude" / "worktrees" / "x"
    tree.parent.mkdir(parents=True)
    desktop.choose(tree)
    desktop.write(tree, ("Two", answer("two")))
    assert sessions.read_session(desktop.log)["cwd"] == str(home)


def test_a_name_given_wins_over_claudes(sandbox):
    path = write_session(sandbox.claude, sandbox.work / "app", [("One", answer("one"))], title="Claude's name")
    assert sessions.read_session(path)["title"] == "Claude's name"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "custom-title", "customTitle": "Mine"}) + "\n")
        fh.write(json.dumps({"type": "ai-title", "aiTitle": "Claude's later name"}) + "\n")
    assert sessions.read_session(path)["title"] == "Mine"


def test_a_move_takes_the_record_of_the_chosen_folder_along(sandbox, desktop):
    desktop.write(desktop.scratch, ("One", answer("one")))
    old, new = sandbox.work / "ledger", sandbox.work / "moved"
    desktop.choose(old)
    desktop.write(old, ("Two", answer("two")))
    run = relocate.Run("move", str(old), str(new))
    relocate._point(desktop.log, run, lambda cwd: relocate.moved(cwd, str(old), str(new)))
    records = [json.loads(x) for x in desktop.log.read_text(encoding="utf-8").splitlines()]
    assert [r["relocatedCwd"] for r in records if r["type"] == "relocated"] == [str(new)]
    assert {r["cwd"] for r in records if "cwd" in r} == {str(desktop.scratch), str(new)}
