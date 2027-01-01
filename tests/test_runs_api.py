"""4.0: giving a todo to Claude, through the API, with a stand-in `claude`."""

import time

import pytest
from fakeclaude import answer as words
from fakeclaude import mangle, write_session
from test_runs import repository

from sijil import notify, runs, runsapi


@pytest.fixture
def given(client, claude, sandbox, monkeypatch):
    """A project with a folder, a todo in it, and a watch that looks when told."""
    monkeypatch.setattr(runsapi.Keeper, "wake", lambda self: KEEPERS.append(self))
    KEEPERS.clear()
    repo = repository(sandbox.work / "calc")
    write_session(sandbox.claude, repo, [("one", words("one"))])
    client.post("/api/sessions/sync", json={})                   # only a sync makes a project
    project = client.get("/api/projects").json()[0]
    todo = client.post("/api/todos", json={"text": "Is add right?", "project_id": project["id"]}).json()
    return repo, project, todo


KEEPERS: list[runsapi.Keeper] = []


def give(client, todo, **more):
    plan = client.get(f"/api/todos/{todo['id']}/give").json()
    return client.post(f"/api/todos/{todo['id']}/give", json={"text": plan["words"]["look"], **more})


def test_a_todo_is_given_and_answered(client, claude, given):
    repo, _, todo = given
    plan = client.get(f"/api/todos/{todo['id']}/give").json()
    assert (plan["folder"], plan["cannot"], plan["cannot_change"]) == (str(repo), "", "")
    assert not claude.calls()                                    # looking at the sheet runs nothing
    claude.says(state="working")
    run = give(client, todo, model="haiku").json()["run"]
    call = claude.calls("--bg")[0]
    assert call["cwd"] == str(repo) and "Is add right?" in call["stdin"] and call["args"][-1] == "haiku"
    assert run["state"] == "working" and run["session_id"].startswith(run["job_id"])
    again = give(client, todo)
    assert again.status_code == 400 and "already" in again.json()["detail"]

    heard, shown = [], []
    keeper = KEEPERS[-1]
    keeper.told, keeper.notify = heard.append, shown.append
    client.patch("/api/settings", json={"notify": True})
    claude.now(run["job_id"], state="blocked", status="waiting", waitingFor="permission prompt")
    keeper.seen.clear()
    assert keeper.look()
    assert client.get("/api/todos", params={"scope": "all"}).json()["items"][0]["run"]["state"] == "asks"
    assert heard[-1]["action"] == "asks" and shown[-1].title == "Claude needs you - calc"

    claude.now(run["job_id"], state="done", status="idle")
    keeper.seen.clear()
    assert keeper.look()                                         # ended, and its words not there yet
    with open(_log(repo, run), "a", encoding="utf-8") as out:
        out.write('{"type":"assistant","uuid":"u9","timestamp":"2099-01-01T00:00:00.000Z",'
                  '"message":{"role":"assistant","content":[{"type":"text","text":"No: it subtracts."}]}}\n')
    assert not keeper.look()
    row = client.get("/api/todos", params={"scope": "all"}).json()["items"][0]["run"]
    assert (row["state"], row["said"], row["waits"]) == ("answered", "No: it subtracts.", "")
    assert (shown[-1].kind, shown[-1].text, shown[-1].todo_id) == ("run", "Is add right?", todo["id"])
    assert len(heard) == 2 and len(shown) == 2


def test_what_a_todo_links_to_is_in_the_words(client, claude, given):
    _, project, _ = given
    note = client.post("/api/notes", json={"project_id": project["id"], "title": "Rules", "body": "Round up."}).json()
    turn = client.get("/api/responses", params={"project_id": project["id"]}).json()["items"][0]
    todo = client.post("/api/todos", json={"text": "Fix it", "project_id": project["id"], "links": [
        {"kind": "note", "id": note["id"]}, {"kind": "response", "id": turn["id"]}]}).json()
    plan = client.get(f"/api/todos/{todo['id']}/give").json()
    for text in plan["words"].values():
        for part in ("Fix it", "Rules:\n\nRound up.", "Asked: one", words("one").strip()):
            assert part in text


def _log(repo, run):
    from sijil import sessions
    return sessions.projects_dir() / mangle(repo) / f"{run['session_id']}.jsonl"


def answered(client, todo, **more):
    give(client, todo, **more)
    KEEPERS[-1].look()
    return client.get("/api/todos", params={"scope": "all"}).json()["items"][0]


def test_going_on_keeps_the_session_and_done_puts_it_away(client, claude, given):
    _, _, todo = given
    first = answered(client, todo)["run"]
    assert first["said"] == "Pear."
    claude.says(text="Fig.")
    time.sleep(1.1)
    run = client.post(f"/api/todos/{todo['id']}/run/go-on", json={"text": "and then?"}).json()["run"]
    assert (run["id"], run["state"], run["said"], run["sent"]) == (first["id"], "working", "", "and then?")
    KEEPERS[-1].look()
    row = client.patch(f"/api/todos/{todo['id']}", json={"done": 1}).json()
    assert row["done"] and row["run"]["said"] == "Fig."          # the answer stays with the todo
    until(lambda: claude.calls("rm"))


def until(what, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return
        time.sleep(0.1)
    raise AssertionError("it never came")


def test_changing_files_happens_in_a_copy_and_throwing_it_away_takes_it_along(client, claude, given):
    repo, _, todo = given
    claude.says(text="Fixed.", edit="calc.py")
    row = answered(client, todo, mode="change")
    run = row["run"]
    tree = repo / ".claude" / "worktrees" / f"todo-{todo['id']}"
    assert run["worktree"] == str(tree) and [c["path"] for c in run["changes"]] == ["calc.py"]
    assert "a - b" in (repo / "calc.py").read_text(encoding="utf-8")
    assert client.post(f"/api/todos/{todo['id']}/run/drop").json()["run"] is None
    assert not tree.exists()
    assert client.post(f"/api/todos/{todo['id']}/run/drop").status_code == 404


def test_stop_and_note(client, claude, given):
    _, project, todo = given
    claude.says(state="working")
    give(client, todo)
    assert client.post(f"/api/todos/{todo['id']}/run/go-on", json={"text": "x"}).status_code == 400
    run = client.post(f"/api/todos/{todo['id']}/run/stop").json()["run"]
    assert run["state"] == "stopped" and not KEEPERS[-1].look()
    assert client.post(f"/api/todos/{todo['id']}/run/note").status_code == 400
    claude.says(text="A long story.")
    assert answered(client, todo)["run"]["said"] == "A long story."
    note = client.post(f"/api/todos/{todo['id']}/run/note").json()
    assert (note["title"], note["body"], note["author"], note["project_id"]) == (
        "Is add right?", "A long story.", "claude", project["id"])


def test_three_at_once_and_a_folder_nobody_trusted(client, claude, given):
    _, project, todo = given
    (claude.here / "untrusted").touch()
    answer = give(client, todo)
    assert answer.status_code == 409 and "trusting the folder" in answer.json()["detail"]
    (claude.here / "untrusted").unlink()
    claude.says(state="working")
    more = [client.post("/api/todos", json={"text": f"t{n}", "project_id": project["id"]}).json() for n in range(3)]
    assert [give(client, t).status_code for t in [todo, *more]] == [200, 200, 200, 400]


def test_an_answer_that_ends_with_a_question_is_an_answer(client, claude, given):
    """Claude Code calls it `blocked`. It stood at *needs you* without a word,
    for good, and took one of the three places."""
    _, _, todo = given
    claude.says(text="Ints or floats?", read="calc.py")
    run = give(client, todo).json()["run"]
    claude.now(run["job_id"], state="blocked", status="idle")
    assert not KEEPERS[-1].look()
    row = client.get("/api/todos", params={"scope": "all"}).json()["items"][0]["run"]
    assert (row["state"], row["said"]) == ("answered", "Ints or floats?")
    # One with a call that waits for leave is not over, whatever it said before.
    claude.says(text="", call="npm test")
    run = give(client, todo).json()["run"]
    claude.now(run["job_id"], state="blocked", status="idle")
    assert KEEPERS[-1].look()
    row = client.get("/api/todos", params={"scope": "all"}).json()["items"][0]["run"]
    assert (row["state"], row["waits"]) == ("asks", "Bash: npm test")


def run_now(client):
    return client.get("/api/todos", params={"scope": "all"}).json()["items"][0]["run"]


def say_more(repo, run, text, **extra):
    import json
    with open(_log(repo, run), "a", encoding="utf-8") as out:
        out.write(json.dumps({"type": "assistant", "uuid": str(time.time()), **extra,
                              "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".999Z",
                              "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}) + "\n")


def test_the_question_itself_is_shown_however_short(client, claude, given):
    repo, _, todo = given
    claude.says(text="I will read calc.py and its tests first, to see how add is used and what calls it. " * 3)
    run = give(client, todo).json()["run"]
    say_more(repo, run, "Ints or floats?")
    claude.now(run["job_id"], state="blocked", status="idle")
    KEEPERS[-1].look()
    assert run_now(client)["said"].endswith("calls it.\n\nInts or floats?")


def test_a_call_from_before_it_was_stopped_is_not_waited_for(client, claude, given):
    _, _, todo = given
    claude.says(text="", call="npm test", state="blocked", waitingFor="permission prompt")
    run = give(client, todo).json()["run"]
    KEEPERS[-1].look()
    assert run_now(client)["waits"] == "Bash: npm test"
    client.post(f"/api/todos/{todo['id']}/run/stop")
    time.sleep(3.1)                                              # the log's own clock has whole seconds, and two are let pass
    claude.says(text="No tests, then. Ints or floats?")
    client.post(f"/api/todos/{todo['id']}/run/go-on", json={"text": "do not run the tests"})
    claude.now(run["job_id"], state="blocked", status="idle")
    KEEPERS[-1].look()
    row = run_now(client)
    assert (row["state"], row["said"]) == ("answered", "No tests, then. Ints or floats?")


def test_words_that_come_late_are_waited_for_and_told_once(client, claude, given, monkeypatch):
    repo, _, todo = given
    claude.says(text="")
    run = give(client, todo).json()["run"]
    keeper, shown = KEEPERS[-1], []
    keeper.notify = shown.append
    client.patch("/api/settings", json={"notify": True})
    claude.now(run["job_id"], state="blocked", status="idle")
    assert keeper.look() and not shown and run_now(client)["state"] == "working"
    say_more(repo, run, "Ints or floats?")
    assert not keeper.look() and [n.title for n in shown] == ["Claude answered a todo - calc"]
    # No words at all: after a while it is the user's to look at, said once.
    monkeypatch.setattr(runsapi, "LAST_WORDS", 0)
    shown.clear()
    claude.says(text="")
    run = give(client, todo).json()["run"]
    keeper = KEEPERS[-1]
    keeper.notify = shown.append
    claude.now(run["job_id"], state="blocked", status="idle")
    assert keeper.look() and keeper.look() and not keeper.ended
    assert run_now(client)["state"] == "asks" and [n.title for n in shown] == ["Claude needs you - calc"]


def test_an_error_of_claude_codes_own_is_no_answer(client, claude, given):
    repo, _, todo = given
    claude.says(text="")
    run = give(client, todo).json()["run"]
    say_more(repo, run, "Not logged in · Please run /login", isApiErrorMessage=True)
    claude.now(run["job_id"], state="blocked", status="idle")
    KEEPERS[-1].look()
    row = run_now(client)
    assert (row["state"], row["said"]) == ("failed", "Not logged in · Please run /login")


def test_a_todo_in_general_is_worked_on_where_the_user_says(client, claude, given):
    repo, project, _ = given
    loose = client.post("/api/todos", json={"text": "Look at add"}).json()
    plan = client.get(f"/api/todos/{loose['id']}/give").json()
    assert plan["places"] == [{"id": project["id"], "name": project["name"]}] and plan["cannot"]
    plan = client.get(f"/api/todos/{loose['id']}/give", params={"project_id": project["id"]}).json()
    assert (plan["folder"], plan["cannot"], plan["cannot_change"]) == (str(repo), "", "")
    row = give(client, loose, project_id=project["id"]).json()
    assert row["project_id"] is None and row["run"]["folder"] == str(repo)
    assert claude.calls("--bg")[0]["cwd"] == str(repo)
    # One with a folder of its own is not sent to another.
    own = client.get(f"/api/todos/{given[2]['id']}/give", params={"project_id": 999}).json()
    assert own["folder"] == str(repo) and own["places"] == []


def test_a_linked_picture_is_in_the_words_and_may_be_read(client, claude, given):
    import base64
    import io
    import json

    from PIL import Image
    _, project, _ = given
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, "PNG")
    picture = client.post("/api/media/upload", json={"project_id": project["id"], "name": "the error.png",
                                                     "data": base64.b64encode(out.getvalue()).decode()}).json()
    picture = picture.get("item") or picture
    todo = client.post("/api/todos", json={"text": "Fix this", "project_id": project["id"],
                                           "links": [{"kind": "media", "id": picture["id"]}]}).json()
    path = client.get(f"/api/media/{picture['id']}").json()["path"]
    text = client.get(f"/api/todos/{todo['id']}/give").json()["words"]["look"]
    assert f"A picture it links to - the error. Look at it with Read:\n\n{path}" in text
    give(client, todo)
    args = claude.calls("--bg")[0]["args"]
    with open(args[args.index("--settings") + 1], encoding="utf-8") as file:
        assert json.load(file) == {"permissions": {"allow": [runs.may_read(path)]}}
    # Taken out of the words, it is not opened to Claude either.
    KEEPERS[-1].look()
    client.post(f"/api/todos/{todo['id']}/give", json={"text": "Fix it without the picture"})
    assert "--settings" not in claude.calls("--bg")[1]["args"]


def test_what_cannot_be_given_says_why(client, claude, given):
    loose = client.post("/api/todos", json={"text": "call the bank"}).json()
    assert "no project" in client.get(f"/api/todos/{loose['id']}/give").json()["cannot"]
    assert client.post(f"/api/todos/{loose['id']}/give", json={"text": "x"}).status_code == 400
    assert client.post(f"/api/todos/{given[2]['id']}/give", json={"text": " "}).status_code == 400


def test_a_run_left_open_is_followed_after_a_restart(client, claude, given):
    from sijil.db import Database
    _, _, todo = given
    give(client, todo)                                           # answered at once, and nobody looked
    db = Database()
    keeper = runsapi.Keeper(db)
    assert db.open_runs() and not keeper.look()
    assert db.todo(todo["id"])["run"]["said"] == "Pear."


def test_notices_say_the_todo():
    run = {"text": "Fix it\nnow", "project_name": "calc", "project_id": 3, "todo_id": 9, "session_id": "s"}
    asks = notify.run(run, "asks", "Bash: npm test")
    assert asks.title == "Claude needs you - calc" and asks.text == "Fix it\nIt asks to run: Bash: npm test"
    assert notify.run(run, "failed").title == "A todo Claude could not finish - calc"
    # The command is what the user has to see, however long the todo is.
    long = notify.run({**run, "text": "word " * 60}, "asks", "Bash: npm test").text
    assert "Bash: npm test" in long and len(long) < 255


def test_a_notification_fits_what_windows_holds():
    """One character more and it raised, unseen: nothing was shown."""
    from sijil import tray
    shown = []
    here = tray.Tray(None, None, None)
    here._icon = type("Icon", (), {"notify": lambda self, text, title: shown.append((text, title))})()
    here.notify("Claude needs you - " + "a-long-project-name-" * 4, "It asks to run: " + "x" * 400)
    here.notify("Short", "سجل 🙂" * 60)
    (text, title), (other, short) = shown
    assert len(title) == 63 and title.endswith("…") and len(text) == 255 and short == "Short"
    assert len(other.encode("utf-16-le")) // 2 <= 255 and other.endswith("…")


def test_undo_brings_the_answer_back_and_a_changed_copy_is_never_lost(client, claude, given):
    repo, project, todo = given
    claude.says(text="Fixed.", edit="calc.py")
    row = answered(client, todo, mode="change")
    client.delete(f"/api/todos/{todo['id']}")
    until(lambda: claude.calls("rm"))
    tree = repo / ".claude" / "worktrees" / f"todo-{todo['id']}"
    assert "changed by a run" in (tree / "calc.py").read_text(encoding="utf-8")
    back = client.post("/api/todos", json={"text": row["text"], "project_id": project["id"], "run": row["run"]}).json()
    run = back["run"]
    assert back["id"] != todo["id"] and (run["state"], run["said"], run["job_id"]) == ("answered", "Fixed.", "")
    assert run["worktree"] == str(tree) and [c["path"] for c in run["changes"]] == ["calc.py"]
    # Nothing is left of its job, and its conversation can still be opened.
    assert client.post(f"/api/todos/{back['id']}/run/go-on", json={"text": "x"}).status_code == 400
    assert client.post(f"/api/todos/{back['id']}/run/drop").json()["run"] is None and not tree.exists()


def test_what_a_run_committed_in_its_copy_counts_as_its_change(client, claude, given):
    import subprocess
    repo, _, todo = given
    claude.says(text="Fixed.", edit="calc.py")
    give(client, todo, mode="change")
    tree = repo / ".claude" / "worktrees" / f"todo-{todo['id']}"
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qam", "x"], cwd=tree, check=True)
    KEEPERS[-1].look()
    run = client.get("/api/todos", params={"scope": "all"}).json()["items"][0]["run"]
    assert [(c["path"], c["new"]) for c in run["changes"]] == [("calc.py", False)]
