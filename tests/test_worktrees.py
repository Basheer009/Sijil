"""4.0: a session in a git worktree Claude Code made (`<project>\\.claude\\worktrees\\x`)
is the project's. Its dot-folder made it look like a tool's until then."""

import pytest
from fakeclaude import answer, mangle, write_session

from sijil import sessions
from sijil.db import Database


@pytest.fixture
def project(sandbox):
    folder = sandbox.work / "tidepool"
    tree = folder / ".claude" / "worktrees" / "todo-7"
    tree.mkdir(parents=True)
    return folder, tree


def test_whose_a_folder_is(project):
    folder, tree = project
    for cwd in (tree, tree / "src" / "deep"):
        assert sessions.home_of(str(cwd)) == str(folder)
    for own in (str(folder), str(folder / ".claude"), "C:\\x\\.claude\\worktrees", ""):
        assert sessions.home_of(own) == own
    assert sessions.home_logs(mangle(tree)) == mangle(folder)
    assert not sessions.is_internal(str(tree)) and not sessions.is_internal("", mangle(tree))
    # A tool's own folder stays a tool's, worktree or not.
    for tool in ("C:\\Users\\a\\.claude-mem\\observer", "C:\\Users\\a\\.tool\\x\\.claude\\worktrees\\y"):
        assert sessions.is_internal(tool) and sessions.is_internal("", mangle(tool))


def test_it_is_filed_in_its_project(sandbox, project):
    folder, tree = project
    write_session(sandbox.claude, folder, [("one", answer("one"))], "aaaaaaaa-0000-4000-8000-000000000001")
    write_session(sandbox.claude, tree, [("two", answer("two"))], "aaaaaaaa-0000-4000-8000-000000000002")
    db = Database()
    seen = sessions.survey(db)
    assert [(w["cwd"], w["folder"], w["sessions"]) for w in seen["workspaces"]] == [(str(folder), mangle(folder), 2)]
    done = sessions.sync(db)
    assert done["created"] == 2 and [p["name"] for p in db.projects()] == ["tidepool"]
    assert set(db.session_links()) == {str(folder)}
    assert db.session_links()[str(folder)]["folder"] == mangle(folder)
    again = sessions.sync(db)
    assert (again["created"], again["updated"]) == (0, 0)


def test_one_with_only_a_worktrees_log_starts_the_project_itself(sandbox, project):
    folder, tree = project
    write_session(sandbox.claude, tree, [("two", answer("two"))])
    db = Database()
    assert sessions.sync(db)["created"] == 1
    assert set(db.session_links()) == {str(folder)} and db.projects()[0]["name"] == "tidepool"
    # Only this project's: its worktrees' logs are read with its own.
    write_session(sandbox.claude, tree, [("three", answer("three"))])
    assert sessions.sync(db, only=[str(folder)])["created"] == 1


def test_a_switched_off_project_keeps_its_worktrees_off(sandbox, project):
    folder, tree = project
    write_session(sandbox.claude, tree, [("two", answer("two"))])
    db = Database()
    db.upsert_session_link(str(folder), folder=mangle(folder), label="tidepool", linked=0)
    assert sessions.sync(db)["created"] == 0


def test_a_worktrees_docs_are_a_copy_and_are_not_listed(sandbox, project):
    folder, tree = project
    for place in (folder, tree):
        (place / "CLAUDE.md").write_text("# Rules\n", encoding="utf-8")
    write_session(sandbox.claude, folder, [("one", answer("one"))])
    write_session(sandbox.claude, tree, [("two", answer("two"))])
    db = Database()
    sessions.sync(db)
    from fastapi.testclient import TestClient
    from sijil.server import create_app
    found = str(TestClient(create_app()).get("/api/memory").json())
    assert "tidepool" in found and "todo-7" not in found
