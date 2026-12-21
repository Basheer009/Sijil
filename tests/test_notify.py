"""3.18: which changes in Claude Code's session files become notifications."""

from __future__ import annotations

from sijil.notify import Watcher


def s(status: str, at: float, sid: str = "a", **more):
    return {"session_id": sid, "status": status, "updated_at": at, "pid": 7,
            "name": "fix the lamp", "project_name": "lantern", "project_id": 3, **more}


def test_a_permission_question_is_told_once():
    w = Watcher()
    assert w.tick([s("idle", 100)]) == []
    assert w.tick([s("busy", 110)]) == []
    [asks] = w.tick([s("waiting", 130, waiting_for="permission prompt")])
    assert asks.kind == "asks" and "permission prompt" in asks.text and "lantern" in asks.title
    assert w.tick([s("waiting", 130, waiting_for="permission prompt")]) == []      # the same question
    assert w.tick([s("busy", 150)]) == []
    [again] = w.tick([s("waiting", 170, waiting_for="permission prompt")])       # a new one
    assert again.kind == "asks"


def test_a_long_turn_finishing_is_told_a_short_one_not():
    w = Watcher()
    w.tick([s("idle", 0)])
    w.tick([s("busy", 10)])
    assert w.tick([s("idle", 40)]) == []                 # 30 s: not worth a word
    w.tick([s("busy", 100)])
    w.tick([s("waiting", 130)])                          # asked on the way
    w.tick([s("busy", 200)])
    notices = w.tick([s("idle", 260)])
    assert [n.kind for n in notices] == ["done"] and "2 minutes" in notices[0].text


def test_nothing_while_its_terminal_is_in_front():
    w = Watcher()
    w.tick([s("busy", 0)])
    assert w.tick([s("waiting", 5)], in_front=lambda pid: pid == 7) == []
    w.tick([s("busy", 10)], in_front=lambda pid: True)
    assert w.tick([s("idle", 300)], in_front=lambda pid: True) == []


def test_a_start_learns_quietly_but_a_waiting_session_is_told():
    w = Watcher()
    notices = w.tick([s("busy", 0, "a"), s("idle", 0, "b"), s("waiting", 0, "c")])
    assert [n.session_id for n in notices] == ["c"]


def test_a_session_that_ends_is_forgotten():
    w = Watcher()
    w.tick([s("busy", 0)])
    w.tick([])
    assert w.seen == {}


def test_the_server_tells_the_shell_when_a_session_waits(sandbox, monkeypatch):
    import json
    import os
    import time

    from fastapi.testclient import TestClient

    from sijil import notify
    from sijil.server import create_app

    # The test runs under the terminal that is in front, and that is quiet on
    # purpose - as it would be for the user looking at the session.
    monkeypatch.setattr(notify, "in_front", lambda pid: False)
    got = []
    folder = sandbox.claude / "sessions"
    folder.mkdir()

    def write(status: str, at: int, **more) -> None:
        (folder / "1.json").write_text(json.dumps({
            "pid": os.getpid(), "sessionId": "s1", "cwd": str(sandbox.work), "status": status,
            "name": "lamp", "statusUpdatedAt": at, **more}), encoding="utf-8")

    write("busy", 1_000)
    with TestClient(create_app(notify=got.append)):
        time.sleep(3.6)                      # the first look: a busy session, nothing to say
        write("waiting", 2_000, waitingFor="permission prompt")
        for _ in range(40):
            if got:
                break
            time.sleep(0.25)
    assert [n.kind for n in got] == ["asks"] and "permission prompt" in got[0].text


def test_a_reminder_is_due_once_and_on_home(client, sandbox):
    import time

    from sijil import db as sijil_db

    todo = client.post("/api/todos", json={"text": "Call the lamp maker"}).json()
    soon = time.time() + 3600
    saved = client.patch(f"/api/todos/{todo['id']}", json={"remind_at": soon}).json()
    assert saved["remind_at"] == soon and saved["reminded_at"] == 0
    home = client.get("/api/home").json()["todos"]
    assert home["due"] == [] and home["items"][0]["remind_at"] == soon

    past = time.time() - 5
    client.patch(f"/api/todos/{todo['id']}", json={"remind_at": past})
    home = client.get("/api/home").json()["todos"]
    assert [t["id"] for t in home["due"]] == [todo["id"]] and home["items"] == []

    database = sijil_db.Database()
    [due] = database.due_reminders(time.time())
    database.mark_reminded(due["id"], time.time())
    assert database.due_reminders(time.time()) == []          # told once
    # Still due on Home until done or cleared.
    assert client.get("/api/home").json()["todos"]["due"]
    client.patch(f"/api/todos/{todo['id']}", json={"done": 1})
    assert client.get("/api/home").json()["todos"]["due"] == []
