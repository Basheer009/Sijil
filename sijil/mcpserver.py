"""`SijilMCP` (3.11): the MCP server a Claude Code session starts, over
stdio. It holds nothing and opens no database - one writer per SQLite file,
or `database is locked` - and passes each tool call to the Sijil that is
running, through its local HTTP API.

Where that Sijil answers is `instance.json` in its data folder (`--data`),
written at launch with its port and a token (`instance.py`); it is read
again on every call, because the port changes with every launch. The token
goes with each request, so no other program on the machine is mistaken for
Claude here. Sijil closed is a plain sentence back, never a queued write.

The protocol is JSON-RPC, one message a line, and the methods a tool server
needs are few: written here with the standard library alone, so the program
starts in a moment - Claude Code starts one for every session.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

from . import __version__
from .mcptools import INSTRUCTIONS, NAME, TOOL_NAMES, TOOLS, read_off

# What this server was written against. A client asking for one of them
# gets it back; one asking for a newer one gets the newest here, as the
# protocol says, and decides - the tool methods are the same in all of them.
KNOWN_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
CLOSED = ("Sijil is not open, so its notes, todos and sessions cannot be reached. "
          "Ask the user to open Sijil (Settings › Keep Sijil running keeps it in the tray), "
          "then try again.")


class Sijil:
    """The running Sijil, found afresh for every call."""

    def __init__(self, data: Path, cwd: str):
        self.data = data
        self.file = data / "instance.json"
        self.cwd = cwd
        self.client = ""      # "claude-code 2.1.3", from initialize - for Sijil's MCP log
        # No proxy: an HTTP_PROXY in Claude Code's environment would send
        # 127.0.0.1 to it.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, tool: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        """`(text, is_error)` for one tool call."""
        try:
            info = json.loads(self.file.read_text(encoding="utf-8"))
            port, token = int(info["port"]), str(info["token"])
        except (OSError, ValueError, KeyError, TypeError):
            return CLOSED, True
        body = json.dumps({"tool": tool, "arguments": arguments, "cwd": self.cwd,
                           "client": self.client}).encode("utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/mcp/call", data=body, method="POST",
            headers={"Content-Type": "application/json", "X-Sijil-Instance": token})
        try:
            with self.opener.open(request, timeout=60) as reply:
                return str(json.loads(reply.read().decode("utf-8")).get("text") or ""), False
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("detail")
            except (ValueError, OSError):
                detail = None
            return str(detail or f"Sijil answered {exc.code}."), True
        except (urllib.error.URLError, OSError, ValueError):
            # instance.json left by a Sijil that is gone, or one still starting.
            return CLOSED, True


def _answer(sijil: Sijil, message: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The reply to one message, or None for a notification."""
    method = message.get("method")
    ident = message.get("id")
    if ident is None:
        return None  # notifications/initialized, cancelled - nothing to say
    params = message.get("params") or {}
    if method == "initialize":
        asked = str(params.get("protocolVersion") or "")
        info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
        sijil.client = " ".join(str(info.get(k) or "") for k in ("name", "version")).strip()[:80]
        return _result(ident, {
            "protocolVersion": asked if asked in KNOWN_VERSIONS else KNOWN_VERSIONS[-1],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": NAME, "title": "Sijil", "version": __version__},
            "instructions": INSTRUCTIONS,
        })
    if method == "ping":
        return _result(ident, {})
    if method == "tools/list":
        # Less the ones the user switched off in Settings › MCP (3.13).
        off = read_off(sijil.data)
        return _result(ident, {"tools": [t for t in TOOLS if t["name"] not in off]})
    if method == "tools/call":
        name = str(params.get("name") or "")
        if name not in TOOL_NAMES:
            return _error(ident, -32602, f"Unknown tool: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _error(ident, -32602, "The arguments must be an object.")
        text, failed = sijil.call(name, arguments)
        return _result(ident, {"content": [{"type": "text", "text": text}], "isError": failed})
    if method in ("resources/list", "resources/templates/list", "prompts/list"):
        # Not offered (no capability says so), but an empty answer is kinder
        # than an error to a client that asks anyway.
        key = {"resources/list": "resources", "resources/templates/list": "resourceTemplates",
               "prompts/list": "prompts"}[method]
        return _result(ident, {key: []})
    return _error(ident, -32601, f"Method not found: {method}")


def _result(ident: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident: Any, code: int, text: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": text}}


def _default_data() -> Path:
    """Sijil's own rule for where its notebook is, without importing the app."""
    if os.environ.get("SIJIL_DATA_DIR"):
        return Path(os.environ["SIJIL_DATA_DIR"])
    here = Path(sys.executable).parent
    if getattr(sys, "frozen", False) and (here / "sijil.db").exists():
        return here  # a portable copy keeps its notebook beside it
    return Path(os.environ.get("APPDATA") or Path.home()) / "Sijil"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="SijilMCP", description="Sijil's MCP server, over stdio.")
    parser.add_argument("--data", help="Sijil's data folder (where instance.json is)")
    args = parser.parse_args(argv)
    data = Path(args.data) if args.data else _default_data()
    # The folder the session runs in is its project. Claude Code starts its
    # servers there; CLAUDE_PROJECT_DIR wins when it is set.
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    sijil = Sijil(data, cwd)

    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    for raw in stdin:
        # PowerShell 5.1 puts a byte-order mark before what it pipes into a
        # program; Claude Code never does, but a hand test should not fail.
        line = raw.strip().removeprefix(b"\xef\xbb\xbf").strip()
        if not line:
            continue
        try:
            message = json.loads(line.decode("utf-8"))
        except ValueError:
            reply: Any = _error(None, -32700, "Parse error")
        else:
            if isinstance(message, list):  # a batch, from an older client
                reply = [r for r in (_answer(sijil, m) for m in message if isinstance(m, dict)) if r]
                if not reply:
                    continue
            elif isinstance(message, dict):
                if "method" not in message:
                    continue  # a response to something we never asked
                reply = _answer(sijil, message)
                if reply is None:
                    continue
            else:
                reply = _error(None, -32600, "Invalid request")
        stdout.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
        stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
