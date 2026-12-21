"""3.18: what Claude Code's file for a running session says, as Sijil reads it."""

from __future__ import annotations

import json
import os

from sijil import sessions


def _session_file(sandbox, sid: str, status: str, **more) -> None:
    folder = sandbox.claude / "sessions"
    folder.mkdir(exist_ok=True)
    # This test's own process stands in for Claude Code: it is surely running.
    data = {"pid": os.getpid(), "sessionId": sid, "cwd": str(sandbox.work), "status": status,
            "name": f"session {sid}", "nameSource": "auto", "statusUpdatedAt": 1_797_800_000_000, **more}
    (folder / f"{sid}.json").write_text(json.dumps(data), encoding="utf-8")


def test_a_permission_question_is_waiting_not_idle(sandbox):
    # Claude Code 2.1.353 writes this while a permission prompt is open
    # (seen 21 Dec in a hidden terminal): status "waiting", with what for.
    _session_file(sandbox, "a", "idle")
    _session_file(sandbox, "b", "waiting", waitingFor="permission prompt")
    _session_file(sandbox, "c", "busy")
    live = sessions.live_sessions()
    assert [x["session_id"] for x in live] == ["b", "c", "a"]   # the one asking first
    asks = live[0]
    assert asks["status"] == "waiting" and asks["waiting_for"] == "permission prompt"
    assert live[1]["waiting_for"] == "" and live[2]["waiting_for"] == ""


def test_a_waiting_for_left_over_on_a_busy_session_is_not_read(sandbox):
    _session_file(sandbox, "d", "busy", waitingFor="permission prompt")
    assert sessions.live_sessions()[0]["waiting_for"] == ""


def test_home_says_where_to_pick_up(client, sandbox):
    from datetime import datetime, timezone

    from fakeclaude import answer, write_session

    folder = sandbox.work / "lantern"
    folder.mkdir()
    write_session(sandbox.claude, folder, [
        ("[Image #1] Why does the lamp flicker?", answer("the lamp")),
        ("Fix the wick next", answer("the wick")),
    ], session_id="11111111-2222-3333-4444-555555555555", start=datetime.now(timezone.utc))
    client.post("/api/sessions/sync", json={})
    pid = client.get("/api/projects").json()[0]["id"]
    client.post("/api/todos", json={"project_id": pid, "text": "Buy oil"})

    home = client.get("/api/home").json()
    [pick] = home["pickup"]
    assert pick["name"] == "lantern" and pick["prompt"] == "Fix the wick next"
    assert pick["session_id"] == "11111111-2222-3333-4444-555555555555"
    assert pick["todos_open"] == 1
    assert pick["uncommitted"] is None          # not a git repository
    assert home["todos"]["total"] == 1 and home["todos"]["items"][0]["text"] == "Buy oil"
