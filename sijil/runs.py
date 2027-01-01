"""A todo given to Claude (4.0): a Claude Code session of its own, in the
background, in the project's folder.

Claude Code runs it, not Sijil: `claude --bg` hands it to a service of its
own and answers at once, so a run outlives Sijil, shows in `claude agents`,
and can be opened in a terminal and talked to. What Sijil does is start it,
ask how it is, and read its answer from the session's log. What was tried to
learn all this is in docs/PLAN-4.0.md; in short (Claude Code 2.1.358):

- `claude --bg ... < words` prints `backgrounded · <id> · <name>`. In a folder
  nobody trusted it prints *Workspace not trusted* and stops. Sijil says so;
  trusting a folder is the user's to do.
- `claude agents --json --all` says how each is: `state` is `working`,
  `blocked` (with `status` `waiting`, a question waits and `waitingFor` names
  it; with `idle`, it answered and its answer ends with a question), `done`,
  `failed` (it answered that it could not) or `stopped`. 0.2 s a time, so it is asked when
  the session's own small file (`sessions/<pid>.json`) changed, not on a clock.
- Going on with one: `claude stop`, then `--bg --resume <session>` with **no
  flags**: it wakes with the ones it was started with, what it may do
  included. With flags, Claude Code starts a copy instead.
- `claude rm` takes it off Claude Code's list. Its conversation stays, and so
  does a worktree with changes.

What a run may do (`mode`):

- `look`: the tools that read, and no others. Not `plan` mode, in which a
  shell command can still write.
- `change`: a git worktree of its own - a copy of the last commit - where
  edits are free and every other command waits for the user. Sijil never
  merges, commits or pushes.

Nothing here runs a model but `start` and `go_on`, each on a click. No
database, no HTTP.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from . import children, claudecli, sessions
from .config import DATA_DIR

TIMEOUT = 45
LOOK = "Read,Glob,Grep"
CHANGE = "Read,Glob,Grep,Edit,Write,Bash"
MODES = ("look", "change")
# A run is open until its answer is in, or it ended without one.
OPEN = ("working", "asks")
AT_ONCE = 3
MAX_WORDS = 60_000
_WORKTREE = re.compile(r"todo-\d+(?:-\d+)?")


class RunProblem(Exception):
    """Why Claude did not take it, in words for the screen."""

    def __init__(self, text: str, untrusted: bool = False) -> None:
        super().__init__(text)
        self.untrusted = untrusted


# ── the words ───────────────────────────────────────────────────────────────

def words(todo: str, mode: str, notes: list[dict[str, Any]], turns: list[dict[str, Any]],
          pictures: Iterable[dict[str, Any]] = ()) -> str:
    """What is sent, whole: shown in the sheet and edited there before it
    goes. The todo first, then what explains it."""
    may = ("Look into this and answer. You can read this project's files and search them; you cannot change "
           "anything or run commands." if mode == "look" else
           "Do this here, in a copy of the project's last commit that is yours alone. Do not commit, merge or push.")
    out = [f"{may} Answer in the language of the todo: what you found or did first, then what is left.",
           f"The todo:\n\n{todo.strip()}"]
    for picture in pictures:
        called = f" - {picture['title']}" if picture.get("title") else ""
        out.append(f"A picture it links to{called}. Look at it with Read:\n\n{picture['path']}")
    for note in notes:
        out.append(f"A note it links to - {note.get('title') or 'Untitled'}:\n\n{str(note.get('body') or '').strip()}")
    for turn in turns:
        said = str(turn.get("body") or "").strip()
        asked = str(turn.get("prompt") or "").strip()
        out.append("A Claude Code answer it links to:\n\n" + (f"Asked: {asked}\n\nAnswered: " if asked else "") + said)
    return "\n\n---\n\n".join(out)[:MAX_WORDS]


def name_of(todo: str) -> str:
    """The session's name: the todo's first line, as the notification and
    Home say it."""
    line = next((x.strip() for x in todo.splitlines() if x.strip()), "A todo")
    return re.sub(r"[\x00-\x1f]", " ", line)[:70].lstrip("-").strip() or "A todo"


# ── asking Claude Code ──────────────────────────────────────────────────────

# What cmd.exe acts on, in quotes or not. Claude Code from npm is a `claude.cmd`,
# and a quote in a todo ended the command line there: the limits after it were
# lost, and what followed an `&` ran.
_CMD = str.maketrans({'"': "'", "&": "+", **dict.fromkeys("%|<>^!", " ")})
MODEL = re.compile(r"[A-Za-z0-9][\w.:/@\[\]-]*", re.ASCII)


def start_args(name: str, mode: str, model: str = "", worktree: str = "", settings: str = "") -> list[str]:
    """Everything after `claude`. The words go in through stdin: a command
    line on Windows ends at 32,000 characters, and a `claude.cmd` would read
    the quotes in them."""
    args = ["--bg", "--name", " ".join(name.translate(_CMD).split()) or "A todo", "--strict-mcp-config"]
    if mode == "change":
        args += ["--tools", CHANGE, "--permission-mode", "acceptEdits", "--worktree", worktree]
    else:
        args += ["--tools", LOOK, "--permission-mode", "dontAsk"]
    args += ["--settings", settings] if settings else []
    return [*args, *(["--model", model] if model else [])]


def go_on_args(session_id: str) -> list[str]:
    return ["--bg", "--resume", session_id]


def ask(args: list[str], folder: str, text: Optional[str] = None) -> tuple[int, str]:
    """Run `claude` to its end and take what it printed. Through a file: the
    service it may start keeps a pipe open for as long as it lives."""
    program = claudecli.find_claude()
    if not program:
        raise RunProblem("Claude Code's `claude` command was not found on this computer.")
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as given:
        if text is not None:
            given.write(text.encode("utf-8"))
            given.seek(0)
        try:
            with children.plain():
                proc = subprocess.Popen([program, *args], cwd=folder, env=children.terminal_environment(),  # noqa: S603
                                        stdin=given if text is not None else subprocess.DEVNULL,
                                        stdout=out, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            code = proc.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            raise RunProblem("Claude Code did not answer. Try again in a moment.") from exc
        except OSError as exc:
            raise RunProblem(f"Claude Code could not be started: {exc.strerror or exc}.") from exc
        out.seek(0)
        return code, out.read().decode("utf-8", "replace")


def started(code: int, said: str, folder: str) -> str:
    """The id Claude Code gave the run, out of what it printed."""
    found = re.search(r"backgrounded\s+\S\s+([0-9a-f]{8})\b", said)
    if code == 0 and found:
        return found.group(1)
    if "not trusted" in said.lower():
        raise RunProblem(f"Claude Code has not been used in {folder} yet. Open it there once and answer its question "
                         "about trusting the folder, then give it the todo again.", untrusted=True)
    if re.search(r"unknown option\W+--bg", said):
        raise RunProblem("This Claude Code is too old to work in the background. Update it, then try again.")
    last = [x.strip() for x in said.splitlines() if x.strip()][-1:] or ["it said nothing"]
    raise RunProblem(f"Claude Code did not take it: {last[0][:300]}")


def may_read(file: str) -> str:
    """Claude Code's rule for reading this one file, `Read(//c/Users/...)`; ''
    for a place such a rule cannot name (a network folder)."""
    path = Path(file)
    if re.fullmatch(r"[A-Za-z]:", path.drive):
        return f"Read(//{path.drive[0].lower()}{path.as_posix()[2:]})"
    return "" if path.drive else f"Read(/{path.as_posix()})"


def settings_for(mode: str, pictures: Iterable[str] = (), todo_id: int = 0) -> str:
    """A settings file for one run, or '' when it needs none.

    Its copy begins at the user's own last commit: Claude Code's default is
    what the remote has, which is older work on a branch, or before a push.
    And it may read the pictures its todo links to, those files and no others:
    they lie in Sijil's folder, outside the project, and `--add-dir` takes
    only a folder somebody trusted. A file, as quotes do not survive a
    `claude.cmd`; Claude Code reads it again when the session goes on."""
    told: dict[str, Any] = {"worktree": {"baseRef": "head"}} if mode == "change" else {}
    rules = [rule for p in pictures if (rule := may_read(p))]
    if rules:
        told["permissions"] = {"allow": rules}
    file = DATA_DIR / (f"claude-todo-{int(todo_id)}.json" if rules else "claude-copy.json")
    by_cmd = claudecli.find_claude().lower().endswith((".cmd", ".bat"))
    if not told or by_cmd and str(file).translate(_CMD) != str(file):
        return ""
    try:
        file.write_text(json.dumps(told), encoding="utf-8")
    except OSError:
        return ""
    return str(file)


def tidy_settings(keep: Iterable[int]) -> None:
    """Delete the settings files of todos whose run was put away."""
    names = {f"claude-todo-{int(t)}.json" for t in keep}
    for file in DATA_DIR.glob("claude-todo-*.json"):
        if file.name not in names:
            with contextlib.suppress(OSError):          # open somewhere: the next time
                file.unlink()


def start(folder: str, text: str, *, name: str, mode: str, model: str = "", worktree: str = "",
          pictures: Iterable[str] = (), todo_id: int = 0) -> str:
    args = start_args(name, mode, model, worktree, settings_for(mode, pictures, todo_id))
    return started(*ask(args, folder, text[:MAX_WORDS]), folder)


def go_on(folder: str, job: str, session_id: str, text: str) -> str:
    """One more message in the same session. Stopped first: one still open
    would be copied instead. Answers the id it has now."""
    with_id = session_id or job
    ask(["stop", job], folder)
    return started(*ask(go_on_args(with_id), folder, text[:MAX_WORDS]), folder)


def stop(folder: str, job: str) -> None:
    ask(["stop", job], folder)


def forget(folder: str, job: str) -> None:
    """Off Claude Code's own list. What it says back does not matter: it
    keeps a worktree with changes, and may have let go of the run itself."""
    ask(["stop", job], folder)
    ask(["rm", job], folder)


def agents(folder: str = "") -> dict[str, dict[str, Any]]:
    """How every background session is, by its id. Raises when Claude Code
    would not say, which is not the same as there being none."""
    code, said = ask(["agents", "--json", "--all"], folder or str(Path.home()))
    try:
        rows = json.loads(said[said.index("["):said.rindex("]") + 1]) if code == 0 else None
    except ValueError:
        rows = None
    if not isinstance(rows, list):
        raise RunProblem("Claude Code did not say how its sessions are.")
    return {str(r["id"]): r for r in rows if isinstance(r, dict) and r.get("id")}


# ── how it is, and what it said ─────────────────────────────────────────────

def state_of(row: Optional[dict[str, Any]]) -> tuple[str, str]:
    """`(state, what it waits for)` in Sijil's words."""
    if row is None:
        return "gone", ""
    state, status = str(row.get("state") or ""), str(row.get("status") or "")
    if status == "waiting":
        return "asks", str(row.get("waitingFor") or "")
    if state == "blocked" and status != "busy":
        # Nothing waits in it: its turn is over and ended by asking something.
        return "question", ""
    if state in ("done", "failed", "stopped"):
        return {"done": "answered"}.get(state, state), ""
    return "working", ""


def log_of(session_id: str) -> Optional[Path]:
    """The session's log, wherever it is filed: a run in a worktree has a
    folder of its own there."""
    if not re.fullmatch(r"[0-9a-f-]{8,40}", session_id or ""):
        return None
    found = list(sessions.projects_dir().glob(f"*/{session_id}*.jsonl"))
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def answer_in(log: Path, after: float = 0.0) -> tuple[str, int, bool]:
    """The last thing Claude said, if it said it `after` then - short ones
    too, which a sync does not file - how much it had in front of it, and
    whether it is Claude Code's own error (*Not logged in*, a limit) and no
    answer."""
    session = sessions.read_session(log, min_chars=0)
    steps = sorted(session["usage"].values(), key=lambda u: u.get("at") or 0)
    context = int(steps[-1].get("context") or 0) if steps else 0
    turns = session["turns"]
    if not turns or float(turns[-1]["at"] or 0) < after:
        return "", context, False
    # A turn's text leaves out what is short beside what is long: here the
    # short end is often the point, a question to the user.
    said, last = str(turns[-1]["text"]), str(session["last_text"]).strip()
    return said if last in said else f"{said}\n\n{last}", context, session["last_failed"]


def wants(log: Path, after: float = 0.0) -> str:
    """What a waiting run asks leave for, out of its last call since `after`
    that has no result yet: `Bash: npm test`. '' when the log does not tell.
    One that was stopped while it asked leaves its call open for good."""
    open_calls: dict[str, str] = {}
    try:
        with log.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"tool_use' not in line and '"tool_result"' not in line:
                    continue
                try:
                    row = json.loads(line)
                    # Claude Code keeps copies of what it sent (`api-request-blob`), and
                    # those say a call again after its result came (4.0.1).
                    if row.get("type") not in ("assistant", "user") or sessions._epoch(row.get("timestamp")) < after:
                        continue
                    content = (row.get("message") or {}).get("content")
                except (ValueError, AttributeError):
                    continue
                for block in content if isinstance(content, list) else []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use":
                        given = block.get("input") if isinstance(block.get("input"), dict) else {}
                        what = str(given.get("command") or given.get("file_path") or given.get("url") or "")
                        open_calls[str(block.get("id"))] = f"{block.get('name')}: {what}".strip(": ")
                    elif block.get("type") == "tool_result":
                        open_calls.pop(str(block.get("tool_use_id")), None)
    except OSError:
        return ""
    return " ".join(list(open_calls.values())[-1].split())[:300] if open_calls else ""


# ── its worktree ────────────────────────────────────────────────────────────

def _git(folder: str | Path, *args: str) -> tuple[int, str]:
    git = shutil.which("git")
    if not git:
        return 1, ""
    try:
        with children.plain():
            proc = subprocess.Popen([git, "-C", str(folder), *args], stdin=subprocess.DEVNULL,  # noqa: S603
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out, _ = proc.communicate(timeout=20)
        return proc.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        proc.kill()
        return 1, ""
    except OSError:
        return 1, ""


def can_change(folder: str) -> str:
    """'' when a run can have a copy of `folder` to change, or why not."""
    if not (Path(folder) / ".git").exists():
        return "Only in a folder that is a git repository of its own: the copy is a git worktree."
    if _git(folder, "rev-parse", "--verify", "HEAD")[0] != 0:
        return "This repository has no commit yet, so there is nothing to copy."
    return ""


def worktree_name(folder: str, todo_id: int) -> str:
    """`todo-12`, or `todo-12-2` while the last try's is still there."""
    base = Path(folder) / ".claude" / "worktrees"
    for n in range(1, 1000):
        name = f"todo-{int(todo_id)}" + (f"-{n}" if n > 1 else "")
        if not (base / name).exists() and _git(folder, "rev-parse", "--verify", f"worktree-{name}")[0] != 0:
            return name
    raise RunProblem("There are too many copies of this project in .claude\\worktrees.")


def worktree_path(folder: str, name: str) -> Path:
    return Path(folder) / ".claude" / "worktrees" / name


def head_of(folder: str | Path) -> str:
    code, out = _git(folder, "rev-parse", "HEAD")
    return out.strip() if code == 0 else ""


def changed(tree: str | Path, base: str) -> list[dict[str, Any]]:
    """The files a run changed since the commit it began on: `{path, added,
    removed, new}`. What it committed there counts too, and so does a file
    git does not know yet."""
    if not Path(tree).is_dir():
        return []
    out: list[dict[str, Any]] = []
    for row in _git(tree, "-c", "core.quotepath=off", "diff", "--numstat", base or "HEAD")[1].splitlines():
        added, removed, path = (row.split("\t") + ["", "", ""])[:3]
        if path:
            out.append({"path": path, "added": int(added) if added.isdigit() else 0,
                        "removed": int(removed) if removed.isdigit() else 0, "new": False})
    listed = _git(tree, "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard")[1]
    return out + [{"path": p, "added": 0, "removed": 0, "new": True} for p in listed.splitlines() if p]


_LINK = 0x20000000                 # in a reparse tag: this stands for another place


def _is_link(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_reparse_tag", 0) & _LINK)


def _cut_links(top: str) -> None:
    """Take the links to folders out of a copy, each by itself. `git worktree
    remove` goes *through* a junction and empties what it points at - a
    `node_modules` linked to the user's own, say."""
    look = [top]
    while look:
        with os.scandir(look.pop()) as entries:
            for entry in list(entries):
                info = entry.stat(follow_symlinks=False)
                if _is_link(info):
                    if info.st_file_attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
                        os.rmdir(entry.path)
                elif entry.is_dir(follow_symlinks=False):
                    look.append(entry.path)


def _writable(act: Any, path: str, _exc: Any) -> None:
    os.chmod(path, 0o700)
    act(path)


def drop_worktree(folder: str, tree: str) -> None:
    """Delete a run's copy, changes and all: only on the user's own word, and
    only one Sijil asked for, by its name and its place. Git may have emptied
    it before and not been able to take the folder itself, with a terminal
    still in it; then what is left goes here."""
    path = Path(tree)
    if not _WORKTREE.fullmatch(path.name) or os.path.normcase(path.parent) != os.path.normcase(
            Path(folder) / ".claude" / "worktrees"):
        raise RunProblem("That folder is not a copy Sijil asked for.")
    if path.is_dir():
        # Spelled so that a path may be longer than 260 characters.
        whole = f"\\\\?\\{os.path.abspath(path)}" if os.name == "nt" else str(path)
        try:
            if _is_link(os.lstat(path)):
                raise RunProblem(f"{path} is a link to another folder, so Sijil does not delete it.")
            _cut_links(whole)
            _git(folder, "worktree", "unlock", str(path))
            _git(folder, "worktree", "remove", "--force", str(path))
            if path.is_dir():
                shutil.rmtree(whole, onerror=_writable)
        except OSError as exc:
            raise RunProblem("The copy could not be deleted: a program may have it open, a terminal for one. Close it "
                             f"and try again. It is in {path}.") from exc
    _git(folder, "worktree", "prune")
    _git(folder, "branch", "-D", f"worktree-{path.name}")


def wait_for_worktree(tree: Path, seconds: float = 8) -> str:
    """The commit a new copy began on, once it is there; '' if it never is."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if (tree / ".git").exists():
            head = head_of(tree)
            if head:
                return head
        time.sleep(0.2)
    return ""
