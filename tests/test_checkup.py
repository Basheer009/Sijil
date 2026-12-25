"""Health check (3.19): it lists what is wrong and nothing else, and its one
fix puts right only what it said it would."""

from __future__ import annotations

import json
import sys

import pytest

from fakeclaude import answer, mangle, write_claude_json, write_session


@pytest.fixture
def lighthouse(sandbox, client, monkeypatch):
    import sijil.checkup
    monkeypatch.setattr(sijil.checkup, "find_claude", lambda: "claude")
    folder = sandbox.work / "lighthouse"
    folder.mkdir()
    write_session(sandbox.claude, folder, [("How far is it seen?", answer("the range"))])
    write_claude_json(sandbox.claude, {str(folder): {"allowedTools": []}},
                      mcpServers={"fine": {"command": sys.executable}, "far": {"type": "http", "url": "https://example.com"}})
    client.post("/api/sessions/sync", json={})
    return folder


def look(client) -> dict[str, dict]:
    return {f["title"]: f for f in client.get("/api/checkup").json()["items"]}


def test_nothing_wrong_is_an_empty_list(client, lighthouse):
    assert look(client) == {}


def test_each_thing_that_is_wrong(client, sandbox, lighthouse):
    (lighthouse / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "gone": {"command": "no-such-program-here"}, "later": {"command": "${HOME}/x"},
        "script": {"command": sys.executable, "args": [str(sandbox.work / "missing.py"), str(sandbox.work / "output")]}}}),
        encoding="utf-8")
    (lighthouse / "CLAUDE.md").write_text("x" * 40_001, encoding="utf-8")
    memory = sandbox.claude / "projects" / mangle(lighthouse) / "memory"
    memory.mkdir()
    (memory / "MEMORY.md").write_text("- a line\n" * 201, encoding="utf-8")
    (sandbox.claude / "settings.json").write_text("{ not json", encoding="utf-8")
    found = look(client)
    assert set(found) == {"Your settings cannot be read", "gone cannot start in lighthouse", "script cannot start in lighthouse",
                          "lighthouse: CLAUDE.md is long", "lighthouse: Claude does not read all of its memory"}
    assert "missing.py" in found["script cannot start in lighthouse"]["about"]
    assert found["Your settings cannot be read"]["fix"] is None
    levels = [f["level"] for f in client.get("/api/checkup").json()["items"]]
    assert levels == sorted(levels)                                # what is broken comes first
    # Only a file the check names can be opened.
    assert client.post("/api/checkup/open", json={"path": str(sandbox.data / "sijil.db")}).status_code == 404


def test_the_slashes_of_a_windows_path(client, lighthouse):
    file = lighthouse / ".mcp.json"
    broken = '{\n  "mcpServers": {\n    "maps": { "command": "node", "args": ["C:\\tools\\new\\Maps\\index.js", "-x"] }\n  }\n}\n'
    file.write_text(broken, encoding="utf-8")
    item = look(client)["lighthouse: its MCP servers cannot be read"]
    assert item["fix"]["key"] == "slashes"
    assert client.post("/api/checkup/fix", json={"path": str(file), "fix": "slashes"}).status_code == 200
    assert file.read_text(encoding="utf-8") == broken.replace("\\", "\\\\")
    assert json.loads(file.read_text(encoding="utf-8"))["mcpServers"]["maps"]["args"][0] == "C:\\tools\\new\\Maps\\index.js"
    assert client.post("/api/checkup/fix", json={"path": str(file), "fix": "slashes"}).status_code == 404
