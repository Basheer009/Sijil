"""4.0: giving a todo to Claude, through the API, with a stand-in `claude`."""

import time

import pytest
from fakeclaude import answer as words
from fakeclaude import mangle, write_session
from test_runs import repository

from sijil import notify, runsapi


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
