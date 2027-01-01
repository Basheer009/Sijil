"""Reading Claude Code's own session logs and filing the responses.

Claude Code keeps every conversation as an append-only `.jsonl` under
`~/.claude/projects/<mangled-cwd>/<session-id>.jsonl`, and prunes them after
`cleanupPeriodDays`. That is the same material this notebook exists to keep, so
rather than asking the user to copy responses out of the terminal by hand, this
module reads the logs directly and files what it finds.

**That directory is input only. Nothing here ever writes to it.**

What counts as one entry
------------------------
A *turn*: every text block Claude produced between one user prompt and the
next, joined. Grouping any finer would file "Let me check that file" as its own
note; grouping any coarser would glue a morning's work into one wall. Tool
calls are not text and never join the answer; since 3.4 a turn carries the
commands Claude ran and the agents it launched as *steps* beside it (with an
agent's report and each command's output, cut to its start and end), and the
model that answered. Other tool results - file reads, the bulk - are never read.
Since 3.20 the reading also counts the tokens of each message, once (`tokens`).

Speed
-----
The logs run to about a gigabyte. Two things keep a sync cheap:

1. A file whose size and mtime are what they were when it was last filed is
   never opened (3.4; before, a file no newer than its workspace's last sync).
   After the first run almost nothing is read at all - a full re-read of
   two gigabytes of logs takes about ten seconds.
2. Within a file, a line only reaches `json.loads` if a substring test says it
   could matter. Tool results are the bulk of the bytes - roughly two thirds of
   all lines, and by far the largest - and are skipped without parsing.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from . import logtail, media, tokens
from .db import slugify, turn_mark

# A turn shorter than this is narration ("Let me look at the tests first"),
# not a response worth keeping as its own note.
MIN_TURN_CHARS = 200

# Inside a turn, a text block shorter than this is the running commentary
# between tool calls - "Now I'll build. Starting with the data layer." Keeping
# it would file five lines of throat-clearing above every answer, which is
# exactly what the user's own hand-pasted notes leave out. The longest block
# always survives, so a turn is never emptied by this.
NARRATION_CHARS = 120


def claude_dir() -> Path:
    """Where Claude Code keeps its data, honouring the same override it does."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(override) if override else Path.home() / ".claude"


def projects_dir() -> Path:
    return claude_dir() / "projects"


def opened_dirs() -> list[str]:
    """Every folder Claude Code has been opened in, from its own config
    (`~/.claude.json`, or `.claude.json` in `CLAUDE_CONFIG_DIR`)."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    path = Path(override) / ".claude.json" if override else Path.home() / ".claude.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    projects = data.get("projects") if isinstance(data, dict) else None
    return [str(Path(p)) for p in projects] if isinstance(projects, dict) else []


def _folder_key(path: str) -> str:
    """A cwd and Claude's folder for it compare equal: every character that is
    not a letter or a digit is a dash in the folder name."""
    return re.sub(r"[^A-Za-z0-9]", "-", path).lower()


def _epoch(stamp: Any) -> float:
    """ISO-8601 with a `Z` into a POSIX timestamp; 0 when it is unreadable."""
    if not isinstance(stamp, str) or not stamp:
        return 0.0
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _is_prompt(record: dict[str, Any]) -> bool:
    """True for something the user actually typed, false for a tool result.

    Both arrive as `type: "user"`. A typed prompt carries either a plain string
    or text blocks; a tool result carries `tool_result` blocks. Getting this
    wrong loses no text - it only decides where one turn ends and the next
    begins.
    """
    content = record.get("message", {}).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    if isinstance(content, list):
        kinds = {b.get("type") for b in content if isinstance(b, dict)}
        return "text" in kinds and "tool_result" not in kinds
    return False


def _text_blocks(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    return "\n\n".join(
        b.get("text", "").strip() for b in content
        if isinstance(b, dict) and b.get("type") == "text" and b.get("text", "").strip()
    )


_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_COMMAND = re.compile(r"<command-name>(.*?)</command-name>", re.S)
_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
_TAG = re.compile(r"</?[a-z][\w-]*(?:\s[^>]*)?>")
_SUMMARY = re.compile(r"<summary>(.*?)</summary>", re.S)
_TOOL_USE_ID = re.compile(r"<tool-use-id>(.*?)</tool-use-id>", re.S)
_STATUS = re.compile(r"<status>(.*?)</status>", re.S)
_RESULT = re.compile(r"<result>(.*?)</result>", re.S)
_POINTER = re.compile(r"report was delivered to you", re.I)
_AGENT_MESSAGE = re.compile(r'<agent-message from="([^"]+)"')
# A message from another Claude session on this machine (3.5): who sent it,
# and what it says. The tag closes, but a half-written last line may not.
_PEER_MESSAGE = re.compile(r"<cross-session-message\b([^>]*)>(.*?)(?:</cross-session-message>|$)", re.S)
_PEER_NAME = re.compile(r'from-name="([^"]*)"')
_PEER_FROM = re.compile(r'\bfrom="([^"]*)"')

# The tools whose calls a turn keeps as steps. Claude Code called an agent
# `Task` before it called it `Agent`.
COMMAND_TOOLS = ("Bash", "PowerShell")
AGENT_TOOLS = ("Agent", "Task")
# A message to another Claude session, or to an agent of this one (3.5).
MESSAGE_TOOLS = ("SendMessage",)
# Kept whole up to here: a command line is short, an agent's prompt and
# report can run to pages.
STEP_CHARS = {"body": 20000, "report": 60000}
# A command's output keeps its start and its end - where a listing begins and
# where a build says how it went. Cut like this, a busy notebook's
# output takes about two thirds of the room it would whole.
OUTPUT_HEAD, OUTPUT_TAIL = 2500, 1500


def _command_output(record: dict[str, Any]) -> tuple[str, bool, str]:
    """`(tool_use_id, failed, output)` from a command's tool result."""
    result = record.get("toolUseResult")
    content = record.get("message", {}).get("content")
    if not isinstance(content, list) or not content:
        return "", False, ""
    first = content[0] if isinstance(content[0], dict) else {}
    if isinstance(result, dict) and "stdout" in result:
        out = str(result.get("stdout") or "").rstrip()
        err = str(result.get("stderr") or "").rstrip()
        text = "\n".join(part for part in (out, err) if part)
    elif first.get("is_error"):
        # A command that failed: "Exit code 1" and what it printed, as text.
        text = _text_blocks(first.get("content")) or str(first.get("content") or "")
        text = text.strip() if isinstance(text, str) else ""
    else:
        return "", False, ""
    text = text.replace("\r\n", "\n")
    if len(text) > OUTPUT_HEAD + OUTPUT_TAIL:
        cut = len(text) - OUTPUT_HEAD - OUTPUT_TAIL
        text = f"{text[:OUTPUT_HEAD]}\n… {cut:,} characters cut …\n{text[-OUTPUT_TAIL:]}"
    return str(first.get("tool_use_id") or ""), bool(first.get("is_error")), text


def _steps_in(content: Any, at: float) -> list[dict[str, Any]]:
    """The commands and agents in one assistant message, as steps."""
    out: list[dict[str, Any]] = []
    if not isinstance(content, list):
        return out
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        name, args = block.get("name"), block.get("input") or {}
        if not isinstance(args, dict):
            continue
        if name in COMMAND_TOOLS:
            body = str(args.get("command") or "")
            kind, tool = "command", name
        elif name in AGENT_TOOLS:
            body = str(args.get("prompt") or "")
            kind, tool = "agent", str(args.get("subagent_type") or "")
        elif name in MESSAGE_TOOLS:
            said = args.get("message")
            body = said if isinstance(said, str) else json.dumps(said, ensure_ascii=False)
            kind, tool = "message", str(args.get("to") or "")
        else:
            continue
        out.append({"id": block.get("id") or "", "kind": kind, "tool": tool,
                    "title": str(args.get("description") or args.get("summary") or "").strip(),
                    "body": body[:STEP_CHARS["body"]],
                    "background": bool(args.get("run_in_background")),
                    "status": "", "report": "", "output": "", "failed": False, "at": at})
    return out


def _agent_report(record: dict[str, Any]) -> tuple[str, str, str]:
    """`(tool_use_id, agent_id, report)` from an agent's tool result. One
    launched in the background has no report yet: it comes later, in a
    notification or a hand-back message, found by these two ids."""
    result = record.get("toolUseResult")
    content = record.get("message", {}).get("content")
    if not isinstance(result, dict) or not isinstance(content, list) or not content:
        return "", "", ""
    first = content[0] if isinstance(content[0], dict) else {}
    tool_id, agent_id = str(first.get("tool_use_id") or ""), str(result.get("agentId") or "")
    if result.get("status") == "async_launched":
        return tool_id, agent_id, ""
    handed = result.get("handbackReport")
    if isinstance(handed, dict):
        handed = handed.get("text")
    if isinstance(handed, str) and handed.strip():
        return tool_id, agent_id, handed.strip()
    text = _text_blocks(result.get("content")) or _text_blocks(first.get("content"))
    return tool_id, agent_id, "" if _POINTER.search(text[:300]) else text


def _message_result(record: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """`(tool_use_id, result)` of a tool result that is a SendMessage's:
    `success`, and where it went - or why it did not."""
    result = record.get("toolUseResult")
    content = record.get("message", {}).get("content")
    if not isinstance(result, dict) or "success" not in result or not isinstance(content, list) or not content:
        return "", {}
    first = content[0] if isinstance(content[0], dict) else {}
    return str(first.get("tool_use_id") or ""), result


def peer_message(text: str) -> tuple[str, str]:
    """`(sender, body)` of a message from another Claude session, or
    `("", "")` when the text is not one. The sender is its name (tidepool-87),
    else its address."""
    found = _PEER_MESSAGE.search(text or "")
    if not found:
        return "", ""
    attrs = found.group(1)
    name = _PEER_NAME.search(attrs) or _PEER_FROM.search(attrs)
    return (name.group(1).strip() if name else ""), found.group(2).strip()


def _handback_text(origin: dict[str, Any]) -> str:
    """An agent's report from its hand-back message. Newer Claude Code gives
    it bare (`handbackReportText`); older, only inside a framing paragraph,
    every line indented two spaces."""
    text = str(origin.get("handbackReportText") or "").strip()
    if text:
        return text
    body = str(origin.get("body") or "")
    marker = "The report follows:"
    if marker not in body:
        return ""
    lines = body.split(marker, 1)[1].lstrip("\n").split("\n")
    return "\n".join(line[2:] if line.startswith("  ") else line for line in lines).strip()


def clean_prompt(text: str) -> str:
    """What the user asked, as they would recognise it.

    A "user" message is not always typed. The harness injects system
    reminders into real prompts, a slash command arrives wrapped in
    `<command-name>` markup, and a background task reports back as a
    `<task-notification>` that nobody wrote. Shown raw, the response card
    says "you asked: <task-notification> <task-id>bx7y…".
    """
    text = _REMINDER.sub("", text or "").strip()
    if text.startswith("<task-notification>"):
        summary = _SUMMARY.search(text)
        return f"({summary.group(1).strip()})" if summary else "(a background task finished)"
    if "<cross-session-message" in text:
        # Who sent it and what it says: the turn that follows answers it.
        sender, body = peer_message(text)
        if not body:
            return "(a message from another Claude session)"
        return f"(Message from {sender or 'another Claude session'})\n\n{body}"
    command = _COMMAND.search(text)
    if command:
        args = _ARGS.search(text)
        return f"{command.group(1).strip()} {args.group(1).strip() if args else ''}".strip()
    if text.startswith("<local-command") or text.startswith("Caveat:"):
        return ""
    return _TAG.sub("", text).strip()


# A prompt is kept whole, up to a size no typed prompt reaches - a card shows
# two lines and opens to the rest. Before 2.4.1 the cut was 2,000.
PROMPT_CHARS = 20000

_IMAGE_SOURCE = re.compile(r"\[Image: source: ([^\]\n]+)\]")


def _prompt_images(content: Any, on_image: Callable[[str], Optional[dict[str, Any]]],
                   at: float) -> list[dict[str, Any]]:
    """The pictures pasted into one prompt, each handed to `on_image` to keep.

    Claude Code inlines a pasted image as a base64 block and, when it came from
    a file, says which one in the text (`[Image: source: C:\\...png]`), in the
    same order as the blocks. A tool result can carry images too - Playwright
    screenshots - but those are Claude's, not something the user showed it.
    """
    if not isinstance(content, list):
        return []
    sources = _IMAGE_SOURCE.findall(_text_blocks(content))
    out = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "image":
            continue
        src = block.get("source") or {}
        if src.get("type") != "base64" or not src.get("data"):
            continue
        stored = on_image(str(src["data"]))
        if not stored:
            continue
        path = sources[len(out)].strip() if len(out) < len(sources) else ""
        # No title: the card shows what was asked about it, which says more
        # than "Screenshot 2026-09-24 235408".
        out.append({**stored, "at": at, "source_path": path})
    return out


def _interesting(line: bytes) -> bool:
    """The cheap gate in front of `json.loads`.

    Tool results are most of the bytes in these files and can never be a prompt
    or a response, so they are rejected first and never parsed. The key spacing
    is not guaranteed, hence matching the key and the value separately rather
    than one literal.
    """
    if b'"toolUseResult"' in line:
        # Two tool results are worth reading: an agent's (its report) and a
        # command's (its output, since 3.4). File reads - the bulk - are not.
        # A failed command's result is only its error text.
        # And a message's (3.5): whether it went, and where.
        return (b'"agentId"' in line or b'"stdout"' in line or b'"success"' in line
                or b'"is_error":true' in line or b'"is_error": true' in line)
    return (b'"assistant"' in line or b'"user"' in line or b'"ai-title"' in line
            or b'"custom-title"' in line or b'"relocated"' in line
            or b"<task-notification>" in line or b"<agent-message" in line
            or b"<cross-session-message" in line)


class LogReader:
    """One session's log, read a line at a time into its turns.

    It can stop at any line and go on later (3.20.1): `session()` says what the
    log holds so far, the turn still open included, and changes nothing. What
    comes later may still belong to an older turn - an agent's report, a reply
    - so a turn's steps are the same objects every time, filled in as they are
    told. Whoever takes a session must not write into it.
    """

    def __init__(self, path: Path, min_chars: int = MIN_TURN_CHARS,
                 on_image: Optional[Callable[[str], Optional[dict[str, Any]]]] = None) -> None:
        self.path, self.min_chars, self.on_image = path, min_chars, on_image
        self.tail = logtail.Tail()
        # The first folder the log names, the one it says it moved to, and the
        # one whose logs it lies with, once a record names that.
        self.cwd = self.moved_to = self.at_home = self._last_cwd = ""
        # Claude's name for it, and the one it was given.
        self.title = self.named = self.branch = ""
        self.turns: list[dict[str, Any]] = []
        self.started_at = self.ended_at = 0.0
        self.models: dict[str, int] = {}
        self.count = tokens.Count(_epoch)
        # Pictures whose prompt got no answer worth filing.
        self.loose: list[dict[str, Any]] = []
        # The turn being read.
        self.buffer: list[str] = []
        self.prompt = ""
        self.images: list[dict[str, Any]] = []
        self.first_uuid = ""
        self.last_at = 0.0
        # The last thing said, which a turn's text leaves out when it is short,
        # and whether it was no answer but Claude Code's own error.
        self.last_text = ""
        self.last_failed = False
        self.model = ""
        # What Claude did since the prompt, and the model that answered. A step
        # is found again by its tool call's id when its report arrives - later in
        # the turn, or turns later for one that ran in the background.
        self.steps: list[dict[str, Any]] = []
        self.by_tool: dict[str, dict[str, Any]] = {}
        self.by_agent: dict[str, dict[str, Any]] = {}
        # Messages sent to other sessions, oldest first: a reply goes to the
        # latest one to its sender still waiting for one.
        self.sent: list[dict[str, Any]] = []
        self.answers: set[str] = set()

    def session(self) -> dict[str, Any]:
        """`{session_id, cwd, title, branch, turns, images, ...}`, as the log
        stands: its last turn is taken as if the log ended here."""
        last = self._turn() if self.buffer else None
        return {"session_id": self.path.stem, "cwd": self._ran_in(), "title": self.named or self.title,
                "branch": self.branch,
                "turns": [*self.turns, last] if last else list(self.turns),
                "images": list(self.loose) if last else [*self.loose, *self.images],
                "last_text": self.last_text, "last_failed": self.last_failed,
                "path": str(self.path), "models": self.models, "started_at": self.started_at,
                "ended_at": self.ended_at, "usage": self.count.usage, "start": self.count.start.found()}

    def _ran_in(self) -> str:
        """The folder the session belongs to (3.20.1). The first its log names,
        unless it went on in another: Claude's desktop app starts one in a
        scratch folder of its own, and when a folder is chosen moves the log to
        that folder's logs. The records from before still name the scratch."""
        home = self.path.parent.name.lower()
        for cwd in (self.cwd, self.moved_to, self.at_home):
            # A worktree inside a hidden folder is not where to file it.
            if cwd and _folder_key(cwd) == home and (
                    cwd == self.cwd or not is_internal(cwd) and home_of(cwd) == cwd):
                return cwd
        return self.cwd

    def _turn(self) -> Optional[dict[str, Any]]:
        """The turn being read, if it says anything.

        Two things happen here that the naive version got wrong. The blocks are
        filtered so the answer is not buried under the narration that preceded
        it, and the key is the turn's *first* message rather than its last -
        the last one changes every time a session in progress is appended to,
        which filed the same growing turn again under a new key on every sync.
        """
        kept = [b for b in self.buffer if len(b) >= NARRATION_CHARS] or [max(self.buffer, key=len)]
        text = "\n\n".join(kept).strip()
        if not text or len(text) < self.min_chars:
            return None
        return {
            "key": self.first_uuid or str(len(self.turns)),
            "at": self.last_at,
            "text": text,
            "prompt": self.prompt[:PROMPT_CHARS],
            "chars": len(text),
            "images": self.images,
            "steps": self.steps,
            "model": self.model,
        }

    def _close(self) -> None:
        """The next prompt came: the turn is done."""
        if not self.buffer:
            # Nothing answered yet. The harness often follows a prompt with
            # records of its own (hook output, reminders) that read as a second
            # prompt; the pictures still belong to the answer that comes next.
            # Steps with no answer at all belonged to a turn that said nothing.
            self.steps = []
            return
        turn = self._turn()
        if turn:
            self.turns.append(turn)
        else:
            self.loose.extend(self.images)
        self.images, self.buffer, self.steps = [], [], []
        self.first_uuid = self.model = ""

    def _replied(self, sender: str, address: str, body: str) -> None:
        """A message came in from another session: the reply to the last
        message sent there that has none yet. One that answers nothing is
        only the prompt of the turn it opens."""
        # A reply queued while Claude was busy arrives twice: queued, then
        # as the prompt it becomes.
        if not body or body in self.answers:
            return
        self.answers.add(body)
        for step in reversed(self.sent):
            if step["tool"] in (sender, address) and not step["report"]:
                step["report"] = body[:STEP_CHARS["report"]]
                return

    def _notified(self, text: str) -> None:
        """A background agent or command finished: its last word, and an
        agent's report, go to the step that launched it, whichever turn."""
        tool_id = _TOOL_USE_ID.search(text)
        step = self.by_tool.get(tool_id.group(1).strip()) if tool_id else None
        if step is None:
            return
        said = _SUMMARY.search(text) or _STATUS.search(text)
        step["status"] = said.group(1).strip() if said else ""
        result = _RESULT.search(text)
        # After a hand-back the result only points at it - never let that
        # replace the report itself.
        if result and result.group(1).strip() and not _POINTER.search(result.group(1)):
            step["report"] = result.group(1).strip()[:STEP_CHARS["report"]]

    def feed(self, line: bytes) -> None:
        """One line of the log. A malformed one is passed over."""
        if not _interesting(line) and not (self.count.start.open and b'"attachment"' in line):
            return
        try:
            record = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            return
        if not isinstance(record, dict):
            return
        self.count.record(record)
        if "toolUseResult" in record:
            if not record.get("isSidechain"):
                self._tool_result(record)
            return
        kind = record.get("type")
        if kind == "ai-title":
            self.title = record.get("aiTitle") or self.title
        elif kind == "custom-title":
            # /rename, and every session of the desktop app.
            self.named = str(record.get("customTitle") or "")
        elif kind == "relocated":
            self.moved_to = str(record.get("relocatedCwd") or "") or self.moved_to
        elif kind in ("attachment", "queue-operation"):
            self._queued(record, kind)
        elif kind in ("user", "assistant") and not record.get("isSidechain"):
            # A side chain is a sub-agent's conversation. They have files of
            # their own under `subagents/`, and inlining them here would file a
            # research agent's scratch work as the user's own notes.
            cwd = record.get("cwd")
            if cwd and cwd != self._last_cwd:
                self._last_cwd = cwd
                self.cwd = self.cwd or str(cwd)
                if not self.at_home and _folder_key(str(cwd)) == self.path.parent.name.lower():
                    self.at_home = str(cwd)
            if not self.branch and record.get("gitBranch"):
                self.branch = str(record["gitBranch"])
            stamp = _epoch(record.get("timestamp"))
            if stamp:
                self.started_at = self.started_at or stamp
                self.ended_at = stamp
            if kind == "user":
                self._user(record, stamp)
            else:
                self._assistant(record, stamp)

    def _tool_result(self, record: dict[str, Any]) -> None:
        tool_id, failed, output = _command_output(record)
        step = self.by_tool.get(tool_id)
        if step is not None and step["kind"] == "command":
            step["output"], step["failed"] = output, failed
            return
        tool_id, result = _message_result(record)
        step = self.by_tool.get(tool_id)
        if step is not None and step["kind"] == "message":
            said = str(result.get("display") or result.get("message") or "").strip()
            step["status"] = said.split("\n")[0][:300]
            step["failed"] = not result.get("success")
            # A message to an agent wakes it: what it reports
            # next answers the message, not its first task.
            pin = result.get("pin") if isinstance(result.get("pin"), dict) else {}
            agent = str(result.get("resumedAgentId") or pin.get("id") or "")
            if agent:
                self.by_agent[agent] = step
            return
        tool_id, agent_id, report = _agent_report(record)
        if tool_id in self.by_tool:
            if agent_id:
                self.by_agent[agent_id] = self.by_tool[tool_id]
            if report:
                self.by_tool[tool_id]["report"] = report[:STEP_CHARS["report"]]

    def _queued(self, record: dict[str, Any], kind: str) -> None:
        """A notification that arrived while Claude was mid-turn is queued, not
        a prompt: only the report is taken from it."""
        queued = (record.get("content") if kind == "queue-operation"
                  else (record.get("attachment") or {}).get("prompt"))
        if not isinstance(queued, str):
            return
        if queued.lstrip().startswith("<task-notification>"):
            self._notified(queued)
        elif "<cross-session-message" in queued:
            # A session's reply that came while Claude was busy.
            sender, body = peer_message(queued)
            address = _PEER_FROM.search(queued)
            self._replied(sender, address.group(1) if address else "", body)
        else:
            # A hand-back that came while Claude was busy.
            found = _AGENT_MESSAGE.match(queued.lstrip())
            step = self.by_agent.get(found.group(1)) if found else None
            report = _handback_text({"body": queued}) if step is not None else ""
            if step is not None and report:
                step["report"] = report[:STEP_CHARS["report"]]

    def _user(self, record: dict[str, Any], stamp: float) -> None:
        content = record.get("message", {}).get("content")
        said = _text_blocks(content)
        if said.startswith("<task-notification>"):
            self._notified(said)
        origin = record.get("origin")
        handback = origin if isinstance(origin, dict) and origin.get("handback") else None
        if (isinstance(origin, dict) and origin.get("kind") == "peer" and not handback
                and origin.get("body")):
            self._replied(str(origin.get("name") or ""), str(origin.get("from") or ""),
                          str(origin.get("body") or "").strip())
        if handback and str(handback.get("from") or "") in self.by_agent:
            # Newer Claude Code hands an agent's report back as a
            # message of its own; the notification then only says so.
            report = _handback_text(handback)
            if report:
                self.by_agent[str(handback["from"])]["report"] = report[:STEP_CHARS["report"]]
        if record.get("isMeta") and not handback:
            # Claude Code names the file a pasted image came from in a
            # record of its own, after the prompt. It is not a prompt:
            # read as one, it replaced the question on the card with
            # "[Image: source: C:\...png]".
            named = _IMAGE_SOURCE.findall(said)
            if named and not _IMAGE_SOURCE.sub("", said).strip():
                unnamed = [i for i in self.images if not i["source_path"]]
                for image, source in zip(unnamed, named):
                    image["source_path"] = source.strip()
                return
        if not _is_prompt(record):
            return
        self._close()
        self.prompt = clean_prompt(said)
        if handback:
            # Not the user: the card says whose report it was.
            who = self.by_agent.get(str(handback.get("from") or ""), {}).get("title")
            self.prompt = f'(Agent "{who}" reported back)' if who else "(an agent reported back)"
        if self.on_image:
            self.images = self.images + _prompt_images(content, self.on_image, stamp)

    def _assistant(self, record: dict[str, Any], stamp: float) -> None:
        message = record.get("message", {})
        for step in _steps_in(message.get("content"), stamp):
            self.steps.append(step)
            if step["id"]:
                self.by_tool[step["id"]] = step
            if step["kind"] == "message":
                self.sent.append(step)
        answered_by = str(message.get("model") or "")
        if answered_by and not answered_by.startswith("<"):
            # `<synthetic>` is the harness speaking, not a model.
            self.model = answered_by
            self.models[answered_by] = self.models.get(answered_by, 0) + 1
        text = _text_blocks(message.get("content"))
        if text:
            self.buffer.append(text)
            if not self.first_uuid:
                self.first_uuid = record.get("uuid") or ""
            self.last_at = stamp or self.last_at
            self.last_text, self.last_failed = text, bool(record.get("isApiErrorMessage"))


def read_session(path: Path, min_chars: int = MIN_TURN_CHARS,
                 on_image: Optional[Callable[[str], Optional[dict[str, Any]]]] = None
                 ) -> dict[str, Any]:
    """One session file, whole, as `LogReader.session` gives it.

    Never raises on a malformed line: these files are appended to while they
    are read, so the last line is routinely half-written.

    With `on_image`, the pictures in each prompt are kept as they are read -
    written to disk straight away, so a gigabyte of logs never sits in memory
    as base64 - and a turn carries the ones its prompt showed. `images` holds
    those whose prompt got no answer worth filing.
    """
    reader = LogReader(path, min_chars, on_image)
    try:
        with path.open("rb", buffering=logtail.BUFFER) as handle:
            for line in reader.tail.lines(handle):
                reader.feed(line)
    except OSError:
        return LogReader(path).session()
    return reader.session()


# The logs of the sessions at work, each where its reading stopped (3.20.1): a
# sync of a session that goes on reads what was added, not the 20 MB before it.
# Only a sync reads on, and it holds BUSY.
_open_logs: dict[str, tuple[float, LogReader]] = {}
# Seconds since a log was last written to: a session quiet for longer is let
# go, and read whole once should it go on.
_AT_WORK = 3600


def read_on(path: Path, afresh: bool = False) -> dict[str, Any]:
    """The session of a log a sync may have read before, with what was added
    since. The same as reading it whole, which it does when it cannot tell.
    Raises OSError when the log cannot be read now."""
    _, reader = _open_logs.pop(str(path), (0.0, None))
    with path.open("rb", buffering=logtail.BUFFER) as handle:
        written = os.fstat(handle.fileno()).st_mtime
        if reader is None or afresh or not reader.tail.follows(handle):
            reader = LogReader(path, on_image=_keep_image)
        for line in reader.tail.lines(handle):
            reader.feed(line)
    _open_logs[str(path)] = (written, reader)
    for quiet in [p for p, (at, _) in _open_logs.items() if time.time() - at > _AT_WORK]:
        del _open_logs[quiet]
    return reader.session()


def _keep_image(data: str) -> Optional[dict[str, Any]]:
    try:
        return media.store_base64(data)
    except (media.MediaProblem, OSError):
        return None


def _label_for(cwd: str, folder: str) -> str:
    """A human name for a workspace.

    The folder name is Claude Code's own mangling of the path, where `-` stands
    for both a separator and a literal hyphen, so it cannot be reversed. The
    `cwd` recorded inside the session is exact and wins whenever it is there.
    """
    if is_scratch(cwd):
        return NO_FOLDER
    if cwd:
        return Path(cwd).name or cwd
    return re.sub(r"^[A-Za-z]--", "", folder).split("-")[-1] or folder


NO_FOLDER = "Claude desktop, no folder"


def is_scratch(cwd: str) -> bool:
    """A folder Claude's desktop app made for a session started without one
    (`%APPDATA%\\Claude\\scratch-workspaces\\...\\scratch-2026-12-28-0a1b2c`).
    There is one for each session, so they share a project: one named after
    each would fill the sidebar with names nobody gave."""
    return "scratch-workspaces" in cwd.replace("\\", "/").lower().split("/")


# A git worktree Claude Code made for a session (`claude --worktree`, a todo
# given to Claude to change files): `<folder>\\.claude\\worktrees\\<name>`.
_WORKTREE = re.compile(r"^(.+?)[\\/]\.claude[\\/]worktrees[\\/][^\\/]+", re.I)
_WORKTREE_LOGS = re.compile(r"--claude-worktrees-.+$", re.I)


def home_of(cwd: str) -> str:
    """The folder a session belongs to: a worktree's is the one it is a copy
    of (4.0). Everything else is its own."""
    found = _WORKTREE.match(cwd or "")
    return found.group(1) if found else cwd


def home_logs(folder: str) -> str:
    """The same of Claude's own name for a folder of logs."""
    return _WORKTREE_LOGS.sub("", folder)


def is_internal(cwd: str, folder: str = "") -> bool:
    """True for a workspace that belongs to tooling rather than to the user.

    Plugins run their own headless Claude sessions and keep them beside the
    user's: claude-mem's observer alone accounts for 302 of the 484 session
    files here, and filing its chatter as notes would bury a year of real work
    under it. The rule is the convention rather than a blocklist - tools hide
    their state in a dot-directory, so any path segment starting with `.` is
    tooling. In the mangled folder name a dot became a second dash, which is
    the same signal for a file whose `cwd` could not be read.

    A worktree in a project's `.claude` is the project at work, not a tool.
    """
    if cwd:
        return any(part.startswith(".") and len(part) > 1 for part in Path(home_of(cwd)).parts)
    return "--" in re.sub(r"^[A-Za-z]--", "", home_logs(folder))


def _walk(root: Path, skip: Callable[[str], bool] = lambda folder: False) -> list[tuple[Path, Path, float, int]]:
    """Every top-level session file as `(folder, path, mtime, size)`, without
    the folders `skip` names.

    Top level only: `subagents/` holds sub-agent logs and plugins keep their own
    conversations in sibling folders, and neither is what the user said.
    """
    out: list[tuple[Path, Path, float, int]] = []
    if not root.is_dir():
        return out
    for folder in sorted(root.iterdir()):
        if skip(folder.name) or not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.jsonl")):
            try:
                stat = path.stat()
                out.append((folder, path, stat.st_mtime, stat.st_size))
            except OSError:
                continue
    return out


def _changed(logged: dict[str, tuple[int, float]], path: Path, mtime: float, size: int,
             link: dict[str, Any]) -> bool:
    """Whether a session log needs reading. A log filed before knows its size
    and mtime; one never filed falls back to its workspace's last sync."""
    known = logged.get(path.stem)
    if known is not None:
        return known != (size, mtime)
    return mtime > float(link.get("last_sync") or 0)


def peek_cwd(path: Path, lines: int = 40) -> str:
    """The folder a session ran in, from the first records of its log -
    without reading the rest of it."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for _, line in zip(range(lines), handle):
                if '"cwd"' not in line:
                    continue
                try:
                    cwd = json.loads(line).get("cwd")
                except ValueError:
                    continue
                if isinstance(cwd, str) and cwd:
                    return cwd
    except OSError:
        pass
    return ""


def _by_folder(links: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Claude's name for a folder -> the linked folder. One whose sessions had
    their logs carried to another's is only a guess at that name."""
    out: dict[str, str] = {}
    for cwd, link in links.items():
        name = link["folder"]
        own = _folder_key(cwd) == name.lower()
        if name and (name not in out or own and _folder_key(out[name]) != name.lower()):
            out[name] = cwd
    return out


def survey(db: Any, rescan_all: bool = False) -> dict[str, Any]:
    """What is on disk and how much of it is new - without writing anything.

    A file that has not changed since its workspace last synced is counted but
    not read, which is what makes this cheap enough to run on every launch.
    Nor is a file in a workspace that is switched off: claude-mem's observer
    keeps thousands of logs that are never filed, so they never stop looking new,
    and reading them all made the sessions panel take 9 s to open (3.6).
    Only its folder is learnt, from the start of one log.
    """
    root = projects_dir()
    if not root.is_dir():
        return {"root": str(root), "exists": False, "workspaces": [],
                "new_responses": 0, "new_sessions": 0, "read": 0}

    links = db.session_links()
    by_folder = _by_folder(links)
    logged = db.claude_session_files()
    buckets: dict[str, dict[str, Any]] = {}
    read_count = 0
    peeked: dict[str, str] = {}

    for folder, path, mtime, size in _walk(root):
        # Before the file is opened, the only key available is the folder, so a
        # workspace is provisionally keyed by it and merged onto its real `cwd`
        # once one is read. In practice a folder maps to exactly one cwd.
        logs = home_logs(folder.name)
        guess = by_folder.get(logs, "")
        link = links.get(guess, {})
        off = not int(link.get("linked", 0 if is_internal(guess, logs) else 1))
        fresh = not off and (rescan_all or _changed(logged, path, mtime, size, link))
        if off and not guess:
            if logs not in peeked:
                peeked[logs] = home_of(peek_cwd(path))
            guess = peeked[logs]

        if fresh:
            session = read_session(path)
            read_count += 1
            cwd = home_of(session["cwd"]) or guess or str(folder)
            label = _label_for(home_of(session["cwd"]), logs)
            title = session["title"]
            prefix = f"claude:{session['session_id']}:"
            known = db.response_keys(prefix)
            buried = db.tombstoned_keys(prefix)
            # Counted the way sync will act, or the panel offers a number of
            # new responses that the sync it triggers then declines to file.
            new = sum(1 for t in session["turns"]
                      if prefix + str(t["key"]) not in buried
                      and prefix + str(t["key"]) not in known)
            seen = len(session["turns"])
        else:
            cwd = guess or str(folder)
            label = link.get("label") or _label_for(guess, logs)
            title, new, seen = "", 0, 0

        link = links.get(cwd) or (link if _folder_key(guess) == _folder_key(cwd) else {})
        internal = is_internal(cwd, logs)
        bucket = buckets.setdefault(cwd, {
            "cwd": cwd,
            "folder": logs,
            "label": link.get("label") or label,
            "project_id": link.get("project_id"),
            "internal": internal,
            # A tooling workspace starts off. It is still listed, so turning it
            # on is one click, but it is never synced by accident.
            "linked": int(link.get("linked", 0 if internal else 1)),
            "sessions": 0, "read": 0, "responses": 0, "new_responses": 0,
            "new_sessions": 0, "latest": 0.0, "titles": [],
        })
        bucket["sessions"] += 1
        bucket["read"] += 1 if fresh else 0
        bucket["responses"] += seen
        bucket["new_responses"] += new
        bucket["new_sessions"] += 1 if new else 0
        bucket["latest"] = max(bucket["latest"], mtime)
        if title and len(bucket["titles"]) < 6:
            bucket["titles"].append(title)

    # An unlinked workspace still gets a project guess, so the review panel can
    # offer "add to tidepool" rather than only "create a project".
    by_slug = {p["slug"]: p for p in db.projects(include_archived=True)}
    for bucket in buckets.values():
        bucket["stored"] = int(db.scalar(
            "SELECT COUNT(*) FROM responses WHERE project_id = ? AND origin = 'claude'",
            (bucket["project_id"],)) if bucket["project_id"] else 0)
        match = by_slug.get(slugify(bucket["label"]))
        bucket["suggested_project_id"] = bucket["project_id"] or (match["id"] if match else None)
        bucket["suggested_name"] = (match or {}).get("name", "")

    # Every folder Claude Code was ever opened in, not only those with logs
    # left: it deletes a session log after 30 days (`cleanupPeriodDays`), and
    # a folder whose logs are all gone still has its docs to link.
    filed = {_folder_key(c) for c in buckets} | {_folder_key(w["folder"]) for w in buckets.values()}
    for cwd in opened_dirs():
        if _folder_key(cwd) in filed:
            continue
        filed.add(_folder_key(cwd))
        link = links.get(cwd, {})
        project_id = link.get("project_id")
        buckets[cwd] = {
            "cwd": cwd, "folder": "", "label": link.get("label") or _label_for(cwd, ""),
            "project_id": project_id, "internal": is_internal(cwd, ""), "nologs": True,
            "linked": int(link.get("linked", 0)), "sessions": 0, "read": 0, "responses": 0,
            "new_responses": 0, "new_sessions": 0, "latest": 0.0, "titles": [],
            "stored": 0, "suggested_project_id": project_id, "suggested_name": "",
        }

    workspaces = sorted(buckets.values(), key=lambda w: w["latest"], reverse=True)
    return {
        "root": str(root),
        "exists": True,
        "read": read_count,
        "workspaces": workspaces,
        "new_responses": sum(w["new_responses"] for w in workspaces if w["linked"]),
        "new_sessions": sum(w["new_sessions"] for w in workspaces if w["linked"]),
    }


# A sync and a move of a project (`relocate`, 3.19) never run at once.
BUSY = threading.RLock()


def sync(db: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    with BUSY:
        return _sync(db, *args, **kwargs)


def count_tokens(db: Any, progress: Callable[[int, int], None] = lambda done, total: None) -> int:
    """Count the tokens of the sessions filed before Sijil did (3.20), the
    newest first. Beside everything else: the lock is held for one log at a
    time, and a sync that reads a log meanwhile has counted it itself."""
    counted = 0
    paths = db.uncounted_sessions()
    for done, (sid, path) in enumerate(paths):
        progress(done, len(paths))
        log = Path(path)
        try:
            found = tokens.count_log(log, _epoch)
        except OSError:
            continue                    # Claude Code has deleted it
        usage = {**tokens.of_agents(log, _epoch), **found.usage}
        with BUSY, db.batch() as conn:
            if not db.token_counted(sid):
                db.set_token_use(conn, sid, usage, found.start.found())
                counted += 1
        time.sleep(0.005)
    return counted


def _one_each(files: list[tuple[Path, Path, float, int]], paths: dict[str, str]) -> list[tuple[Path, Path, float, int]]:
    """One log for each session. A conversation copied to another folder
    (3.19) keeps its id, and both logs were read again at every sync, each
    looking changed after the other. The one last written speaks for both;
    of two the same age, the one filed before."""
    best: dict[str, tuple[Path, Path, float, int]] = {}
    for f in files:
        had = best.get(f[1].stem)
        if had is None or (f[2], str(f[1]) == paths.get(f[1].stem)) > (had[2], str(had[1]) == paths.get(f[1].stem)):
            best[f[1].stem] = f
    return list(best.values())


def _sync(
    db: Any,
    only: Optional[list[str]] = None,
    create_missing: bool = True,
    rescan_all: bool = False,
    progress: Optional[Callable[..., None]] = None,
) -> dict[str, Any]:
    """File every new response into its project. Returns what it did.

    Skipping is by `source_key`, so running this twice over is a no-op and a
    session that grew since the last run contributes only its new turns.

    Sync only ever *adds*. It never deletes a response and never moves one:

    - A session file that disappears from ``~/.claude/projects`` takes nothing
      with it. What was filed is filed.
    - A response moved to another project stays there: an existing key is
      updated in place, never re-inserted.
    - A response the user has deleted leaves a tombstone behind, and a
      tombstoned key is skipped rather than filed again.

    What it does update is the text of a turn that is still being written -
    the session this runs inside grows between syncs - and the prompt of a row
    filed before prompts were kept, which a rescan fills in.

    The pictures a prompt showed are filed into Media beside the response,
    linked to it. `progress(phase=, done=, total=, label=)` is told how far
    the reading has got - the launch screen draws it.
    """
    report_to = progress or (lambda **_: None)
    root = projects_dir()
    if not root.is_dir():
        return {"created": 0, "updated": 0, "skipped": 0, "workspaces": [], "sessions": 0,
                "missing": True,
                "error": f"No Claude Code sessions on this computer yet: Claude Code keeps them in {root}, "
                         "and it is not there. Use Claude Code once, then sync."}

    follow_moves(db)
    keep_output = bool(db.settings().get("keep_command_output", True))
    links = db.session_links()
    before = db.claude_session_logs()
    logged = {sid: (int(r["size"]), float(r["mtime"])) for sid, r in before.items()}
    wanted = set(only) if only else None
    # The Claude folders the wanted workspaces are kept in: a project's own
    # refresh reads only those. It read every log on the machine to keep one
    # folder's - 8 s, most of it claude-mem's observer (3.6).
    wanted_folders = None if wanted is None else (
        {links[c]["folder"] for c in wanted if c in links and links[c]["folder"]}
        | {_folder_key(c) for c in wanted})

    # Group the session files by workspace first: one workspace is then one
    # project resolution, one transaction and one `last_sync` update.
    grouped: dict[str, dict[str, Any]] = {}
    by_folder = _by_folder(links)

    def off(folder: str) -> bool:
        """Deliberately ignored - its logs are not even listed. A tooling
        folder with no link yet is off too: claude-mem's observer keeps
        thousands of logs, and every launch read them all only to drop them
        (3.5 s)."""
        folder = home_logs(folder)
        if wanted_folders is not None:
            return folder not in wanted_folders and folder.lower() not in wanted_folders
        guess = by_folder.get(folder, "")
        return not int(links.get(guess, {}).get("linked", 0 if is_internal(guess, folder) else 1))

    files = _one_each(_walk(root, off), {sid: r["path"] for sid, r in before.items()})
    for done, (folder, path, mtime, size) in enumerate(files):
        logs = home_logs(folder.name)
        guess = by_folder.get(logs, "")
        link = links.get(guess, {})
        report_to(phase="read", done=done, total=len(files),
                  label=link.get("label") or _label_for("", logs))
        if not rescan_all and not _changed(logged, path, mtime, size, link):
            continue

        try:
            session = read_on(path, afresh=rescan_all)
        except OSError:
            continue        # held by something just now: the next sync tries again
        session["size"], session["mtime"] = size, mtime
        # Its agents wrote logs of their own. A message in both is the session's.
        session["usage"] = {**tokens.of_agents(path, _epoch), **session["usage"]}
        if not keep_output:
            # In copies: the reader goes on with its own.
            session["turns"] = [{**turn, "steps": [{**found, "output": ""} for found in turn["steps"]]}
                                for turn in session["turns"]]
        # A worktree's session is its project's, and is kept under its folder:
        # what it used is counted there, and a move takes it along.
        session = {**session, "cwd": home_of(session["cwd"])}
        cwd = session["cwd"] or guess or str(folder)
        link = links.get(cwd) or (link if _folder_key(guess) == _folder_key(cwd) else {})
        if wanted is not None and cwd not in wanted:
            continue
        if wanted is None and not int(link.get(
                "linked", 0 if is_internal(cwd, logs) else 1)):
            continue

        bucket = grouped.setdefault(cwd, {
            "cwd": cwd, "folder": logs,
            "label": link.get("label") or _label_for(session["cwd"], logs),
            "project_id": link.get("project_id"), "sessions": [], "latest": 0.0,
        })
        bucket["sessions"].append(session)
        bucket["latest"] = max(bucket["latest"], mtime)

    created = updated = skipped = pictures = 0
    moved: list[tuple[str, str]] = []
    report: list[dict[str, Any]] = []
    now = time.time()
    report_to(phase="file", done=0, total=len(grouped), label="")

    for step, (cwd, bucket) in enumerate(grouped.items()):
        report_to(phase="file", done=step, total=len(grouped), label=bucket["label"])
        turns_here = sum(len(s["turns"]) for s in bucket["sessions"])
        project_id = bucket["project_id"]
        if project_id and not db.project(int(project_id)):
            project_id = None       # its project has been deleted since
        if not project_id:
            existing = db.project_by_slug(slugify(bucket["label"]))
            if existing:
                project_id = int(existing["id"])
            elif create_missing:
                # No description: where its sessions come from is read from
                # its links every time, so a moved folder cannot leave it stale.
                project_id = int(db.create_project(bucket["label"])["id"])
            else:
                skipped += turns_here
                continue

        for session in bucket["sessions"]:
            was = before.get(session["session_id"])
            # Its log is no longer where it was, or never was with the folder
            # it is filed under. A copy that goes on is another matter: the
            # first is still there, and keeps its turns.
            if was and was["cwd"] and was["cwd"] != cwd and (
                    was["path"] == session["path"] or not os.path.exists(was["path"])):
                moved.append((session["session_id"], was["cwd"]))
                db.follow_session(session["session_id"], was["cwd"], cwd, int(project_id), {
                    i["sha"] for i in [*session["images"], *(i for t in session["turns"] for i in t["images"])]})

        made = grown = shown = 0
        with db.batch() as conn:
            def show(images: list[dict[str, Any]], response_id: Optional[int]) -> None:
                nonlocal shown
                for image in images:
                    _, new = db.add_media(
                        int(project_id), image, origin="claude",
                        source_path=image["source_path"], occurred_at=image["at"],
                        response_id=response_id, conn=conn)
                    shown += 1 if new else 0

            for session in bucket["sessions"]:
                prefix = f"claude:{session['session_id']}:"
                # What the log said of a turn the last time is in the notebook
                # already, or was deleted there: only the others are looked at.
                turns = [(prefix + str(turn["key"]), turn, turn_mark(turn)) for turn in session["turns"]]
                news = [t for t in turns if rescan_all or db.turns_filed.get(t[0]) != t[2]]
                skipped += len(turns) - len(news)
                known = db.response_keys(prefix, [key for key, _, _ in news]) if news else {}
                buried = db.tombstoned_keys(prefix) if news else set()
                show(session.get("images", []), None)
                models = session.get("models") or {}
                db.upsert_claude_session(
                    conn, session_id=session["session_id"], cwd=session["cwd"] or cwd,
                    title=session["title"] or "", branch=session["branch"] or "",
                    model=max(models, key=models.get) if models else "",
                    models=",".join(sorted(models, key=models.get, reverse=True)),
                    started_at=session.get("started_at") or 0.0,
                    ended_at=session.get("ended_at") or 0.0, path=session["path"],
                    size=session.get("size", 0), mtime=session.get("mtime", 0.0))
                db.set_token_use(conn, session["session_id"], session["usage"], session["start"])
                for key, turn, mark in news:
                    db.turns_filed[key] = mark
                    if key in buried:
                        # Deleted here on purpose. The transcript still holds it
                        # and always will, so without this it would come back on
                        # every single sync.
                        skipped += 1
                        continue
                    if key in known:
                        chars, has_prompt = known[key]
                        # The session this runs inside is still being written
                        # to: its last turn gets longer between syncs, and the
                        # response follows it rather than holding half an answer,
                        # and is of the time that answer ended.
                        if turn["chars"] > chars:
                            conn.execute(
                                "UPDATE responses SET body = ?, char_count = ?, occurred_at = ?, updated_at = ?"
                                " WHERE source_key = ? AND source_key != ''",
                                (turn["text"], turn["chars"], turn["at"] or now, now, key))
                            grown += 1
                        elif not has_prompt and turn["prompt"]:
                            conn.execute("UPDATE responses SET prompt = ?"
                                         " WHERE source_key = ? AND source_key != ''",
                                         (turn["prompt"], key))
                        else:
                            skipped += 1
                        rid = db.response_id_for(key, conn)
                        if rid:
                            db.set_response_steps(conn, rid, turn.get("model", ""),
                                                  turn.get("steps", []))
                        if turn.get("images"):
                            show(turn["images"], rid)
                        continue
                    cur = conn.execute(
                        "INSERT OR IGNORE INTO responses(project_id, body, prompt, session,"
                        " source_key, origin, char_count, occurred_at, created_at, updated_at)"
                        " VALUES (?,?,?,?,?,'claude',?,?,?,?)",
                        (int(project_id), turn["text"], turn["prompt"],
                         session["title"] or "", key, turn["chars"],
                         turn["at"] or now, now, now))
                    made += 1
                    known[key] = (turn["chars"], bool(turn["prompt"]))
                    rid = int(cur.lastrowid) if cur.rowcount else db.response_id_for(key, conn)
                    if rid:
                        db.set_response_steps(conn, rid, turn.get("model", ""),
                                              turn.get("steps", []))
                    if turn.get("images"):
                        show(turn["images"], rid)

        db.upsert_session_link(
            cwd, folder=bucket["folder"], label=bucket["label"],
            project_id=int(project_id), linked=1,
            last_sync=bucket["latest"], last_seen=now,
        )
        created += made
        updated += grown
        pictures += shown
        if made or grown or shown or any(s["session_id"] == sid for sid, _ in moved for s in bucket["sessions"]):
            project = db.project(int(project_id))
            report.append({
                "cwd": cwd, "label": bucket["label"], "project_id": int(project_id),
                "project": project["name"] if project else bucket["label"],
                "created": made, "updated": grown, "images": shown,
            })

    for was in {cwd for _, cwd in moved}:
        db.leave_folder(was, forget=is_scratch(was))
    report.sort(key=lambda r: r["created"], reverse=True)
    report_to(phase="done", done=len(grouped), total=len(grouped), label="")
    return {"created": created, "updated": updated + len(moved), "skipped": skipped, "images": pictures,
            "workspaces": report,
            "sessions": sum(len(b["sessions"]) for b in grouped.values())}


def follow_moves(db: Any) -> list[dict[str, Any]]:
    """Catch up with project folders that were moved or renamed.

    A move (by hand, or by a tool) rewrites a link's `cwd`
    but leaves its label, and the project named after the old folder kept
    the old name (`demo`, sitting in a folder now called `demo2`). A label is
    always the folder's name - nothing lets the user set one - so a label
    that differs from an existing folder's name means the folder moved. The
    project follows when it still has the old name; one the user renamed
    keeps theirs, and the header offers the new one (`folder_moves`)."""
    moved = []
    offers = dict(db.settings().get("folder_moves") or {})
    for cwd, link in db.session_links().items():
        name, old = Path(cwd).name, link.get("label") or ""
        if not name or not old or name == old or is_internal(cwd) or is_scratch(cwd) or not os.path.isdir(cwd):
            continue
        db.upsert_session_link(cwd, label=name)
        project = db.project(int(link["project_id"])) if link.get("project_id") else None
        # Its own slug is free to it: a folder moved back takes its first name.
        taken = db.project_by_slug(slugify(name))
        if project and project["name"] == old and (not taken or taken["id"] == project["id"]):
            db.update_project(int(project["id"]), name=name)
        elif project and project["name"] != name:
            offers[str(project["id"])] = name
        moved.append({"cwd": cwd, "from": old, "to": name,
                      "project_id": project["id"] if project else None})
    if moved:
        db.set_settings({"folder_moves": offers})
    return moved


def set_link(db: Any, cwd: str, project_id: Optional[int], linked: bool = True,
             label: str = "") -> dict[str, Any]:
    """Point one workspace at a project, or switch it off entirely."""
    fields: dict[str, Any] = {"linked": 1 if linked else 0}
    if label:
        fields["label"] = label
    if project_id is not None:
        fields["project_id"] = int(project_id) or None
    return db.upsert_session_link(cwd, **fields)


# ── the sessions open right now (3.6) ──────────────────────────────────────
def _process_started(pid: int) -> Optional[int]:
    """When a running process started, as a Windows FILETIME (100 ns since
    1601) - None when no such process is running. Elsewhere, 0 for one that
    is running: there is nothing to compare."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except OSError:
            return None
        return 0
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
            return None                                  # 259 = STILL_ACTIVE
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return 0
        return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
    finally:
        kernel.CloseHandle(handle)


def live_sessions() -> list[dict[str, Any]]:
    """The Claude Code sessions open on this machine now, from the file each
    keeps while it runs (`~/.claude/sessions/<pid>.json`: its id, folder,
    name, and busy, idle or waiting). A file whose process is gone - or whose pid a new
    process took, by its start time - is left behind by a crash: not live.
    Tooling sessions (claude-mem's observer, in a dot-folder) are not the
    user's and are left out, the way the sessions panel starts them off."""
    folder = claude_dir() / "sessions"
    out: list[dict[str, Any]] = []
    if not folder.is_dir():
        return out
    for path in folder.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            pid = int(data.get("pid") or path.stem)
        except (OSError, ValueError, TypeError):
            continue
        cwd = str(data.get("cwd") or "")
        if not data.get("sessionId") or is_internal(cwd):
            continue
        started = _process_started(pid)
        if started is None:
            continue
        want = str(data.get("procStart") or "")
        # FILETIMEs of the same moment agree to within a tick or two.
        if started and want.isdigit() and abs(started - int(want)) > 10_000_000:
            continue
        out.append({
            "pid": pid, "session_id": str(data["sessionId"]), "cwd": cwd,
            "name": str(data.get("name") or ""), "named": data.get("nameSource") not in (None, "derived"),
            # `waiting` (seen 21 Dec, Claude Code 2.1.353) while a question
            # is open - `waitingFor` says which, "permission prompt" so far.
            # Read as idle until 3.18, so a session asking leave looked done.
            "status": str(data.get("status") or ""), "kind": str(data.get("kind") or ""),
            "waiting_for": str(data.get("waitingFor") or "") if data.get("status") == "waiting" else "",
            "started_at": float(data.get("startedAt") or 0) / 1000,
            "updated_at": float(data.get("statusUpdatedAt") or data.get("updatedAt") or 0) / 1000,
            "version": str(data.get("version") or ""),
        })
    # The ones that need the user first, then the ones working.
    rank = {"waiting": 0, "busy": 1}
    out.sort(key=lambda s: (rank.get(s["status"], 2), -s["updated_at"]))
    return out
