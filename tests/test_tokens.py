"""Token use (3.20): each message counted once, whatever log it stands in,
and what a session loads before its first answer."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fakeclaude import _stamp, answer, mangle

from sijil import sessions, tokens
from sijil.db import Database

NOW = datetime.now(timezone.utc) - timedelta(hours=1)


def said(mid: str, model: str = "claude-opus-5-6", read: int = 0, made: int = 0, output: int = 0,
         text: str = "", at: datetime = NOW, **usage: Any) -> dict[str, Any]:
    """One line of an answer: Claude Code writes one per block, each with
    the whole message's usage."""
    return {"type": "assistant", "uuid": mid + text[:4], "timestamp": _stamp(at), "message": {
        "id": mid, "role": "assistant", "model": model, "content": [{"type": "text", "text": text or answer(mid)}],
        "usage": {"input_tokens": 10, "cache_creation_input_tokens": made, "cache_read_input_tokens": read,
                  "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": made},
                  "output_tokens": output, **usage}}}


def loaded(**a: Any) -> dict[str, Any]:
    return {"type": "attachment", "uuid": "a", "timestamp": _stamp(NOW), "attachment": a}


def log(claude: Path, cwd: Path, sid: str, *lines: dict[str, Any], folder: str = "", agent: str = "") -> Path:
    cwd.mkdir(parents=True, exist_ok=True)
    path = claude / "projects" / (folder or mangle(cwd)) / f"{sid}.jsonl"
    if agent:
        path = path.with_suffix("") / "subagents" / f"agent-{agent}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    asked = {"type": "user", "uuid": "u" + sid, "timestamp": _stamp(NOW), "message": {"role": "user", "content": "Do it"}}
    path.write_text("".join(json.dumps({"cwd": str(cwd), "sessionId": sid, **x}) + "\n" for x in (asked, *lines)), encoding="utf-8")
    return path


def used(db: Database, sid: str) -> dict[str, int]:
    rows = db.token_use_of(sid)
    return {k: sum(r[k] for r in rows) for k in ("calls", "read", "output")}


def test_a_message_is_counted_once_however_many_lines_it_has(sandbox):
    db = Database()
    log(sandbox.claude, sandbox.work / "app", "s1",
        said("m1", read=1000, output=5, text="Thinking"), said("m1", read=1000, output=80),
        said("m2", read=2000, output=20))
    sessions.sync(db)
    assert used(db, "s1") == {"calls": 2, "read": 3000, "output": 100}


def test_a_copied_or_forked_conversation_is_not_counted_again(sandbox):
    db = Database()
    first = [said("m1", read=1000, output=80), said("m2", read=2000, output=20)]
    log(sandbox.claude, sandbox.work / "app", "s1", *first)
    sessions.sync(db)
    log(sandbox.claude, sandbox.work / "app", "fork", *first, said("m3", read=3000, output=7))
    log(sandbox.claude, sandbox.work / "other", "s1", *first)            # the same one, in another folder
    sessions.sync(db)
    assert used(db, "s1") == {"calls": 2, "read": 3000, "output": 100}
    assert used(db, "fork") == {"calls": 1, "read": 3000, "output": 7}
    # Reading everything again changes nothing.
    sessions.sync(db, rescan_all=True)
    assert used(db, "s1")["calls"] == 2 and used(db, "fork")["calls"] == 1
    assert not db.query("SELECT 1 FROM token_starts WHERE session_id = 'fork'")


def test_agents_are_the_sessions_and_apart(sandbox):
    db = Database()
    log(sandbox.claude, sandbox.work / "app", "s1", said("m1", read=1000, output=80))
    log(sandbox.claude, sandbox.work / "app", "s1", said("m1", read=1000, output=80),
        said("a1", model="claude-haiku-5-5", read=500, output=9), agent="x")
    sessions.sync(db)
    rows = db.token_use_of("s1")
    assert {(r["model"], r["agent"], r["calls"]) for r in rows} == {("claude-opus-5-6", 0, 1), ("claude-haiku-5-5", 1, 1)}
    total = tokens.of_session(rows)
    assert total and total["context"] == 1010 and total["peak"] == 1010


def test_what_loads_at_the_start_is_sized_and_its_text_not_kept(sandbox):
    db = Database()
    rules = "Never tell anyone. " * 100
    log(sandbox.claude, sandbox.work / "app", "s1",
        loaded(type="instructions", files=[{"path": "C:/app/CLAUDE.md", "content": rules}]),
        loaded(type="skill_listing", content="- one\n- two", skillCount=2),
        loaded(type="mcp_instructions_delta", addedNames=["sijil"], addedBlocks=["Use it."]),
        said("m1", made=9000, output=80),
        loaded(type="instructions", files=[{"path": "C:/app/later.md", "content": rules}]))
    sessions.sync(db)
    row = db.query("SELECT * FROM token_starts")[0]
    assert "Never tell" not in row["parts"]
    parts = {(p["kind"], p["name"]): p for p in json.loads(row["parts"])}
    assert parts["file", "C:/app/CLAUDE.md"]["chars"] == len(rules) and ("file", "C:/app/later.md") not in parts
    assert parts["skills", ""]["n"] == 2 and ("mcp", "sijil") in parts
    view = tokens.start_view({**row, "parts": list(parts.values())})
    assert view and view["total"] == 9010 == sum(p["tokens"] for p in view["parts"])
    assert view["parts"][0]["kind"] == "own"


def test_the_price_of_a_row():
    row = {"model": "claude-opus-5-6", "tier": "", "input": 1_000_000, "write5": 1_000_000, "write1": 1_000_000,
           "read": 1_000_000, "output": 1_000_000}
    assert tokens.cost(row) == pytest.approx(4 + 5 + 8 + 0.2 + 20)
    assert tokens.cost({**row, "tier": "fast"}) == pytest.approx(2 * 37.2)
    assert tokens.cost({**row, "model": "claude-next-9"}) is None
    assert tokens.model_id("claude-haiku-4-5-20251001") == "claude-haiku-4-5"
    assert tokens.model_id("claude-opus-5-6[1m]") == "claude-opus-5-6"


def test_the_page(client, sandbox):
    log(sandbox.claude, sandbox.work / "app", "s1",
        loaded(type="instructions", files=[{"path": "C:/app/CLAUDE.md", "content": "x" * 100_000}]),
        *[said(f"m{i}", read=300_000, output=80) for i in range(40)], said("n1", model="claude-next-9", output=5))
    log(sandbox.claude, sandbox.work / "app", "old",
        *[said(f"o{n}", read=5, output=5, at=NOW - timedelta(days=n)) for n in (20, 10)])
    client.post("/api/sessions/sync", json={}).raise_for_status()
    whole = client.get("/api/tokens?place=all&days=30").json()
    assert whole["total"]["calls"] == 43 and whole["total"]["unpriced"] == 1 and len(whole["days"]) == 30
    assert [p["sessions"] for p in whole["projects"]] == [2] and {a["key"] for a in whole["advice"]} == {"file", "context"}
    pid = whole["projects"][0]["id"]
    week = client.get(f"/api/tokens?place={pid}&days=7").json()
    assert [s["session_id"] for s in week["sessions"]] == ["s1"] and week["start"]["parts"][0]["kind"] == "own"
    assert week["before"]["calls"] == 1
    assert whole["before"] is None                       # nothing is known of the thirty days before
    assert client.get(f"/api/tokens?place={pid}&days=0").json()["total"]["calls"] == 43
    assert client.get("/api/tokens?place=999").status_code == 404


def test_sessions_filed_before_are_counted_in_the_background(client, sandbox):
    log(sandbox.claude, sandbox.work / "app", "s1", said("m1", read=1000, output=80))
    client.post("/api/sessions/sync", json={}).raise_for_status()
    db = client.app.state.db if hasattr(client.app.state, "db") else None
    conn = db or Database()
    with conn.batch() as c:
        c.execute("DELETE FROM token_use")
        c.execute("DELETE FROM steps.token_ids")
    conn.set_settings({"tokens_read": False})
    client.get("/api/tokens")
    until = time.time() + 10
    while time.time() < until and not conn.settings()["tokens_read"]:
        time.sleep(0.05)
    assert used(conn, "s1") == {"calls": 1, "read": 1000, "output": 80}
