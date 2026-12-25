"""SijilMCP over stdio, as Claude Code starts it: `sijil_mcp.py` in a
subprocess, talking to a real Sijil server running in this process on a free
port, found through the sandbox's instance.json."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from conftest import ROOT, free_port
from fakeclaude import answer, write_session
from sijil.mcpserver import CLOSED
from sijil.mcptools import TOOLS


class Stdio:
    """One SijilMCP process, a JSON-RPC message a line each way."""

    def __init__(self, data: Path, project_dir: Path | None = None):
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        if project_dir:
            env["CLAUDE_PROJECT_DIR"] = str(project_dir)
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "sijil_mcp.py"), "--data", str(data)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=str(data), env=env)
        self.lines: queue.Queue[bytes] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.next_id = 0

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(line)

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def ask(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}})
        reply = json.loads(self.lines.get(timeout=60))
        assert reply["id"] == self.next_id
        return reply

    def call(self, tool: str, **arguments: Any) -> tuple[str, bool]:
        result = self.ask("tools/call", {"name": tool, "arguments": arguments})["result"]
        return result["content"][0]["text"], result["isError"]

    def _send(self, message: dict[str, Any]) -> None:
        self.proc.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        self.proc.stdin.close()
        assert self.proc.wait(timeout=10) == 0, self.proc.stderr.read().decode("utf-8", "replace")


@pytest.fixture
def mcp_client(sandbox):
    clients: list[Stdio] = []

    def start(project_dir: Path | None = None) -> Stdio:
        clients.append(Stdio(sandbox.data, project_dir))
        return clients[-1]

    yield start
    for c in clients:
        if c.proc.poll() is None:
            c.proc.kill()


@pytest.fixture
def running_sijil(sandbox):
    """Sijil's server on a free port, and the instance.json SijilMCP reads -
    as `main.py --no-window` would make them."""
    import uvicorn

    from sijil import instance
    from sijil.server import create_app

    token: dict[str, str] = {}
    app = create_app(instance_token=lambda: token.get("value", ""))
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                           access_log=False, log_config=None))
    thread = threading.Thread(target=server.run, name="sijil-test-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        assert thread.is_alive() and time.monotonic() < deadline, "the test server did not start"
        time.sleep(0.05)
    assert instance.FILE == sandbox.data / "instance.json"
    token["value"] = instance.publish(port)

    def api(method: str, path: str, body: Any = None) -> Any:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}", method=method,
            data=None if body is None else json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=30) as reply:
            return json.loads(reply.read().decode("utf-8"))

    yield api
    server.should_exit = True
    thread.join(timeout=10)


def test_mcp_tools_against_a_running_sijil(sandbox, running_sijil, mcp_client):
    api = running_sijil
    folder = sandbox.work / "tidepool"
    (folder / "src").mkdir(parents=True)
    write_session(sandbox.claude, folder, [("Where are the harbour lights?", answer("the harbour lights"))])
    assert api("POST", "/api/sessions/sync", {})["created"] == 1
    pid = next(p["id"] for p in api("GET", "/api/projects") if p["name"] == "tidepool")
    mine = api("POST", "/api/notes", {"project_id": pid, "body": "Harbour lights are green on the left"})

    # A session in a folder inside the project's is that project's.
    mcp = mcp_client(folder / "src")
    init = mcp.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "pytest", "version": "1.0"}})["result"]
    assert init["protocolVersion"] == "2025-06-18"
    assert init["serverInfo"]["name"] == "sijil" and init["capabilities"] == {"tools": {"listChanged": False}}
    mcp.notify("notifications/initialized")
    assert mcp.ask("ping")["result"] == {}
    assert mcp.ask("tools/list")["result"]["tools"] == TOOLS

    text, failed = mcp.call("search", query="harbour")
    assert not failed
    assert text.startswith("Searching tidepool for: harbour")
    assert f"note:{mine['id']}" in text and "turn:" in text and "Where are the harbour lights?" in text

    text, failed = mcp.call("write_note", title="Tide notes", body="High tide at **06:10**")
    assert not failed and text.endswith("in tidepool › From Claude.")
    claude_id = int(text.split("note:")[1].split(" ")[0])
    written = api("GET", f"/api/notes/{claude_id}")
    assert written["author"] == "claude" and written["project_id"] == pid and written["plain"] == 0
    assert written["folder_id"] in {f["id"] for f in api("GET", f"/api/folders?project_id={pid}")
                                    if f["name"] == "From Claude"}

    # The user's own note is never changed for Claude; Claude's own may grow.
    text, failed = mcp.call("write_note", body="and red on the right", append_to=mine["id"])
    assert failed and "user's own note" in text
    assert api("GET", f"/api/notes/{mine['id']}")["body"] == "Harbour lights are green on the left"
    text, failed = mcp.call("write_note", body="Low tide at 12:25", append_to=claude_id)
    assert not failed
    assert api("GET", f"/api/notes/{claude_id}")["body"] == "High tide at **06:10**\n\nLow tide at 12:25"

    # Claude may also change what it wrote (3.19) - a piece, or all of it.
    text, failed = mcp.call("edit_note", id=claude_id, old_text="12:25", new_text="12:40")
    assert not failed, text
    assert api("GET", f"/api/notes/{claude_id}")["body"].endswith("Low tide at 12:40")
    text, failed = mcp.call("edit_note", id=claude_id, old_text="tide at", new_text="water at")
    assert failed and "not in note" not in text and "2 times" in text
    text, failed = mcp.call("edit_note", id=claude_id, body="High 06:10, low 12:40", title="Tides")
    note = api("GET", f"/api/notes/{claude_id}")
    assert not failed and (note["title"], note["body"]) == ("Tides", "High 06:10, low 12:40")
    text, failed = mcp.call("edit_note", id=mine["id"], old_text="green", new_text="blue")
    assert failed and "user's own note" in text
    # Once the user has written in it, only a piece at a time - and for good.
    api("PATCH", f"/api/notes/{claude_id}", {"body": "High 06:10, low 12:40. My own line"})
    text, failed = mcp.call("edit_note", id=claude_id, body="all new")
    assert failed and "may have edited" in text
    text, failed = mcp.call("edit_note", id=claude_id, old_text="06:10", new_text="06:15")
    assert not failed
    text, failed = mcp.call("write_note", body="more", append_to=claude_id)
    assert not failed
    text, failed = mcp.call("edit_note", id=claude_id, body="all new")
    assert failed and "My own line" in api("GET", f"/api/notes/{claude_id}")["body"]
    for bad in ({"id": claude_id}, {"id": claude_id, "old_text": "My"}, {"id": claude_id, "body": " "}):
        assert mcp.call("edit_note", **bad)[1]

    text, failed = mcp.call("read", ref=f"note:{mine['id']}")
    assert not failed and "Harbour lights are green on the left" in text
    assert mcp.ask("tools/call", {"name": "launch_rockets", "arguments": {}})["error"]["code"] == -32602

    # Switched off in Settings › MCP: gone from the list, and refused if asked anyway.
    api("PATCH", "/api/settings", {"mcp_tools_off": ["write_note"]})
    assert "write_note" not in {t["name"] for t in mcp.ask("tools/list")["result"]["tools"]}
    text, failed = mcp.call("write_note", body="sneaky")
    assert failed and "switched Sijil's write_note tool off" in text

    # Every call is in the MCP log, with the client and the place.
    entries = api("GET", "/api/mcp/log")["items"]
    assert any("switched" in (e["error"] or "") for e in entries)
    assert {e["tool"] for e in entries} >= {"search", "write_note", "read"}
    assert {e["client"] for e in entries} == {"pytest 1.0"} and {e["place"] for e in entries} == {"tidepool"}
    mcp.close()


def test_mcp_answers_when_sijil_is_not_running(sandbox, mcp_client):
    mcp = mcp_client(sandbox.work)
    init = mcp.ask("initialize", {"protocolVersion": "1999-01-01"})["result"]
    assert init["protocolVersion"] == "2025-11-25"              # the newest it knows
    # The tools are listed with Sijil closed - they are data in the exe.
    assert mcp.ask("tools/list")["result"]["tools"] == TOOLS
    assert mcp.call("search", query="anything") == (CLOSED, True)

    # An instance.json left behind by a Sijil that is gone reads the same.
    (sandbox.data / "instance.json").write_text(
        json.dumps({"pid": 1, "port": free_port(), "token": "stale"}), encoding="utf-8")
    assert mcp.call("notes") == (CLOSED, True)
    assert mcp.ask("resources/list")["result"] == {"resources": []}
    assert mcp.ask("no/such/method")["error"]["code"] == -32601
    mcp.close()
