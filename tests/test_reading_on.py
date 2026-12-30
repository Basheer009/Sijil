"""3.20.1: a sync reads what was added to a log and writes what changed. Whatever
the way a log grew, the notebook must hold what one full read of it gives."""

from __future__ import annotations

import json
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fakeclaude import _stamp, answer, mangle

from sijil import sessions
from sijil.db import Database

SID = "5e551011-0000-4000-8000-000000000001"


class Talk:
    """A session's log, a record at a time, in the shapes Claude Code writes."""

    def __init__(self, cwd: Path) -> None:
        self.cwd, self.n, self.lines = str(cwd), 0, []
        self.at = datetime.now(timezone.utc) - timedelta(minutes=50)

    def add(self, kind: str, **more: Any) -> None:
        self.n += 1
        self.at += timedelta(seconds=5)
        self.lines.append((json.dumps({"type": kind, "cwd": self.cwd, "sessionId": SID, "uuid": f"u{self.n}",
                                       "timestamp": _stamp(self.at), **more}, ensure_ascii=False) + "\n").encode())

    def ask(self, text: str) -> None:
        self.add("user", message={"role": "user", "content": text})

    def say(self, *blocks: Any) -> None:
        content = [{"type": "text", "text": b} if isinstance(b, str) else b for b in blocks]
        self.add("assistant", message={
            "id": f"m{self.n}", "role": "assistant", "model": "claude-opus-5-6", "content": content,
            "usage": {"input_tokens": 3, "cache_read_input_tokens": 1000 + self.n, "output_tokens": 40}})

    def run(self, line: str, output: str) -> None:
        tool = f"t{self.n}"
        self.say({"type": "tool_use", "id": tool, "name": "Bash", "input": {"command": line, "description": "Run it"}})
        self.add("user", toolUseResult={"stdout": output, "stderr": ""},
                 message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool, "content": output}]})

    def launch(self, tool: str) -> None:
        self.say({"type": "tool_use", "id": tool, "name": "Agent",
                  "input": {"prompt": "Look into the wick", "description": "The wick", "run_in_background": True}})
        self.add("user", toolUseResult={"status": "async_launched", "agentId": "a1"},
                 message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool, "content": "ok"}]})

    def reported(self, tool: str, report: str) -> None:
        self.add("queue-operation", content=f"<task-notification><tool-use-id>{tool}</tool-use-id>"
                                            f"<status>completed</status><summary>Agent done</summary>"
                                            f"<result>{report}</result></task-notification>")


def story(cwd: Path) -> Talk:
    talk = Talk(cwd)
    talk.ask("Why does the lamp flicker? - لماذا يرمش المصباح")
    talk.say("Let me look.")
    talk.run("npm run lamp", "lit\n" * 40)
    talk.launch("agent-1")
    talk.say(answer("the lamp"))
    for i in range(6):
        talk.ask(f"And part {i}?")
        talk.run(f"npm test -- part{i}", f"ok {i}")
        talk.say(answer(f"part {i}"))
        talk.say(answer(f"more of part {i}"))
        if i == 3:
            # Turns after the one that launched it.
            talk.reported("agent-1", "The wick is short.")
    return talk


def held(db: Database) -> dict[str, Any]:
    """All a sync keeps, without the ids and dates of the keeping."""
    return {
        "turns": db.query("SELECT source_key, body, prompt, char_count, occurred_at, model, commands, agents, messages"
                          " FROM responses ORDER BY source_key"),
        "steps": db.query("SELECT r.source_key, s.ord, s.kind, s.tool, s.title, s.body, s.background, s.status, s.report,"
                          " s.output, s.failed, s.at, s.cmd FROM steps.response_steps s JOIN responses r"
                          " ON r.id = s.response_id ORDER BY r.source_key, s.ord"),
        "tokens": db.query("SELECT * FROM token_use ORDER BY session_id, day, model, tier, agent"),
        "starts": db.query("SELECT * FROM token_starts"),
        "session": db.query("SELECT session_id, title, model, models, branch, started_at, ended_at FROM claude_sessions"),
    }


def read_whole(sandbox) -> dict[str, Any]:
    """What a notebook that never saw the log before makes of it."""
    db = Database(sandbox.data / "fresh.db")
    sessions._open_logs.clear()
    sessions.sync(db)
    out = held(db)
    db.close()
    for f in sandbox.data.glob("fresh*"):
        f.unlink()
    return out


@pytest.fixture
def log(sandbox) -> Path:
    folder = sandbox.work / "lantern"
    folder.mkdir()
    path = sandbox.claude / "projects" / mangle(folder) / f"{SID}.jsonl"
    path.parent.mkdir(parents=True)
    return path


@pytest.mark.parametrize("seed", range(4))
def test_a_log_that_grows_gives_what_one_full_read_gives(sandbox, log, seed):
    raw = b"".join(story(sandbox.work / "lantern").lines)
    cuts = sorted(random.Random(seed).sample(range(1, len(raw)), 12))      # in the middle of lines and letters
    db = Database()
    for a, b in zip([0, *cuts], [*cuts, len(raw)]):
        with log.open("ab") as fh:
            fh.write(raw[a:b])
        sessions.sync(db)
    grown = held(db)
    assert len(grown["turns"]) == 7 and len(grown["steps"]) == 8
    assert [s["report"] for s in grown["steps"] if s["kind"] == "agent"] == ["The wick is short."]
    assert grown == read_whole(sandbox)
    # And reading it all again changes nothing.
    sessions.sync(db, rescan_all=True)
    assert held(db) == grown


def test_only_what_was_added_is_read(sandbox, log):
    talk = story(sandbox.work / "lantern")
    log.write_bytes(b"".join(talk.lines))
    fed: list[int] = []
    db = Database()
    sessions.sync(db)
    reader = sessions._open_logs[str(log)][1]
    feed = reader.feed
    reader.feed = lambda line: (fed.append(len(line)), feed(line))[1]
    talk.lines.clear()
    talk.ask("One more?")
    talk.say(answer("one more"))
    with log.open("ab") as fh:
        fh.write(b"".join(talk.lines))
    assert sessions.sync(db)["created"] == 1
    assert fed == [len(x) for x in talk.lines]


def test_a_half_written_last_line_waits(sandbox, log):
    talk = Talk(sandbox.work / "lantern")
    talk.ask("Why?")
    talk.say(answer("the first"))
    talk.ask("And then?")
    talk.say(answer("the second"))
    whole = b"".join(talk.lines)
    db = Database()
    log.write_bytes(whole[:-30])
    assert sessions.sync(db)["created"] == 1
    log.write_bytes(whole[:-1])                    # all of it but the line's end: it is said
    assert sessions.sync(db)["created"] == 1
    log.write_bytes(whole)
    sessions.sync(db)
    assert held(db) == read_whole(sandbox)


def test_a_log_cut_short_or_written_over_is_read_from_its_start(sandbox, log):
    talk = story(sandbox.work / "lantern")
    log.write_bytes(b"".join(talk.lines))
    db = Database()
    sessions.sync(db)
    other = Talk(sandbox.work / "lantern")
    other.n = 500
    other.ask("Something else")
    other.say(answer("something else"))
    log.write_bytes(b"".join(other.lines))         # shorter
    assert sessions.sync(db)["created"] == 1
    for i in range(80):                            # longer than ever, and not what was read
        other.say(answer(f"line {i}"))
    log.write_bytes(b"".join(x.replace(b'"u', b'"w') for x in other.lines))
    assert sessions.sync(db)["created"] == 1
    assert len(db.query("SELECT id FROM responses")) == 9


def test_a_sync_with_nothing_new_to_say_writes_no_turn(sandbox, log):
    talk = story(sandbox.work / "lantern")
    log.write_bytes(b"".join(talk.lines))
    db = Database()
    sessions.sync(db)
    ids = db.query("SELECT id, response_id, ord FROM steps.response_steps ORDER BY id")
    written: list[str] = []
    db._conn.set_trace_callback(lambda sql: written.append(sql) if any(
        t in sql for t in ("response_steps", "UPDATE responses", "INTO token_use", "INTO response_fts")) and not
        sql.lstrip().upper().startswith("SELECT") else None)
    talk.lines.clear()
    talk.add("system", content="nothing of note")
    with log.open("ab") as fh:
        fh.write(b"".join(talk.lines))
    sessions.sync(db)
    assert written == []
    # The same after a restart, when nothing is remembered.
    db.forget_written()
    sessions._open_logs.clear()
    sessions.sync(db, rescan_all=True)
    db._conn.set_trace_callback(None)
    assert written == []
    assert db.query("SELECT id, response_id, ord FROM steps.response_steps ORDER BY id") == ids


def test_one_more_step_writes_one_step(sandbox, log):
    talk = Talk(sandbox.work / "lantern")
    talk.ask("Do it all")
    talk.say(answer("all of it"))
    for i in range(5):
        talk.run(f"npm run part{i}", "ok")
    log.write_bytes(b"".join(talk.lines))
    db = Database()
    sessions.sync(db)
    before = db.query("SELECT id FROM steps.response_steps ORDER BY ord")
    talk.lines.clear()
    talk.run("npm run last", "ok")
    with log.open("ab") as fh:
        fh.write(b"".join(talk.lines))
    sessions.sync(db)
    after = db.query("SELECT id, body FROM steps.response_steps ORDER BY ord")
    assert [r["id"] for r in after[:5]] == [r["id"] for r in before]
    assert after[5]["body"] == "npm run last"
    assert db.query("SELECT commands FROM responses")[0]["commands"] == 6


def test_search_finds_a_turn_whose_text_grew(sandbox, log):
    talk = Talk(sandbox.work / "lantern")
    talk.ask("Tell me")
    talk.say(answer("the lamp"))
    log.write_bytes(b"".join(talk.lines))
    db = Database()
    sessions.sync(db)
    assert db.responses(query="quicksilver")["total"] == 0
    talk.lines.clear()
    talk.say(answer("quicksilver"))
    with log.open("ab") as fh:
        fh.write(b"".join(talk.lines))
    assert sessions.sync(db)["updated"] == 1
    found = db.responses(query="quicksilver")
    assert found["total"] == 1 and found["matched"] == "words"
    assert db.responses(query="lamp")["total"] == 1


def test_what_was_deleted_or_emptied_here_is_not_taken_as_written(sandbox, log):
    talk = story(sandbox.work / "lantern")
    log.write_bytes(b"".join(talk.lines))
    db = Database()
    sessions.sync(db)
    steps = held(db)["steps"]
    # Emptied in Settings: a session that goes on brings its steps back.
    db.clear_steps(output_only=False)
    talk.lines.clear()
    talk.say("Hm.")
    with log.open("ab") as fh:
        fh.write(b"".join(talk.lines))
    sessions.sync(db)
    assert held(db)["steps"] == steps
    # Deleted: gone, until the deletions are forgotten.
    first = db.query("SELECT id FROM responses ORDER BY occurred_at LIMIT 1")[0]["id"]
    db.delete_responses([first])
    sessions.sync(db, rescan_all=True)
    assert len(held(db)["turns"]) == 6
    db.forget_tombstones()
    sessions.sync(db, rescan_all=True)
    assert len(held(db)["turns"]) == 7 and held(db)["steps"] == steps


def test_a_sync_that_failed_is_done_again(sandbox, log, monkeypatch):
    log.write_bytes(b"".join(story(sandbox.work / "lantern").lines))
    db = Database()
    real = Database.set_response_steps
    calls = []

    def fails(self, conn, rid, *rest):
        calls.append(rid)
        if len(calls) == 4:
            raise sqlite3.OperationalError("disk I/O error")
        return real(self, conn, rid, *rest)

    monkeypatch.setattr(Database, "set_response_steps", fails)
    with pytest.raises(sqlite3.OperationalError):
        sessions.sync(db)
    assert db.query("SELECT id FROM responses") == []
    sessions.sync(db)
    assert held(db) == read_whole(sandbox)


def test_output_can_be_left_out_and_come_back(sandbox, log):
    talk = story(sandbox.work / "lantern")
    log.write_bytes(b"".join(talk.lines))
    db = Database()
    db.set_settings({"keep_command_output": False})
    sessions.sync(db)
    assert {s["output"] for s in held(db)["steps"]} == {""}
    db.set_settings({"keep_command_output": True})
    talk.lines.clear()
    talk.add("system", content="tick")
    with log.open("ab") as fh:
        fh.write(b"".join(talk.lines))
    sessions.sync(db)
    assert held(db) == read_whole(sandbox)


def test_an_agent_still_at_work_is_read_on(sandbox, log):
    talk = Talk(sandbox.work / "lantern")
    talk.ask("Go")
    talk.say(answer("going"))
    log.write_bytes(b"".join(talk.lines))
    agent = log.with_suffix("") / "subagents" / "agent-a1.jsonl"
    agent.parent.mkdir(parents=True)
    side = Talk(sandbox.work / "lantern")
    side.n = 900
    db = Database()
    for i in range(4):
        side.lines.clear()
        side.say(f"step {i}")
        with agent.open("ab") as fh:
            fh.write(b"".join(side.lines))
        talk.lines.clear()
        talk.add("system", content="tick")
        with log.open("ab") as fh:
            fh.write(b"".join(talk.lines))
        sessions.sync(db)
    assert sum(r["calls"] for r in db.token_use_of(SID) if r["agent"]) == 4
    assert held(db)["tokens"] == read_whole(sandbox)["tokens"]


def test_an_old_notebook_gets_the_narrow_trigger(sandbox):
    db = Database()
    db._conn.executescript(
        "DROP TRIGGER note_fts_au; CREATE TRIGGER note_fts_au AFTER UPDATE ON notes BEGIN"
        " INSERT INTO note_fts(note_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);"
        " INSERT INTO note_fts(rowid, title, body) VALUES (new.id, new.title, new.body); END;")
    db.close()
    db = Database()
    for name in ("note_fts_au", "response_fts_au"):
        assert "UPDATE OF" in db.query("SELECT sql FROM sqlite_master WHERE name = ?", (name,))[0]["sql"]
    note = db.create_note(None, title="Lamp", body="oil")
    db.update_note(note["id"], body="paraffin")
    assert [r["rowid"] for r in db.query("SELECT rowid FROM note_fts WHERE note_fts MATCH 'paraffin'")] == [note["id"]]
    assert not db.query("SELECT rowid FROM note_fts WHERE note_fts MATCH 'oil'")


def test_what_is_only_counted_never_reads_the_text(sandbox):
    """The plans behind the numbers the page asks for after every sync."""
    db = Database()
    plans = {
        "SELECT COUNT(*) FROM responses": (),
        "SELECT r.model, COUNT(*), SUM(r.occurred_at >= 1), MAX(r.occurred_at) FROM responses r WHERE r.model != ''"
        " GROUP BY r.model": (),
        "SELECT s.id, s.cmd, s.title, s.failed, s.at FROM steps.response_steps s WHERE s.kind = 'command'": (),
        "SELECT MAX(n.updated_at) FROM notes n WHERE n.folder_id = 1": (),
    }
    for sql, args in plans.items():
        plan = " ".join(r["detail"] for r in db.query("EXPLAIN QUERY PLAN " + sql, args))
        assert "COVERING INDEX" in plan, (sql, plan)
