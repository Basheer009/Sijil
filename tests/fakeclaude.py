"""Hand-made Claude Code files for the tests: session logs in the shape
`sessions.read_session` reads, and a `.claude.json`. Made-up folders only."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def mangle(path: str | Path) -> str:
    """Claude Code's folder name for a cwd: every non-alphanumeric is a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def answer(topic: str) -> str:
    """An answer long enough to be filed as a turn (over 200 characters)."""
    return (f"Here is how {topic} works in this project. " * 3
            + "The steps are written out below so they can be followed again later, "
              "one at a time, without guessing what came first or why.")


def write_session(claude: Path, cwd: Path | str, turns: list[tuple[str, str]],
                  session_id: str = "", start: datetime | None = None,
                  title: str = "") -> Path:
    """One session log under `<claude>/projects/<mangled cwd>/<id>.jsonl`."""
    session_id = session_id or str(uuid.uuid4())
    at = start or datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    folder = claude / "projects" / mangle(cwd)
    folder.mkdir(parents=True, exist_ok=True)
    lines: list[dict[str, Any]] = []
    if title:
        lines.append({"type": "ai-title", "aiTitle": title, "sessionId": session_id})
    for prompt, reply in turns:
        lines.append({"type": "user", "cwd": str(cwd), "sessionId": session_id,
                      "uuid": str(uuid.uuid4()), "timestamp": _stamp(at),
                      "message": {"role": "user", "content": prompt}})
        at += timedelta(minutes=1)
        lines.append({"type": "assistant", "cwd": str(cwd), "sessionId": session_id,
                      "uuid": str(uuid.uuid4()), "timestamp": _stamp(at),
                      "message": {"role": "assistant", "model": "claude-test-1",
                                  "content": [{"type": "text", "text": reply}]}})
        at += timedelta(minutes=4)
    path = folder / f"{session_id}.jsonl"
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return path


def write_claude_json(claude: Path, projects: dict[str, dict[str, Any]], **more: Any) -> Path:
    path = claude / ".claude.json"
    path.write_text(json.dumps({"numStartups": 3, "projects": projects, **more}, indent=2), encoding="utf-8")
    return path


def _stamp(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
