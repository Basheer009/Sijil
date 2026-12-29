"""claude-mem's notes of a project that was renamed (3.20). Its merge leaves
`project` as it was and writes the new name in `merged_into_project`; read by
`project` alone, a moved project's claude-mem tab was empty."""

from __future__ import annotations

import sqlite3

import pytest

from sijil import claudemem


@pytest.fixture
def mem(sandbox):
    """A claude-mem database in the shape 17.16 makes, less what Sijil never reads."""
    path = sandbox.mem / "claude-mem.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE sdk_sessions (id INTEGER PRIMARY KEY, content_session_id TEXT, memory_session_id TEXT,
            project TEXT, platform_source TEXT, cwd TEXT);
        CREATE TABLE observations (id INTEGER PRIMARY KEY, memory_session_id TEXT, project TEXT, type TEXT, title TEXT,
            subtitle TEXT, narrative TEXT, facts TEXT, concepts TEXT, files_read TEXT, files_modified TEXT,
            created_at_epoch INTEGER, merged_into_project TEXT);
        CREATE TABLE session_summaries (id INTEGER PRIMARY KEY, memory_session_id TEXT, project TEXT, request TEXT,
            investigated TEXT, learned TEXT, completed TEXT, next_steps TEXT, notes TEXT, files_edited TEXT,
            created_at_epoch INTEGER, merged_into_project TEXT);""")

    def note(session: str, project: str, into: str | None = None, cwd: str = "", title: str = "") -> None:
        if not conn.execute("SELECT 1 FROM sdk_sessions WHERE memory_session_id = ?", (f"m-{session}",)).fetchone():
            conn.execute("INSERT INTO sdk_sessions(content_session_id, memory_session_id, project, platform_source, cwd)"
                         " VALUES (?,?,?,'claude',?)", (session, f"m-{session}", project, cwd))
        conn.execute("INSERT INTO observations(memory_session_id, project, type, title, created_at_epoch,"
                     " merged_into_project) VALUES (?,?,'change',?,1797800000000,?)",
                     (f"m-{session}", project, title or f"{project} note", into))
        conn.execute("INSERT INTO session_summaries(memory_session_id, project, request, created_at_epoch,"
                     " merged_into_project) VALUES (?,?,?,1797800000000,?)", (f"m-{session}", project, title, into))
        conn.commit()

    yield note
    conn.close()


def titles(*projects: str) -> set[str]:
    return {i["title"] for i in claudemem.read(list(projects), kind="observations")["items"]}


def test_a_renamed_projects_notes_show_under_the_new_name(mem):
    mem("a", "lantern", into="lighthouse")
    mem("b", "lighthouse")
    mem("c", "orchard")
    got = claudemem.read(["lighthouse"], kind="observations")
    assert got["counts"] == {"summaries": 2, "observations": 2}
    assert titles("lighthouse") == {"lantern note", "lighthouse note"}
    assert titles("lantern") == {"lantern note"}            # the old name still finds its own
    assert titles("orchard") == {"orchard note"}
    # A search is held to the project too.
    assert claudemem.read(["orchard"], kind="observations", q="note")["counts"]["observations"] == 1


def test_a_folder_moved_twice_keeps_all_of_its_notes(mem):
    # a's notes say b, and stay so when b becomes c: a merge changes only
    # notes that were never merged.
    mem("a", "first", into="second")
    mem("b", "second", into="third")
    mem("c", "third")
    assert titles("third") == {"first note", "second note", "third note"}


def test_a_claude_mem_that_cannot_merge_is_read_as_before(sandbox):
    conn = sqlite3.connect(sandbox.mem / "claude-mem.db")
    conn.executescript("""
        CREATE TABLE sdk_sessions (id INTEGER PRIMARY KEY, content_session_id TEXT, memory_session_id TEXT,
            project TEXT, platform_source TEXT, cwd TEXT);
        CREATE TABLE observations (id INTEGER PRIMARY KEY, memory_session_id TEXT, project TEXT, type TEXT, title TEXT,
            subtitle TEXT, narrative TEXT, facts TEXT, concepts TEXT, files_read TEXT, files_modified TEXT,
            created_at_epoch INTEGER);
        CREATE TABLE session_summaries (id INTEGER PRIMARY KEY, memory_session_id TEXT, project TEXT, request TEXT,
            investigated TEXT, learned TEXT, completed TEXT, next_steps TEXT, notes TEXT, files_edited TEXT,
            created_at_epoch INTEGER);
        INSERT INTO sdk_sessions VALUES (1, 'a', 'm-a', 'lantern', 'claude', '');
        INSERT INTO observations(memory_session_id, project, title, created_at_epoch) VALUES ('m-a', 'lantern', 'wick', 1);""")
    conn.close()
    assert titles("lantern") == {"wick"}
    found = claudemem.of_folders([r"C:\work\lantern"], [], {})
    assert [f["observations"] for f in found.values()] == [1]


def test_cleaning_up_the_old_folder_leaves_the_living_projects_notes(mem, monkeypatch):
    gone = r"C:\work\lantern"
    mem("a", "lantern", into="lighthouse", cwd=gone)        # all of it moved on
    mem("b", "lantern", cwd=gone, title="left behind")      # noted after the merge
    mem("d", "lantern", into="lighthouse", cwd=gone)
    mem("d", "lantern", cwd=gone, title="half and half")    # one session, both
    [found] = claudemem.of_folders([gone], [gone, r"C:\work\lighthouse"], {}).values()
    assert found["observations"] == 2 and found["summaries"] == 2
    assert {i["title"] for i in found["items"]} == {"left behind", "half and half"}
    assert found["merged"] == {"lighthouse": 4}
    assert found["whole"] == [("claude", "b")]              # never a session the new name has notes in
    assert sorted(kind for kind, _ in found["loose"]) == ["observation", "summary"]

    asked = []
    monkeypatch.setattr(claudemem, "worker", lambda: 1)
    monkeypatch.setattr(claudemem, "_ask", lambda method, port, path, *a, **k: (asked.append((method, path)), (200, ""))[1])
    assert claudemem.forget(found) == []
    assert ("DELETE", "/api/sessions/claude/b") in asked and len(asked) == 3
    assert not any(path.endswith(("/a", "/d")) for _, path in asked)
