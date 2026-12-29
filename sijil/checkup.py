"""Health check (3.19): what is wrong in Claude Code's setup, in plain words.

Each finding says what is the matter and what it costs, and offers the one
step that helps: a fix Sijil can make safely, the file to open, or the tool
that deals with it. Only what is worth doing something about is listed - no
row says that something is fine. Looks at files only; nothing is started.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Optional

from . import claudeconf, claudemem, tokens
from .claudecli import find_claude
from .claudeconf import claude_home, claude_json
from .jsonedit import EditProblem

# Claude Code's own limits (code.claude.com/docs/en/memory): it warns of an
# instructions file from here on, and reads no more of MEMORY.md than this.
LONG_FILE = 40_000
MEMORY_LINES, MEMORY_BYTES = 200, 25 * 1024


def _found(level: str, area: str, title: str, about: str, path: str = "", fix: Optional[dict[str, str]] = None,
           tool: str = "") -> dict[str, Any]:
    """`path` can be opened; `fix` is {key, label, sure}; `tool` is a page of Sijil's."""
    return {"level": level, "area": area, "title": title, "about": about, "path": path, "fix": fix, "tool": tool}


def look(folders: list[dict[str, Any]], gone: int, empty: int) -> list[dict[str, Any]]:
    """`folders`: the projects' that are there; `gone`, `empty`: how many
    folders and projects the Claude projects page has to show."""
    out: list[dict[str, Any]] = []
    if not find_claude():
        out.append(_found("bad", "Claude Code", "Sijil cannot find Claude Code",
                          "The claude command is not on this computer's PATH, so Sijil cannot open or resume a session."))
    out += _files(folders)
    out += _servers(folders)
    out += _long(folders)
    out += _claude_mem()
    if gone:
        out.append(_found("warn", "Folders", f"{gone:,} folder{'' if gone == 1 else 's'} moved or deleted",
                          "Claude Code or Sijil still keeps something about them. Say where one went, or clean up.",
                          tool="gone"))
    if empty:
        out.append(_found("warn", "Projects", f"{empty:,} project{'' if empty == 1 else 's'} with nothing in "
                          f"{'it' if empty == 1 else 'them'} and no folder", "They only take room in the sidebar.",
                          tool="empty"))
    return sorted(out, key=lambda f: f["level"] != "bad")


# ── settings files that cannot be read ──────────────────────────────────────


def _files(folders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    files = [("Your settings", claude_home() / "settings.json"), ("Claude Code's own file", claude_json())]
    for f in folders:
        base = Path(f["folder"])
        files += [(f"{f['name']}: its shared settings", base / ".claude" / "settings.json"),
                  (f"{f['name']}: its own settings", base / ".claude" / "settings.local.json"),
                  (f"{f['name']}: its MCP servers", base / ".mcp.json")]
    out = []
    for name, path in files:
        read = claudeconf.load(path)
        if not read["ok"]:
            fixable = path.name == ".mcp.json" and repaired(path) is not None
            out.append(_found("bad", "Settings", f"{name} cannot be read", f"{read['error']} {path}", path=str(path),
                              fix={"key": "slashes", "label": "Fix the slashes",
                                   "sure": f"In {path}, write each \\ of a path as \\\\, the way JSON needs it? "
                                           "The file as it is now is kept beside the notebook."} if fixable else None))
    return out


def repaired(path: Path) -> Optional[str]:
    """The usual break in a hand-written .mcp.json: a Windows path with
    single backslashes. The text mended, or None when that is not it."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    # `C:\new` is valid JSON up to its \n: any backslash after a drive's is a
    # path's, up to the end of the string.
    def path_text(match: re.Match[str]) -> str:
        return re.sub(r"\\+", lambda _m: "\\\\", match.group(0))

    fixed = re.sub(r'(?<=")[A-Za-z]:\\[^"\n]*(?=")', path_text, text)
    try:
        return fixed if fixed != text and isinstance(json.loads(fixed), dict) else None
    except ValueError:
        return None


def fix_slashes(path: Path) -> None:
    text = repaired(path)
    if text is None:
        raise EditProblem("the file has changed, or something else is wrong with it")
    claudeconf._backup(path, path.read_bytes())
    temp = path.with_name(f".{path.name}.sijil-{os.getpid()}")
    try:
        temp.write_bytes(text.encode("utf-8"))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


# ── MCP servers that cannot start ───────────────────────────────────────────


def _missing(conf: Any, folder: str) -> str:
    """The program or the file a server needs that is not there, or ''."""
    if not isinstance(conf, dict) or not isinstance(conf.get("command"), str):
        return ""
    command = conf["command"].strip()
    if not command or "$" in command:
        return ""
    if os.path.isabs(command):
        if not Path(command).exists() and not shutil.which(command):
            return command
    elif not shutil.which(command) and not (folder and (Path(folder) / command).exists()):
        return command
    args = conf.get("args")
    for arg in args if isinstance(args, list) else []:
        # A program to run, whole path: not an output folder it would make.
        if isinstance(arg, str) and re.match(r"^[A-Za-z]:[\\/]", arg) and re.search(r"\.(js|mjs|cjs|py|exe|bat|cmd|ps1|jar)$", arg, re.I) \
                and not Path(arg).exists():
            return arg
    return ""


def _servers(folders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    data = claudeconf.load(claude_json())["data"]
    out = []
    for name, conf in claudeconf._servers(data.get("mcpServers")).items():
        lost = _missing(conf, "")
        if lost:
            out.append(_found("bad", "MCP", f"{name} cannot start", f"In every project. It needs {lost}, which is not there.",
                              tool="mcp"))
    projects = data.get("projects") if isinstance(data.get("projects"), dict) else {}
    for f in folders:
        own = claudeconf._servers(claudeconf.load(Path(f["folder"]) / ".mcp.json")["data"].get("mcpServers"))
        for key in claudeconf._entry_keys(data, f["folder"]):
            own = {**own, **claudeconf._servers((projects.get(key) or {}).get("mcpServers"))}
        off = claudeconf._disabled(data, f["folder"])
        for name, conf in own.items():
            lost = "" if name in off else _missing(conf, f["folder"])
            if lost:
                out.append(_found("bad", "MCP", f"{name} cannot start in {f['name']}",
                                  f"It needs {lost}, which is not there.", path=str(Path(f["folder"]) / ".mcp.json")
                                  if (Path(f["folder"]) / ".mcp.json").is_file() else ""))
    return out


# ── instructions that are too long ──────────────────────────────────────────


def _long(folders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    files = [("Your CLAUDE.md, read in every project,", claude_home() / "CLAUDE.md")]
    for f in folders:
        base = Path(f["folder"])
        files += [(f"{f['name']}: {name}", base / name) for name in ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")]
        memory = claudeconf._log_dir(f["folder"]) / "memory" / "MEMORY.md"
        try:
            data = memory.read_bytes()
        except OSError:
            continue
        lines = data.count(b"\n") + (not data.endswith(b"\n"))
        if lines > MEMORY_LINES or len(data) > MEMORY_BYTES:
            out.append(_found("warn", "Memory", f"{f['name']}: Claude does not read all of its memory",
                              f"MEMORY.md has {lines:,} lines, {len(data) / 1024:.0f} KB. Claude Code reads the first "
                              f"{MEMORY_LINES} lines or 25 KB. Ask Claude there to shorten it.", path=str(memory)))
    for name, path in files:
        try:
            size = len(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if size > LONG_FILE:
            out.append(_found("warn", "Instructions", f"{name} is long",
                              f"{size:,} characters: about {tokens.about(size):,} tokens at the start of every session. "
                              f"Claude Code warns above {LONG_FILE:,}.",
                              path=str(path)))
    return out


# ── claude-mem ──────────────────────────────────────────────────────────────


def _claude_mem() -> list[dict[str, Any]]:
    if not claudemem.available():
        return []
    health = claudeconf.load(claudemem.db_path().parent / "observer-health.json")["data"]
    if health.get("failingSinceAt") and health.get("lastErrorMessage"):
        return [_found("bad", "claude-mem", "claude-mem is not taking notes",
                       claudeconf.scrub(f"{health['lastErrorMessage']} {health.get('lastErrorAction') or ''}".strip())[:400])]
    return []
