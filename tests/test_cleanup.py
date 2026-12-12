"""Clean up (3.16): what Claude Code and Sijil still keep about a folder that
is gone - looked at part by part, then deleted only as ticked. Everything
here is a throwaway CLAUDE_CONFIG_DIR; `claude purge` is never really run."""

from __future__ import annotations

import json
import subprocess

import pytest

from fakeclaude import answer, mangle, write_claude_json, write_session


@pytest.fixture
def gone_folder(sandbox, client):
    """`lantern` was worked in and deleted; `orchard` is still there."""
    lantern, orchard = sandbox.work / "lantern", sandbox.work / "orchard"
    orchard.mkdir()
    log = write_session(sandbox.claude, lantern, [("How bright should the lantern be?", answer("brightness"))],
                        title="Lantern brightness")
    write_session(sandbox.claude, orchard, [("When do pears ripen?", answer("pear season"))])
    sid = log.stem
    memory = sandbox.claude / "projects" / mangle(lantern) / "memory"
    memory.mkdir()
    (memory / "MEMORY.md").write_text("- the wick is cotton\n", encoding="utf-8")
    for place in ("tasks", "file-history"):
        (sandbox.claude / place / sid).mkdir(parents=True)
        (sandbox.claude / place / sid / "1.txt").write_text("left behind", encoding="utf-8")
    write_claude_json(sandbox.claude, {
        str(lantern): {"allowedTools": ["Bash(npm test)"], "hasTrustDialogAccepted": True},
        str(orchard): {"allowedTools": [], "hasTrustDialogAccepted": True},
    }, userID="not-a-real-id")
    (sandbox.claude / "history.jsonl").write_text("".join(json.dumps(x) + "\n" for x in [
        {"display": "light the lantern", "timestamp": 1764000000000, "project": str(lantern)},
        {"display": "water the pears", "timestamp": 1764000100000, "project": str(orchard)},
        {"display": "trim the wick", "timestamp": 1764000200000, "project": str(lantern)},
    ]), encoding="utf-8")
    assert client.post("/api/sessions/sync", json={}).json()["created"] == 2
    return {"path": str(lantern), "orchard": str(orchard), "sid": sid, "memory": memory}


def parts_of(client, path: str) -> dict[str, dict]:
    reply = client.get("/api/claude/gone/parts", params={"path": path})
    assert reply.status_code == 200, reply.text
    return {p["key"]: p for p in reply.json()["parts"]}


def test_preview_lists_every_part_of_a_gone_folder(client, gone_folder):
    gone = {g["path"]: g for g in client.get("/api/claude/gone").json()["items"]}
    assert list(gone) == [gone_folder["path"]]          # orchard is still there
    item = gone[gone_folder["path"]]
    assert item["sessions"] == 1 and item["memory"] == 1 and item["linked"] and item["project"] == "lantern"

    parts = parts_of(client, gone_folder["path"])
    assert set(parts) == {"conversations", "memory", "entry", "link", "turns", "project"}
    assert parts["conversations"]["items"][0]["title"] == "Lantern brightness"
    assert parts["conversations"]["items"][0]["note"] == "in Sijil"
    assert parts["memory"]["items"][0]["text"] == "- the wick is cotton\n"
    assert [i["title"] for i in parts["entry"]["items"]] == ["trim the wick", "light the lantern"]
    assert "allowedTools" in parts["entry"]["note"]
    assert parts["turns"]["count"] == 1
    assert not any(p["locked"] for p in parts.values())
    # Asking about a folder that is still there is refused.
    assert client.get("/api/claude/gone/parts", params={"path": gone_folder["orchard"]}).status_code == 404
    assert client.post("/api/claude/gone/clean", json={"path": gone_folder["path"], "parts": []}).status_code == 400


def test_deleting_some_parts_leaves_the_rest(client, sandbox, monkeypatch, gone_folder):
    import sijil.mcpapi

    def no_purge(args, cwd=None):
        raise AssertionError(f"claude {args} must not run when only some parts are ticked")

    monkeypatch.setattr(sijil.mcpapi, "_run_claude", no_purge)
    path, sid = gone_folder["path"], gone_folder["sid"]
    logs = sandbox.claude / "projects" / mangle(path)

    # What Claude Code remembers of the folder, and its memory - not the conversations.
    done = client.post("/api/claude/gone/clean", json={"path": path, "parts": ["entry", "memory"]}).json()
    assert done["problems"] == []
    assert {p["key"] for p in done["parts"]} == {"conversations", "link", "turns", "project"}
    assert not gone_folder["memory"].exists()
    assert (logs / f"{sid}.jsonl").is_file()
    claude = json.loads((sandbox.claude / ".claude.json").read_text(encoding="utf-8"))
    assert list(claude["projects"]) == [gone_folder["orchard"]] and claude["userID"] == "not-a-real-id"
    history = (sandbox.claude / "history.jsonl").read_text(encoding="utf-8")
    assert "water the pears" in history and "lantern" not in history and "wick" not in history
    # Claude Code no longer names it, so Sijil remembers it to name it next time.
    assert path in client.get("/api/settings").json()["gone_folders"]
    assert [g["path"] for g in client.get("/api/claude/gone").json()["items"]] == [path]

    # Then the conversations, the link and Sijil's copy of its turns - not the project.
    done = client.post("/api/claude/gone/clean", json={"path": path, "parts": ["conversations", "link", "turns"]}).json()
    assert done["problems"] == []
    assert {p["key"] for p in done["parts"]} == {"project"}
    assert not logs.exists()                                       # emptied, then tidied away
    assert not (sandbox.claude / "tasks" / sid).exists()
    assert not (sandbox.claude / "file-history" / sid).exists()
    project = next(p for p in client.get("/api/projects").json() if p["name"] == "lantern")
    assert project["response_count"] == 0                          # the project itself stays
    assert client.get("/api/overview", params={"project_id": project["id"]}).json()["workspaces"] == []
    assert client.get("/api/claude/gone").json()["items"] == []
    assert client.get("/api/settings").json()["gone_folders"] == []

    # The folder that is still there was never touched.
    assert (sandbox.claude / "projects" / mangle(gone_folder["orchard"])).is_dir()
    orchard = next(p for p in client.get("/api/projects").json() if p["name"] == "orchard")
    assert orchard["response_count"] == 1


def test_every_claude_code_part_goes_through_claude_purge(client, sandbox, monkeypatch, gone_folder):
    import sijil.mcpapi

    ran: list[list[str]] = []

    def fake_claude(args, cwd=None):
        ran.append(args)
        return subprocess.CompletedProcess(args, 1, "", "purge said no")

    monkeypatch.setattr(sijil.mcpapi, "_run_claude", fake_claude)
    path = gone_folder["path"]
    done = client.post("/api/claude/gone/clean",
                       json={"path": path, "parts": ["conversations", "memory", "entry", "project"]}).json()
    # All of Claude Code's parts: its own command, never Sijil deleting by hand.
    assert ran == [["purge", "--yes", path]]
    assert done["problems"] == ["Claude Code: purge said no"]
    assert (sandbox.claude / "projects" / mangle(path) / f"{gone_folder['sid']}.jsonl").is_file()
    assert gone_folder["memory"].is_dir()
    # Sijil's own part was done: the whole project is gone.
    assert "lantern" not in {p["name"] for p in client.get("/api/projects").json()}
