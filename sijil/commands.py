"""The Commands tab: what a saved command runs as, and what a project's own
files suggest saving.

A saved item is a command line (run by PowerShell, cmd or bash) or a file
(a .bat, .ps1, .sh, .exe...), with the folder it has to run in. Sijil never
runs anything itself and never reads the output: Run opens a terminal window
of its own in that folder and leaves it open - the user watches it there.

Everything here is pure (no database, no HTTP) so the command lines can be
tested without opening a single window.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import children
from typing import Any, Optional

SHELLS = ("powershell", "cmd", "bash")
KINDS = ("command", "file")

# What a file runs with, by extension. Anything else is opened the way
# Explorer would open it (an .exe runs; a .py goes to whatever runs .py).
SCRIPT_SHELL = {".ps1": "powershell", ".bat": "cmd", ".cmd": "cmd", ".sh": "bash"}
SCRIPT_SUFFIXES = tuple(SCRIPT_SHELL)


class RunProblem(Exception):
    """Something the user can fix - the message is shown as it is."""


# ── the shells ──────────────────────────────────────────────────────────────
def find_bash() -> str:
    """Git for Windows' bash first: `bash` on PATH is often WSL's, which runs
    in another filesystem and knows nothing of the user's Git setup."""
    for root in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramW6432", ""), os.environ.get("LOCALAPPDATA", "")):
        if not root:
            continue
        for rel in (r"Git\bin\bash.exe", r"Programs\Git\bin\bash.exe"):
            candidate = Path(root) / rel
            if candidate.is_file():
                return str(candidate)
    return shutil.which("bash") or ""


def find_terminal() -> str:
    """Windows Terminal, when it is there - a far better window than conhost."""
    return shutil.which("wt") or ""


def file_shell(path: str) -> str:
    """The shell a file runs in, or '' for one that is opened directly."""
    return SCRIPT_SHELL.get(Path(path).suffix.lower(), "")


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _sh_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def _posix(path: str) -> str:
    # Git Bash takes C:/x/y as it is; backslashes would need escaping.
    return path.replace("\\", "/")


def resolve_file(body: str, run_in: str) -> str:
    """A file's path: as written, or relative to the folder it runs in."""
    raw = os.path.expandvars(os.path.expanduser(body.strip().strip('"')))
    path = Path(raw)
    if not path.is_absolute() and run_in:
        path = Path(run_in) / path
    return str(path)


# ── what Copy puts on the clipboard ─────────────────────────────────────────
def _invoke_file(path: str, shell: str) -> str:
    """A file as a line typed into its shell."""
    if shell == "powershell":
        return f'& "{path}"' if " " in path else path
    if shell == "bash":
        return _sh_quote(_posix(path)) if " " in path else _posix(path)
    return f'"{path}"' if " " in path else path


def copy_line(item: dict[str, Any]) -> str:
    """The command as it is - for a file, its path, quoted when it must be."""
    body = str(item.get("body") or "").strip()
    if item.get("kind") == "file":
        return f'"{body}"' if " " in body and not body.startswith('"') else body
    return body


def copy_line_in(item: dict[str, Any], run_in: str) -> str:
    """The command preceded by a move into its folder, in its shell's words -
    paste it into any terminal and it works from wherever that terminal is."""
    body = str(item.get("body") or "").strip()
    shell = str(item.get("shell") or "powershell")
    if item.get("kind") == "file":
        shell = file_shell(body) or "cmd"
        body = _invoke_file(resolve_file(body, run_in), shell)
    if not run_in:
        return body
    if shell == "cmd":
        return f'cd /d "{run_in}" && {body}'
    if shell == "bash":
        return f'cd "{_posix(run_in)}" && {body}'
    return f'Set-Location "{run_in}"; {body}'


# ── Run ─────────────────────────────────────────────────────────────────────
def _console_line(item: dict[str, Any], run_in: str, bash: str) -> tuple[str, str]:
    """The command line of the process that does the work, before any
    terminal wraps it - and how it runs: `console` (a shell that stays open
    afterwards) or `direct` (a program started as it is)."""
    body = str(item.get("body") or "").strip()
    if item.get("kind") == "file":
        path = resolve_file(body, run_in)
        shell = file_shell(path)
        if shell == "powershell":
            # Bypass for this one process only: Windows refuses unsigned
            # scripts by default, and the user chose to run this one.
            return subprocess.list2cmdline([
                "powershell.exe", "-NoLogo", "-NoExit", "-ExecutionPolicy", "Bypass", "-File", path]), "console"
        if shell == "cmd":
            # /s and the outer quotes: cmd keeps the inner ones, whatever
            # the path holds - spaces, brackets, ampersands.
            return f'cmd.exe /s /k ""{path}""', "console"
        if shell == "bash":
            if not bash:
                raise RunProblem("bash was not found on this computer. Install Git for Windows, "
                                 "or run the script from another shell.")
            script = f"{_sh_quote(_posix(path))}; exec bash -i"
            return subprocess.list2cmdline([bash, "-c", script]), "console"
        return subprocess.list2cmdline([path]), "direct"

    shell = str(item.get("shell") or "powershell")
    if shell == "cmd":
        # cmd reads its own command line: the text goes in exactly as typed.
        return f"cmd.exe /k {body}", "console"
    if shell == "bash":
        if not bash:
            raise RunProblem("bash was not found on this computer. Install Git for Windows, "
                             "or choose PowerShell or cmd for this command.")
        # Echo what runs, dimmed, the way a prompt would have shown it.
        script = f"printf '\\033[2m$ %s\\033[0m\\n' {_sh_quote(body)}\n{body}\nexec bash -i"
        return subprocess.list2cmdline([bash, "-c", script]), "console"
    # PowerShell joins its arguments with spaces after Windows has stripped
    # the quotes, so `-Command` would mangle `Set-Location "C:\a b"`. The
    # script goes in encoded instead, and it shows what it runs first.
    script = (f"Write-Host ('PS ' + (Get-Location).Path + '> ' + {_ps_quote(body)})"
              f" -ForegroundColor DarkGray\n{body}")
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return f"powershell.exe -NoLogo -NoExit -EncodedCommand {encoded}", "console"


def run_plan(item: dict[str, Any], run_in: str, *, terminal: str = "", bash: str = "") -> dict[str, Any]:
    """Exactly what Run starts, without starting it.

    `how` is `terminal` (Windows Terminal, a new window), `console` (a new
    console window of its own), `direct` (a program started as it is, in a
    console of its own if it wants one) or `open` (a file handed to the app
    Windows uses for it). Raises `RunProblem` for anything the user must fix.
    """
    body = str(item.get("body") or "").strip()
    if not body:
        raise RunProblem("There is nothing to run yet - write the command first."
                         if item.get("kind") != "file" else "Choose the file to run first.")
    if not run_in or not Path(run_in).is_dir():
        raise RunProblem(f"The folder to run in is not there: {run_in or '(none)'}. "
                         "Change Run in, or choose the folder again.")
    if item.get("kind") == "file":
        path = resolve_file(body, run_in)
        if not Path(path).is_file():
            raise RunProblem(f"{Path(path).name} is not there any more: {path}")
        if not file_shell(path) and Path(path).suffix.lower() not in (".exe", ".com"):
            return {"how": "open", "path": path, "cwd": run_in, "line": path}
    line, how = _console_line(item, run_in, bash)
    if how == "console" and terminal:
        title = str(item.get("title") or "").strip() or "Sijil"
        # A new window, not a tab in whichever one is open. Windows Terminal
        # splits its own command line on `;` - a literal one is `\;`.
        head = subprocess.list2cmdline([terminal, "-w", "new", "-d", run_in, "--title", title])
        return {"how": "terminal", "line": f"{head} {line}".replace(";", "\\;"), "cwd": run_in}
    return {"how": how, "line": line, "cwd": run_in}


def start(plan: dict[str, Any]) -> None:
    """Start what `run_plan` described. Windows only; the window is the
    user's from here on."""
    if plan["how"] == "open":
        with children.plain():
            os.startfile(plan["path"], cwd=plan["cwd"])  # noqa: S606 - the user pressed Run
        return
    flags = 0 if plan["how"] == "terminal" else getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    # A string, not a list: each line above is already a Windows command
    # line, quoted the way its program parses it. Without the bundle's DLL
    # path (children.py): the terminal hands it to everything run in it. And
    # with Windows' own environment, not Sijil's: WebView2 adds to that.
    with children.plain():
        subprocess.Popen(plan["line"], cwd=plan["cwd"], creationflags=flags,  # noqa: S603
                         close_fds=True, env=children.terminal_environment())


# ── suggestions ─────────────────────────────────────────────────────────────
# How much of a project is read to find them: the top of each linked folder,
# one level down for package.json, and the docs a person would read first.
_MAX_DOC_BYTES = 400_000
_MAX_JSON_BYTES = 200_000
_MAX_DOCS = 30
_MAX_SUGGESTIONS = 150
_MAX_LINE = 400
_SKIP_DIRS = {"node_modules", "dist", "build", "out", "target", "venv", ".venv", "__pycache__", "vendor"}

# Fenced block languages that hold commands, and the shell each means.
_LANGS = {
    "bash": "bash", "sh": "bash", "shell": "bash", "zsh": "bash", "console": "bash",
    "shell-session": "bash", "powershell": "powershell", "ps1": "powershell", "pwsh": "powershell",
    "ps": "powershell", "cmd": "cmd", "bat": "cmd", "batch": "cmd", "dos": "cmd",
}
_FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([\w+-]*)")
_PROMPT = re.compile(r"^(?:\$|PS(?: [^>]*)?>|>)\s+")


def suggestion_key(kind: str, body: str) -> str:
    """What makes two suggestions - or a suggestion and a saved item - the
    same: the kind and the text, case and spacing aside."""
    text = re.sub(r"\s+", " ", body.strip().strip('"')).lower()
    if kind == "file":
        text = text.replace("/", "\\")
    return f"{kind}:{text}"


def _read(path: Path, limit: int) -> str:
    try:
        if path.stat().st_size > limit:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _title_from(description: str, body: str) -> str:
    """A proposed title: the description's first phrase when it is short,
    else the command itself. The user is shown it to edit."""
    lead = re.sub(r"^(?:or|and|then)\b[:,]?\s*", "", description, flags=re.IGNORECASE)
    head = re.split(r"\s+[-—–]\s+|[(;.]|,\s", lead, maxsplit=1)[0].strip() if lead else ""
    if head and len(head) <= 44:
        return head[0].upper() + head[1:]
    short = body.strip()
    return short if len(short) <= 60 else short[:57].rstrip() + "…"


def _split_comment(line: str, shell: str) -> tuple[str, str]:
    """`run.bat   :: normal launch` -> (`run.bat`, `normal launch`). A `#` is
    a comment only after a space and outside quotes - URLs and `#123` stay."""
    mark = " :: " if shell == "cmd" else " # "
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"":
            quote = ch
            continue
        if line.startswith(mark, i):
            return line[:i].rstrip(), line[i + len(mark):].strip()
    # Several spaces then `::` is the Windows habit for a trailing remark.
    m = re.search(r"\s{2,}(?:::|#)\s*(.*)$", line)
    if m:
        return line[:m.start()].rstrip(), m.group(1).strip()
    return line.rstrip(), ""


def _comment_only(line: str) -> Optional[str]:
    """The text of a line that is only a comment, or None."""
    m = re.match(r"^\s*(?:#(?!!)|::|rem\s|//)\s*(.*)$", line, re.IGNORECASE)
    return m.group(1).strip() if m else None


def _looks_like_command(line: str) -> bool:
    if not line or len(line) > _MAX_LINE:
        return False
    if re.fullmatch(r"cd\s+(/d\s+)?\S+", line, re.IGNORECASE):
        return False  # a move, not something to run
    if line in ("{", "}", "fi", "done", "end", "else", "then", "do"):
        return False
    if (re.fullmatch(r"(?:\$env:|set\s+|export\s+)\w+\s*=\s*\S.*", line, re.IGNORECASE)
            and ";" not in line and "&&" not in line):
        return False  # only sets a variable for the lines after it
    return bool(re.match(r"^[\w.$&\\/\"'~%@-]", line))


def _doc_commands(text: str) -> list[tuple[int, str, str, str]]:
    """(line, command, description, shell) for every command in a markdown
    file's fenced blocks: every line of a block tagged with a shell's
    language, and `$ `-prompted lines in an untagged one."""
    out: list[tuple[int, str, str, str]] = []
    fence = ""
    lang = ""
    prompted_only = False
    pending = ""      # a comment line just above, as the next command's description
    joined, joined_at = "", 0
    for number, raw in enumerate(text.splitlines(), 1):
        if not fence:
            m = _FENCE.match(raw)
            if m:
                fence, tag = m.group(2), m.group(3).lower()
                lang = _LANGS.get(tag, "")
                # An untagged block, or a console session: only the prompted
                # lines are commands; the rest is their output.
                prompted_only = not tag or tag in ("console", "shell-session", "text")
                if tag and not lang and tag != "text":
                    lang = "-"  # some other language: nothing to take
                pending, joined = "", ""
            continue
        if raw.strip().startswith(fence[0] * 3) and raw.strip().strip(fence[0]) == "":
            fence, lang = "", ""
            continue
        if lang == "-":
            continue
        line = raw.strip()
        if joined:
            line = f"{joined} {line}"
        elif prompted_only:
            m = _PROMPT.match(line)
            if not m:
                continue
            line = line[m.end():]
        else:
            m = _PROMPT.match(line)
            if m:
                line = line[m.end():]
        if not line:
            pending = ""
            continue
        comment = _comment_only(line)
        if comment is not None and not joined:
            pending = comment
            continue
        shell = lang or "bash"
        # A line that carries on below: `\` (bash), `^` (cmd), a backtick (PowerShell).
        if line.endswith(("\\", "^", "`")) and not line.endswith("\\\\"):
            joined_at = joined_at or number
            joined = line[:-1].rstrip()
            continue
        start_at = joined_at or number
        joined, joined_at = "", 0
        command, note = _split_comment(line, shell)
        if _looks_like_command(command):
            out.append((start_at, command, note or pending, shell))
        pending = ""
    return out


def _script_note(path: Path) -> str:
    """A script's first comment, as its description - what most scripts open
    with: `:: Build the release`, `# Deploys to staging`."""
    text = _read(path, 64_000)
    for line in text.splitlines()[:15]:
        s = line.strip()
        if not s or s.startswith("#!") or s.lower() in ("@echo off", "setlocal") or s.startswith("<#"):
            continue
        comment = _comment_only(s)
        if comment is None:
            m = re.match(r"^@?rem\s+(.*)$", s, re.IGNORECASE)
            comment = m.group(1) if m else None
        if comment is None:
            return ""
        if comment and not set(comment) <= set("-=*#~ "):
            return comment[:200]
    return ""


def _runner(folder: Path) -> str:
    if (folder / "pnpm-lock.yaml").is_file():
        return "pnpm run"
    if (folder / "yarn.lock").is_file():
        return "yarn"
    if (folder / "bun.lockb").is_file() or (folder / "bun.lock").is_file():
        return "bun run"
    return "npm run"


def scan(folders: list[str], default_cwd: str = "") -> list[dict[str, Any]]:
    """What a project's folders offer to save, in the order worth reading:
    package scripts, make targets, script files, then commands from the docs.

    Each one: `key`, `kind`, `title`, `description`, `body`, `shell`, `cwd`
    ('' when it is the project's default folder) and `source` (`path`,
    `line`, `label`). De-duplicated by `key`; the caller drops what is saved
    or ignored already.
    """
    found: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(kind: str, body: str, *, title: str = "", description: str = "", shell: str = "powershell",
            cwd: Path, root: Path, src: Path, line: int = 0) -> None:
        key = suggestion_key(kind, body)
        if key in seen or len(found) >= _MAX_SUGGESTIONS:
            return
        seen.add(key)
        where = str(cwd)
        try:
            label = str(src.relative_to(root))
        except ValueError:
            label = src.name
        found.append({
            "key": key, "kind": kind, "body": body, "shell": shell,
            "title": title or _title_from(description, body), "description": description,
            "cwd": "" if default_cwd and os.path.normcase(where) == os.path.normcase(default_cwd) else where,
            "source": {"path": str(src), "line": line, "label": f"{label}:{line}" if line else label},
        })

    for folder in folders:
        root = Path(folder)
        if not root.is_dir():
            continue
        try:
            top = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue

        # package.json here and one level down: a repo's frontend is often
        # a folder of its own, with its own scripts.
        packages = [root / "package.json"] + [
            d / "package.json" for d in top
            if d.is_dir() and not d.name.startswith(".") and d.name.lower() not in _SKIP_DIRS]
        for pkg in packages:
            if not pkg.is_file():
                continue
            try:
                scripts = json.loads(_read(pkg, _MAX_JSON_BYTES) or "{}").get("scripts") or {}
            except (ValueError, AttributeError):
                continue
            if not isinstance(scripts, dict):
                continue
            runner = _runner(pkg.parent)
            sub = "" if pkg.parent == root else f"{pkg.parent.name}: "
            for name, value in scripts.items():
                # `prebuild` and `postbuild` run by themselves around `build`.
                hook = re.match(r"^(?:pre|post)(.+)$", str(name))
                if not isinstance(name, str) or (hook and hook.group(1) in scripts):
                    continue
                add("command", f"{runner} {name}", title=f"{sub}{name}", description=str(value)[:200],
                    cwd=pkg.parent, root=root, src=pkg)

        make = next((p for p in top if p.name in ("Makefile", "makefile", "GNUmakefile")), None)
        if make and make.is_file():
            for number, line in enumerate(_read(make, _MAX_DOC_BYTES).splitlines(), 1):
                m = re.match(r"^([A-Za-z0-9][\w.-]*)\s*:(?![:=])([^#]*)(?:##?\s*(.*))?$", line)
                if m and not m.group(1).startswith("."):
                    add("command", f"make {m.group(1)}", title=m.group(1), description=(m.group(3) or "").strip(),
                        shell="bash", cwd=root, root=root, src=make, line=number)

        scripts_here = {p.name.lower(): p for p in top if p.is_file() and p.suffix.lower() in SCRIPT_SUFFIXES}
        for path in scripts_here.values():
            add("file", str(path), title=path.stem, description=_script_note(path),
                shell=file_shell(str(path)), cwd=root, root=root, src=path)

        docs = [p for p in top if p.is_file() and (p.name.lower().startswith("readme") or p.name == "CLAUDE.md")]
        docs_dir = root / "docs"
        if docs_dir.is_dir():
            try:
                docs += sorted(p for p in docs_dir.iterdir() if p.is_file() and p.suffix.lower() == ".md")
            except OSError:
                pass
        for doc in docs[:_MAX_DOCS]:
            for number, command, note, shell in _doc_commands(_read(doc, _MAX_DOC_BYTES)):
                # `run.bat` in the docs is the run.bat beside them: one
                # suggestion, the file, with the docs' words for it.
                bare = re.sub(r"^\.[\\/]", "", command).lower()
                script = scripts_here.get(bare)
                if script is not None:
                    twin = next((s for s in found if s["key"] == suggestion_key("file", str(script))), None)
                    if twin is not None:
                        # The docs' words over the script's own first
                        # comment: they say when to use it.
                        if note:
                            twin["description"] = note
                            twin["title"] = _title_from(note, twin["title"])
                        continue
                add("command", command, description=note, shell=shell, cwd=root, root=root, src=doc, line=number)
    return found
