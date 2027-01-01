"""Move or copy a project (3.19), on throwaway folders and a throwaway
CLAUDE_CONFIG_DIR: everything that knew the old place knows the new one, and
whatever was not asked for stays byte for byte."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fakeclaude import answer, mangle, write_claude_json, write_session

from sijil.db import Database


@pytest.fixture
def harbour(sandbox, client):
    """`harbour`, with a folder inside it Claude was opened in too, beside
    `harbour2` - whose name begins the same."""
    old = sandbox.work / "harbour"
    inner, beside = old / "docs", sandbox.work / "harbour2"
    for p in (inner, beside):
        p.mkdir(parents=True)
    log = write_session(sandbox.claude, old, [("Where is the light?", answer("the light"))], title="The light")
    write_session(sandbox.claude, inner, [("Who wrote the guide?", answer("the guide"))])
    write_session(sandbox.claude, beside, [("Is this another?", answer("another harbour"))])
    agents = log.parent / log.stem / "subagents"
    agents.mkdir(parents=True)
    (agents / "agent-1.jsonl").write_text(json.dumps({"cwd": str(old), "x": f"seen in {old}"}) + "\n", encoding="utf-8")
    memory = log.parent / "memory"
    memory.mkdir()
    (memory / "MEMORY.md").write_text("- [Light](light.md) - green\n", encoding="utf-8")
    (memory / "light.md").write_text(f"The lamp is in {old}\\lamp.txt\n", encoding="utf-8")
    write_claude_json(sandbox.claude, {
        old.as_posix(): {"allowedTools": ["Bash(ls)"], "hasTrustDialogAccepted": True},
        str(beside): {"allowedTools": []}}, userID="kept", githubRepoPaths={"me/harbour": [str(old)]})
    (sandbox.claude / "history.jsonl").write_text(
        json.dumps({"display": "light it", "timestamp": 1, "project": str(old)}) + "\n"
        + '{"display":"other",  "timestamp":2, "project":' + json.dumps(str(beside)) + "}\n", encoding="utf-8")
    (old / "README.md").write_text(f"Run it in {old} or {old.as_posix()}, never in {beside}.\n", encoding="utf-8")
    assert client.post("/api/sessions/sync", json={}).json()["created"] == 3
    return {"old": old, "new": sandbox.work / "moved" / "port", "beside": beside, "log": log}


def projects(client) -> dict[str, dict]:
    return {p["name"]: p for p in client.get("/api/projects").json()}


def post(client, what: str, status: int = 200, **body):
    reply = client.post(f"/api/move/{what}", json={k: str(v) if isinstance(v, Path) else v for k, v in body.items()})
    assert reply.status_code == status, reply.text
    return reply.json()


def cwds(folder: Path) -> set[str]:
    return {json.loads(line).get("cwd") for f in folder.rglob("*.jsonl") for line in f.read_text(encoding="utf-8").splitlines()} - {None}


def test_move_takes_everything_along(client, sandbox, harbour):
    old, new, log = harbour["old"], harbour["new"], harbour["log"]
    pid = projects(client)["harbour"]["id"]
    command = client.post("/api/commands", json={"project_id": pid, "body": "npm test", "cwd": str(old / "docs")}).json()
    todo = client.post("/api/todos", json={"project_id": pid, "text": "Look at the lamp"}).json()
    notebook = Database()
    notebook.update_run(notebook.add_run(todo["id"], job_id="a", session_id="", folder=str(old), mode="change", model="", sent="x",
                                         worktree=str(old / ".claude" / "worktrees" / "todo-1"))["id"], state="answered")
    recent = sandbox.home / "AppData" / "Roaming" / "Google" / "AndroidStudio2026.1" / "options" / "recentProjects.xml"
    recent.parent.mkdir(parents=True)
    recent.write_text(f'<entry key="{old.as_posix()}"/><entry key="{harbour["beside"].as_posix()}"/>', encoding="utf-8")
    dated = log.stat().st_mtime

    look = post(client, "plan", action="move", old=old, new=new)
    assert look["ok"] and not look["by_hand"], look["stops"]
    assert {p["key"] for p in look["parts"]} >= {"folder", "claude", "sijil"}
    assert old.is_dir() and not new.exists()                       # it only looked
    named = post(client, "mentions", old=old, new=new)["items"]
    assert {Path(i["path"]).name for i in named} == {"README.md", "light.md"} and all(i["on"] for i in named)

    keys = [p["key"] for p in look["parts"] if p["on"]]
    done = post(client, "apply", action="move", old=old, new=new, parts=keys, files=[i["path"] for i in named])
    assert done["status"] == "done" and done["left"] == [], done
    assert new.is_dir() and not old.exists()
    logs = sandbox.claude / "projects"
    assert not (logs / mangle(old)).exists() and not (logs / mangle(old / "docs")).exists()
    assert cwds(logs / mangle(new)) == {str(new)} and cwds(logs / mangle(new / "docs")) == {str(new / "docs")}
    assert cwds(logs / mangle(harbour["beside"])) == {str(harbour["beside"])}
    assert abs((logs / mangle(new) / log.name).stat().st_mtime - dated) < 0.01
    agent = (logs / mangle(new) / log.stem / "subagents" / "agent-1.jsonl").read_text(encoding="utf-8")
    assert json.loads(agent)["x"] == f"seen in {old}"              # what was said is not rewritten

    claude = json.loads((sandbox.claude / ".claude.json").read_text(encoding="utf-8"))
    assert set(claude["projects"]) == {new.as_posix(), str(harbour["beside"])} and claude["userID"] == "kept"
    assert claude["projects"][new.as_posix()]["allowedTools"] == ["Bash(ls)"]
    assert claude["githubRepoPaths"] == {"me/harbour": [str(new)]}
    history = (sandbox.claude / "history.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(history[0])["project"] == str(new) and history[1].startswith('{"display":"other",  ')
    assert (new / "README.md").read_text(encoding="utf-8") == f"Run it in {new} or {new.as_posix()}, never in {harbour['beside']}.\n"
    assert str(new) in (logs / mangle(new) / "memory" / "light.md").read_text(encoding="utf-8")
    assert recent.read_text(encoding="utf-8") == f'<entry key="{new.as_posix()}"/><entry key="{harbour["beside"].as_posix()}"/>'

    # Sijil: the same project under its new name, nothing filed twice.
    now = projects(client)
    assert now["port"]["id"] == pid and "harbour" not in now
    assert client.get(f"/api/commands?project_id={pid}").json()["items"][0]["cwd"] == str(new / "docs"), command
    run = client.get("/api/todos", params={"project_id": pid}).json()["items"][0]["run"]
    assert (run["folder"], run["worktree"]) == (str(new), str(new / ".claude" / "worktrees" / "todo-1"))
    assert client.post("/api/sessions/sync", json={}).json()["created"] == 0
    assert set(projects(client)) == {"port", "docs", "harbour2"}

    # And back again: a move can be returned.
    run = client.get("/api/move/runs").json()["items"][0]
    assert run["can_return"] and not run["can_undo"]
    back = post(client, "apply", action="move", old=new, new=old, parts=[], files=[])
    assert back["status"] == "done" and old.is_dir() and projects(client)["harbour"]["id"] == pid


def test_a_folder_moved_by_hand_joins_the_project_it_started(client, sandbox, harbour):
    old, new = harbour["old"], harbour["new"]
    first = projects(client)["harbour"]["id"]
    new.parent.mkdir()
    os.rename(old, new)
    fresh = write_session(sandbox.claude, new, [("Is it still lit?", answer("still lit"))])
    client.post("/api/sessions/sync", json={})
    second = projects(client)["port"]["id"]
    a = client.post("/api/notes", json={"project_id": first, "body": "from the first"}).json()
    b = client.post("/api/notes", json={"project_id": second, "body": "from the second"}).json()
    memory = fresh.parent / "memory"
    memory.mkdir()
    (memory / "MEMORY.md").write_text("- [New](new.md) - here\n", encoding="utf-8")
    (memory / "light.md").write_text("another light\n", encoding="utf-8")

    look = post(client, "plan", old=old, new=new)
    assert look["ok"] and look["by_hand"] and look["merges"], look["stops"]
    assert "join" in {p["key"] for p in look["parts"]} and "folder" not in {p["key"] for p in look["parts"]}
    done = post(client, "apply", old=old, new=new, parts=["join"], files=[])
    assert done["status"] == "done" and done["left"] == [] and not done["can_return"], done
    now = projects(client)
    assert "harbour" not in now and now["port"]["id"] == first and now["port"]["response_count"] == 2
    kept = [client.get(f"/api/notes/{n['id']}").json() for n in (a, b)]
    assert {n["project_id"] for n in kept} == {first} and len({n["folder_id"] for n in kept}) == 1
    index = (memory / "MEMORY.md").read_text(encoding="utf-8")
    assert "- [New](new.md) - here" in index and "- [Light](light.from-harbour.md) - green" in index
    assert (memory / "light.md").read_text(encoding="utf-8") == "another light\n"
    assert client.post("/api/sessions/sync", json={}).json()["created"] == 0
    assert (sandbox.data / "backups").is_dir() and any("pre-move" in f.name for f in (sandbox.data / "backups").iterdir())


def test_what_stands_in_the_way(client, sandbox, harbour, monkeypatch):
    import sijil.relocate as relocate
    old, new = harbour["old"], harbour["new"]
    for a, b in ((old, old), (old, old / "in"), (sandbox.work / "no", sandbox.work / "nope"), (old, harbour["beside"] / "..")):
        assert not post(client, "plan", old=a, new=b)["ok"]
    (harbour["beside"] / "x.txt").write_text("x", encoding="utf-8")
    assert "already" in post(client, "plan", old=old, new=harbour["beside"])["stops"][0]
    # Files are only the ones the last search named.
    post(client, "apply", 409, old=old, new=new, parts=[], files=[str(harbour["beside"] / "x.txt")])
    monkeypatch.setattr(relocate.sessions, "live_sessions", lambda: [{"cwd": str(old / "docs"), "name": "busy one"}])
    post(client, "apply", 409, old=old, new=new, parts=[], files=[])
    monkeypatch.undo()
    assert old.is_dir()


def test_a_folder_in_use_changes_nothing(client, sandbox, harbour, monkeypatch):
    import sijil.relocate as relocate
    old, new = harbour["old"], harbour["new"]
    before = (sandbox.claude / ".claude.json").read_bytes()

    def held(a, b):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(relocate.time, "sleep", lambda _s: None)
    monkeypatch.setattr(relocate.os, "rename", held)
    done = post(client, "apply", old=old, new=new, parts=[], files=[])
    assert done["status"] == "stopped" and "let go" in done["steps"][0]["said"]
    assert old.is_dir() and (sandbox.claude / ".claude.json").read_bytes() == before
    assert (sandbox.claude / "projects" / mangle(old)).is_dir()


def test_copy_and_take_back(client, sandbox, harbour):
    old, target = harbour["old"], sandbox.work / "whole"
    target.mkdir()
    (old / "CLAUDE.md").write_text("Be kind.\n", encoding="utf-8")
    (old / ".mcp.json").write_text('{"mcpServers": {"a": {"command": "a"}}}', encoding="utf-8")
    (target / "CLAUDE.md").write_text("Mine.\n", encoding="utf-8")
    write_session(sandbox.claude, target, [("Hello there?", answer("hello"))])
    client.post("/api/sessions/sync", json={})

    def everything(*bases: Path) -> dict[str, bytes]:
        return {str(f): f.read_bytes() for b in bases for f in b.rglob("*") if f.is_file()}

    before = everything(sandbox.work, sandbox.claude)
    look = post(client, "plan", action="copy", old=old, new=target)
    keys = [p["key"] for p in look["parts"]]
    assert set(keys) == {"logs", "memory", "prompts", "choices", "claude_md", "settings"}
    done = post(client, "apply", action="copy", old=old, new=target, parts=keys, files=[])
    assert done["status"] == "done" and done["can_undo"], done
    logs = sandbox.claude / "projects" / mangle(target)
    assert cwds(logs) == {str(target)} and (logs / harbour["log"].name).is_file()
    assert (target / "CLAUDE.md").read_text(encoding="utf-8").startswith("Mine.\n\n") and "@../harbour/CLAUDE.md" in (
        target / "CLAUDE.md").read_text(encoding="utf-8")
    entry = json.loads((sandbox.claude / ".claude.json").read_text(encoding="utf-8"))["projects"][target.as_posix()]
    assert entry == {"allowedTools": ["Bash(ls)"]}                 # not the trust
    # The first is untouched, and its conversation stays one, where it was.
    assert all(v == before[k] for k, v in everything(old, harbour["log"].parent).items())
    for _ in range(2):
        again = client.post("/api/sessions/sync", json={}).json()
        assert again["created"] == 0
    assert again["sessions"] == 0                                  # and is not read over and over

    undone = client.post(f"/api/move/runs/{done['id']}/undo").json()
    assert undone["left"] == []
    after = everything(sandbox.work, sandbox.claude)
    assert set(after) == set(before)
    changed = {k for k in before if after[k] != before[k]}
    assert not changed, changed
    assert client.post(f"/api/move/runs/{done['id']}/undo").status_code == 409


def test_projects_without_a_folder(client, sandbox, harbour):
    import shutil
    shutil.rmtree(harbour["beside"])
    items = client.get("/api/projects-without-folder").json()["items"]
    assert [(i["name"], i["holds"]["history"], i["gone"]) for i in items] == [("harbour2", 1, str(harbour["beside"]))]
