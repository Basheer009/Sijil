"""The morning summary (4.0)."""

from datetime import datetime, timedelta

import pytest

from sijil import ai, morning
from sijil.db import Database

NOW = datetime(2027, 1, 4, 9, 0)                     # a Monday


def turn(db, project, at, prompt, body="Done.\nThe rest."):
    db._run("INSERT INTO responses(project_id, body, prompt, source_key, origin, char_count, occurred_at, created_at,"
            " updated_at) VALUES (?,?,?,?,'claude',?,?,0,0)",
            (project, body, prompt, f"claude:s:{at.timestamp()}:{prompt[:9]}", len(body), at.timestamp()))


@pytest.fixture
def db(sandbox):
    return Database()


def test_a_day_begins_at_five(db):
    assert morning.begins(NOW.timestamp()) == NOW.replace(hour=5)
    assert morning.begins(NOW.replace(hour=4, minute=59).timestamp()) == NOW.replace(hour=5) - timedelta(days=1)


def test_the_last_day_with_work_in_it(db):
    assert morning.last_day(db, NOW.timestamp()) == {}
    one, two = (db.create_project(n)["id"] for n in ("tidepool", "lantern"))
    friday = NOW - timedelta(days=3)
    turn(db, one, friday, "fix the chart")
    turn(db, one, friday.replace(hour=23, minute=50) + timedelta(hours=2), "still at it")    # past midnight
    turn(db, two, friday, "profile it")
    turn(db, two, NOW, "this morning's is today's")
    day = morning.last_day(db, NOW.timestamp())
    assert (day["today"], day["day"], day["turns"]) == ("2027-01-04", "2027-01-01", 3)
    assert [(p["name"], p["turns"]) for p in day["projects"]] == [("tidepool", 2), ("lantern", 1)]
    plan = " ".join(r["detail"] for r in db._all("EXPLAIN QUERY PLAN SELECT COUNT(*) FROM responses r"
                                                 " WHERE r.project_id = 1 AND r.occurred_at >= 1 AND r.occurred_at < 2"))
    assert "COVERING INDEX" in plan


def test_what_the_model_reads_is_short_however_long_the_day(db):
    one, two = (db.create_project(n)["id"] for n in ("tidepool", "lantern"))
    at = NOW - timedelta(days=1)
    for n in range(300):
        turn(db, one, at + timedelta(minutes=n), f"prompt {n} " + "x" * 280, "An answer. " * 300)
    turn(db, two, at, "the small one", "It works.")
    db.create_todo("Ship it", two)
    text = morning.text_for(db, morning.last_day(db, NOW.timestamp()), ["a question"])
    assert len(text) <= morning.MAX_CHARS
    for part in ("prompt 0 ", "prompt 299 ", "the small one", "It works.", "Ship it", "a question"):
        assert part in text


def test_home_has_it_only_when_switched_on_and_asks_a_model_once_a_day(client, monkeypatch):
    sent = []
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "_claude", lambda instruction, text, model: sent.append(text) or "You fixed\nthe chart.")
    db = Database()
    turn(db, db.create_project("tidepool")["id"], datetime.now() - timedelta(days=1), "fix the chart")
    home = lambda: client.get("/api/home").json()["morning"]  # noqa: E731
    assert home() is None and client.post("/api/morning", json={}).json()["morning"] is None
    client.patch("/api/settings", json={"morning_summary": "on"})
    now = home()
    assert now["turns"] == 1 and not now["ask"] and "span" not in now and "done_words" not in now
    client.post("/api/morning", json={})
    assert not sent                                              # AI is off: counted, not written
    client.patch("/api/settings", json={"ai_enabled": True})
    assert home()["ask"]
    for _ in range(2):
        now = client.post("/api/morning", json={}).json()["morning"]
    assert (now["said"], now["by"], now["ask"], len(sent)) == ("You fixed the chart.", "Claude · haiku", False, 1)
    assert client.get("/api/ai/log").json()["items"][0]["task"] == "morning"

    def refuse(*a):
        raise ai.AIProblem("Claude took too long.")
    monkeypatch.setattr(ai, "_claude", refuse)
    now = client.post("/api/morning", json={"again": True}).json()["morning"]
    assert (now["error"], now["said"], now["ask"]) == ("Claude took too long.", "", False)
