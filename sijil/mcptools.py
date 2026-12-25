"""What Sijil offers a Claude Code session through MCP (3.11) - the tools,
as the protocol lists them. Pure data and the standard library only: the
`SijilMCP` program reads this to answer `tools/list` even while Sijil is
closed, and the server reads it to know what may be called.

Few tools, on purpose: every description here is read into every session
that has Sijil connected. Reads are marked read-only, so a session's
permission prompts can tell them from the writes.

Refs are how a result names a thing so a later call can open it:
`note:12`, `todo:7`, `turn:3345` (one turn of a past session: a prompt and
Claude's answer) and `session:<id>` (one Claude Code session's turns).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

NAME = "sijil"
INSTRUCTIONS = (
    "Sijil is the user's desktop notebook beside Claude Code: their notes and todos, "
    "every past Claude Code session, turn by turn, filed per project. The "
    "project is the folder this session runs in. Search or read it when the user "
    "refers to earlier work, a note or a todo - here or in another project, whose "
    "docs and Claude memory can be read and searched too. Notes and todos you write "
    "are marked as Claude's; the user's own notes are never changed."
)


def _tool(name: str, title: str, description: str, properties: dict[str, Any],
          required: tuple[str, ...] = (), read_only: bool = True) -> dict[str, Any]:
    return {
        "name": name,
        "title": title,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties,
                        "required": list(required), "additionalProperties": False},
        "annotations": {"title": title, "readOnlyHint": read_only,
                        "destructiveHint": False, "openWorldHint": False},
    }


_FILES_ARGS: dict[str, Any] = {
    "project": {"type": "string", "description": "A project's name in Sijil (default: this session's)."},
    "query": {"type": "string", "description": "Words every file must hold; \"a phrase\" in quotes, -word to leave out."},
    "everywhere": {"type": "boolean", "description": "With query: every project, not one."},
    "file": {"type": "string", "description": "A file as the list names it (e.g. docs/V3.md), to read whole."},
    "start": {"type": "integer", "description": "With file: the line to start at, for a long file (default 1)."},
}

TOOLS: list[dict[str, Any]] = [
    _tool("search", "Search Sijil",
          "Search this project's notes, todos and past sessions (Claude Code turns: the "
          "prompt and the answer). Returns refs to open with `read`.",
          {"query": {"type": "string", "description": "Words to find, every one; \"a phrase\" in quotes, -word to leave out."},
           "everywhere": {"type": "boolean", "description": "Every project, not only this one."}},
          ("query",)),
    _tool("read", "Read from Sijil",
          "Open one thing in full by its ref: note:ID, todo:ID, turn:ID (a prompt and "
          "Claude's whole answer) or session:ID (that session's turns, in order).",
          {"ref": {"type": "string", "description": "A ref from another result, e.g. note:12."}},
          ("ref",)),
    _tool("sessions", "Recent sessions",
          "This project's latest Claude Code sessions - title, when, how many turns and "
          "what was asked. For \"what did we do last time\".",
          {"count": {"type": "integer", "description": "How many sessions (default 5, at most 30)."}}),
    _tool("notes", "List notes",
          "This project's notes by folder: ref, title, when last edited.",
          {"folder": {"type": "string", "description": "Only this folder (its name)."}}),
    _tool("todos", "List todos",
          "This project's open todos, with what each links to.",
          {"done": {"type": "boolean", "description": "Also the finished ones."}}),
    # 3.13: what a project says about itself, and what Claude keeps about it
    # - any project's, not only this one's: "we did this in the other project, look".
    # Read from disk each time, like the Docs tab; markdown only.
    _tool("docs", "A project's docs",
          "The markdown a project keeps about itself (README, docs/, design notes), read "
          "from its folder. No query or file: the list. query: the files holding every "
          "word, with the lines. file: one file whole. Any project by name; this one by "
          "default.",
          _FILES_ARGS),
    _tool("memory", "A project's Claude memory",
          "What Claude Code reads or keeps about a project: its CLAUDE.md files, the "
          "memory/ folder (MEMORY.md and one note a fact), and .claude rules, agents, "
          "commands and skills. project \"General\" is the global ~/.claude ones. No "
          "query or file: the list. query: the files holding every word. file: one whole.",
          _FILES_ARGS),
    _tool("write_note", "Write a note",
          "Save a note in this project's From Claude folder, marked as written by Claude. "
          "With append_to, add to the end of a note Claude wrote before instead; the "
          "user's own notes cannot be changed.",
          {"title": {"type": "string"},
           "body": {"type": "string", "description": "The text. Markdown unless markdown is false."},
           "markdown": {"type": "boolean", "description": "False to keep it as plain text (default true)."},
           "append_to": {"type": "integer", "description": "The id of a note Claude wrote, to add to."}},
          ("body",), read_only=False),
    # 3.19: append_to was all a session could do to a note of its own.
    _tool("edit_note", "Edit a note Claude wrote",
          "Change a note Claude wrote before: a piece of its text (old_text to new_text), its "
          "title, or all of its text (body). The user's own notes cannot be changed, and body "
          "is refused once the user has edited the note - change a piece then.",
          {"id": {"type": "integer", "description": "The note's id, e.g. 12 for note:12."},
           "old_text": {"type": "string", "description": "The text to replace, exactly as the note has it; it must be there once."},
           "new_text": {"type": "string", "description": "What takes its place; empty to delete it."},
           "body": {"type": "string", "description": "The whole new text, instead of old_text and new_text."},
           "title": {"type": "string", "description": "A new title."}},
          ("id",), read_only=False),
    _tool("add_todo", "Add a todo",
          "Add a todo to this project, marked as Claude's. It can link to a note and a turn.",
          {"text": {"type": "string", "description": "First line is the todo; more lines are details."},
           "note": {"type": "integer", "description": "A note id to link."},
           "turn": {"type": "integer", "description": "A turn id to link."}},
          ("text",), read_only=False),
    _tool("finish_todo", "Finish a todo",
          "Mark a todo done (or open again with done false).",
          {"id": {"type": "integer"},
           "done": {"type": "boolean", "description": "False to reopen (default true)."}},
          ("id",), read_only=False),
]

TOOL_NAMES = frozenset(t["name"] for t in TOOLS)

# The tools the user switched off (Settings › MCP, 3.13). The setting is
# `mcp_tools_off` in the notebook; Sijil copies it into this file beside
# instance.json, because SijilMCP never opens the database - it leaves these
# out of `tools/list`, even while Sijil is closed. Sijil refuses a call to one
# by the setting itself, so a session started before the change is held too.
OFF_FILE = "mcp.json"


def read_off(data: Path) -> frozenset[str]:
    try:
        off = json.loads((data / OFF_FILE).read_text(encoding="utf-8")).get("off") or []
    except (OSError, ValueError, AttributeError):
        return frozenset()
    return frozenset(str(x) for x in off if isinstance(x, str))


def write_off(data: Path, off: list[str]) -> None:
    try:
        (data / OFF_FILE).write_text(json.dumps({"off": sorted(set(off) & TOOL_NAMES)}), encoding="utf-8")
    except OSError:
        pass  # a read-only folder: the server still refuses the calls
