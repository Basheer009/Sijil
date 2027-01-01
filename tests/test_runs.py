"""A todo given to Claude (4.0): what is asked of Claude Code, and how its
answers are read - by a stand-in that answers like the real one. No test runs
a model."""

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from sijil import runs
from sijil.db import Database


def repository(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "one"]):
        subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
    return path


def test_looking_gets_the_tools_that_read_and_no_others():
    args = runs.start_args("Why is it slow?", "look", "haiku")
    assert args[args.index("--tools") + 1] == "Read,Glob,Grep"
    assert args[args.index("--permission-mode") + 1] == "dontAsk"
    assert args[-2:] == ["--model", "haiku"] and "--worktree" not in args
    change = runs.start_args("Fix it", "change", "", "todo-4")
    assert change[change.index("--worktree") + 1] == "todo-4"
    assert change[change.index("--permission-mode") + 1] == "acceptEdits" and "--model" not in change
    assert not any("dangerously" in a or "bypass" in a for a in [*args, *change])
    # With a flag Claude Code would start a copy; without, it keeps its limits.
    assert runs.go_on_args("abc") == ["--bg", "--resume", "abc"]


def test_the_words_hold_the_todo_and_what_explains_it():
    text = runs.words("Fix the sum\nIt subtracts.", "look", [{"title": "Maths", "body": "a + b"}],
                      [{"prompt": "what is add?", "body": "It adds."}])
    for part in ("Fix the sum\nIt subtracts.", "Maths", "a + b", "Asked: what is add?", "It adds.", "cannot change"):
        assert part in text
    assert "copy of the project's last commit" in runs.words("x", "change", [], [])
    assert runs.name_of("\n  --Fix it\nnow") == "Fix it"
    long = runs.words("see", "look", [{"title": "n", "body": "x" * runs.MAX_WORDS}], [], [{"title": "", "path": "C:/a/b.png"}])
    assert "C:/a/b.png" in long                                  # a long note does not push the picture out


@pytest.mark.parametrize("row, state", [
    (None, ("gone", "")),
    ({"state": "working", "status": "busy"}, ("working", "")),
    ({"state": "blocked", "status": "waiting", "waitingFor": "permission prompt"}, ("asks", "permission prompt")),
    ({"state": "blocked", "status": "idle"}, ("question", "")),
    ({"state": "blocked"}, ("question", "")),
    ({"state": "blocked", "status": "busy"}, ("working", "")),
    ({"state": "done", "status": "idle"}, ("answered", "")),
    ({"state": "failed"}, ("failed", "")),
    ({"state": "stopped"}, ("stopped", "")),
    ({"state": "something new"}, ("working", "")),
])
def test_the_states_claude_code_has(row, state):
    assert runs.state_of(row) == state


def test_started_reads_the_id_or_says_why_not():
    assert runs.started(0, "Starting background service…\nbackgrounded · 38daaf5c · try\n", "C:\\x") == "38daaf5c"
    with pytest.raises(runs.RunProblem) as no:
        runs.started(1, "Workspace not trusted. Run `claude` in C:\\x once and accept the trust prompt, then retry.", "C:\\x")
    assert no.value.untrusted and "trusting the folder" in str(no.value)
    with pytest.raises(runs.RunProblem, match="too old"):
        runs.started(1, "error: unknown option '--bg'", "C:\\x")
    with pytest.raises(runs.RunProblem, match="Background agents are off"):
        runs.started(1, "\nBackground agents are off here\n", "C:\\x")


def test_a_run_answers_and_goes_on_in_the_same_session(sandbox, claude):
    said = 'Two lines,\n"quotes" & <signs> %PATH% - سجل'
    job = runs.start(str(sandbox.work), said, name="Look & see", mode="look")
    assert claude.calls("--bg")[0]["stdin"] == said
    row = runs.agents()[job]
    assert row["name"] == "Look + see" and runs.state_of(row)[0] == "answered"
    log = runs.log_of(row["sessionId"])
    assert runs.answer_in(log)[0] == "Pear."                     # far too short for a sync to file
    assert runs.answer_in(log, after=time.time() + 60)[0] == ""  # not the answer to what was just asked
    claude.says(text="Fig.")
    assert runs.go_on(str(sandbox.work), job, row["sessionId"], "and then?") == job
    assert claude.calls("stop") and runs.answer_in(log)[0] == "Fig."
    runs.forget(str(sandbox.work), job)
    assert runs.agents() == {} and log.exists()


def test_what_a_waiting_run_asks_for_is_in_its_log(sandbox, claude):
    claude.says(state="blocked", waitingFor="permission prompt", call="npm test\n  --all")
    job = runs.start(str(sandbox.work), "test it", name="t", mode="look")
    row = runs.agents()[job]
    assert runs.state_of(row) == ("asks", "permission prompt")
    assert runs.wants(runs.log_of(row["sessionId"])) == "Bash: npm test --all"


def test_a_copy_to_change_is_a_worktree_and_goes_only_on_a_word(sandbox, claude):
    repo = repository(sandbox.work / "calc")
    assert runs.can_change(str(repo)) == "" and "git repository" in runs.can_change(str(sandbox.work))
    empty = sandbox.work / "empty"
    empty.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=empty, check=True)
    assert "no commit yet" in runs.can_change(str(empty))

    name = runs.worktree_name(str(repo), 12)
    claude.says(text="Done.", edit="calc.py")
    runs.start(str(repo), "fix", name="t", mode="change", worktree=name)
    tree = runs.worktree_path(str(repo), name)
    base = runs.wait_for_worktree(tree)
    assert name == "todo-12" and base == runs.head_of(repo)
    (tree / "new file.txt").write_text("x", encoding="utf-8")
    assert runs.changed(tree, base) == [{"path": "calc.py", "added": 1, "removed": 2, "new": False},
                                        {"path": "new file.txt", "added": 0, "removed": 0, "new": True}]
    assert (repo / "calc.py").read_text(encoding="utf-8").startswith("def add")
    assert runs.worktree_name(str(repo), 12) == "todo-12-2"       # the last try is still there
    for other in (repo, repo / ".claude" / "worktrees" / "mine", sandbox.work / "todo-12"):
        with pytest.raises(runs.RunProblem):
            runs.drop_worktree(str(repo), str(other))
    runs.drop_worktree(str(repo), str(tree))
    assert not tree.exists() and runs.worktree_name(str(repo), 12) == "todo-12"


def test_nothing_in_a_todo_reaches_the_command_line():
    for text in ('Fix the "Save & close" button', 'a 24" screen & echo hi> x.txt & rem', "100%PATH% ^ | <b>!"):
        args = runs.start_args(runs.name_of(text), "look", "haiku")
        assert not set('"&|<>%^!') & set("".join(args)) and args[2] and "--tools" in args
    assert runs.start_args('"&"', "look")[2] == "'+'"
    for model, fine in (("haiku", True), ("opus[1m]", True), ("claude-opus-5-6", True), ("us.anthropic.x:0/y", True),
                        ("--bare", False), ('x" & calc', False), ("a b", False)):
        assert bool(runs.MODEL.fullmatch(model)) is fine


def test_a_copy_begins_at_the_users_own_last_commit(sandbox, claude):
    repo = repository(sandbox.work / "calc")
    runs.start(str(repo), "fix", name="t", mode="change", worktree="todo-1")
    args = claude.calls("--bg")[0]["args"]
    with open(args[args.index("--settings") + 1], encoding="utf-8") as file:
        assert json.load(file) == {"worktree": {"baseRef": "head"}}
    runs.start(str(repo), "look", name="t", mode="look")
    assert "--settings" not in claude.calls("--bg")[1]["args"]


def test_a_run_may_read_the_pictures_it_was_given_and_no_others(sandbox, claude):
    if sys.platform == "win32":
        assert runs.may_read(r"C:\Users\me\Sijil\media\ab.png") == "Read(//c/Users/me/Sijil/media/ab.png)"
        assert runs.may_read(r"\\server\share\ab.png") == ""
    else:
        assert runs.may_read("/home/me/ab.png") == "Read(//home/me/ab.png)"
    picture = str(sandbox.data / "ab.png")
    runs.start(str(sandbox.work), "see", name="t", mode="look", pictures=[picture], todo_id=7)
    args = claude.calls("--bg")[0]["args"]
    file = Path(args[args.index("--settings") + 1])
    assert json.loads(file.read_text(encoding="utf-8")) == {"permissions": {"allow": [runs.may_read(picture)]}}
    assert "--add-dir" not in args and args[args.index("--tools") + 1] == runs.LOOK
    both = json.loads(Path(runs.settings_for("change", [picture], 8)).read_text(encoding="utf-8"))
    assert set(both) == {"worktree", "permissions"}
    with open(sandbox.data / "claude-todo-7.json", encoding="utf-8"):
        runs.tidy_settings([8])                                  # held open: no error, and gone the next time
    runs.tidy_settings([8])
    assert [p.name for p in sandbox.data.glob("claude-todo-*")] == ["claude-todo-8.json"]


@pytest.mark.parametrize("found, called", [
    (r"C:\Users\me\.local\bin\claude.exe", "claude"),
    (r"C:\nodejs\claude.CMD", "claude.cmd"),               # not claude.ps1, which Windows would not run
    (None, r"& 'C:\it''s here\claude.exe'"),
])
def test_what_a_terminal_calls_claude_by(monkeypatch, found, called):
    from sijil import claudecli
    monkeypatch.setattr(claudecli.shutil, "which", lambda name: found)
    monkeypatch.setattr(claudecli, "find_claude", lambda: r"C:\it's here\claude.exe")
    assert claudecli.in_powershell() == called
    assert claudecli.launch_line(resume="ab12", program=called) == f"{called} --resume 'ab12'"


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows'")
def test_throwing_a_copy_away_leaves_what_it_links_to(sandbox, claude):
    repo = repository(sandbox.work / "calc")
    (repo / "node_modules" / "lib").mkdir(parents=True)
    (repo / "node_modules" / "lib" / "index.js").write_text("mine", encoding="utf-8")
    runs.start(str(repo), "fix", name="t", mode="change", worktree="todo-1")
    tree = runs.worktree_path(str(repo), "todo-1")
    assert runs.wait_for_worktree(tree)
    (tree / "deep").mkdir()
    for link in (tree / "node_modules", tree / "deep" / "again"):
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(repo / "node_modules")], check=True, capture_output=True)
    runs.drop_worktree(str(repo), str(tree))
    assert not tree.exists()
    assert (repo / "node_modules" / "lib" / "index.js").read_text(encoding="utf-8") == "mine"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows keeps a folder a program is in")
def test_a_copy_a_terminal_was_in_goes_at_the_next_try(sandbox, claude):
    repo = repository(sandbox.work / "calc")
    runs.start(str(repo), "fix", name="t", mode="change", worktree="todo-1")
    tree = runs.worktree_path(str(repo), "todo-1")
    assert runs.wait_for_worktree(tree)
    inside = subprocess.Popen([sys.executable, "-c", "input()"], cwd=tree, stdin=subprocess.PIPE)
    try:
        with pytest.raises(runs.RunProblem, match="a terminal"):
            runs.drop_worktree(str(repo), str(tree))
    finally:
        inside.communicate(b"\n")
    runs.drop_worktree(str(repo), str(tree))
    assert not tree.exists() and runs.worktree_name(str(repo), 1) == "todo-1"


def test_the_newest_run_is_the_todos(sandbox):
    db = Database()
    todo = db.create_todo("Look at it")
    assert db.todo(todo["id"])["run"] is None
    given = {"job_id": "a", "session_id": "s", "folder": "C:\\x", "mode": "look", "model": "", "sent": "x"}
    first = db.add_run(todo["id"], **given)
    db.update_run(first["id"], state="answered", said="Yes.", changes=[{"path": "a"}], ended_at=5.0, folder="ignored")
    second = db.add_run(todo["id"], **{**given, "job_id": "b"})
    assert db.todos()[0]["run"]["id"] == second["id"]
    assert [r["id"] for r in db.open_runs()] == [second["id"]] and db.open_runs()[0]["text"] == "Look at it"
    db.delete_run(second["id"])
    run = db.todo(todo["id"])["run"]
    assert (run["said"], run["changes"], run["folder"]) == ("Yes.", [{"path": "a"}], "C:\\x")
    db.delete_todo(todo["id"])
    assert db.latest_runs() == {}
