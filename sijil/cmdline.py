"""What a command line does: hiding it, and running it again.

Most of what Claude runs is of no use to anyone afterwards: it looks around,
moves files, commits, or runs a script it wrote a moment ago. The hidden_commands
setting keeps those out of sight, and History's Commands lists what is left - the
builds, tests and tools someone could run again.

A line is rarely one command: `cd x && python - <<'PY' … PY; npm run build` is a
folder, a throwaway script and one real command. So a line is read into its
commands (`commands`), each as the setting compares it (`words`), as it can be
typed again (`text`) and with the folder it ran in (`cwd`). A line is hidden only
when every command in it is - what Sijil cannot read, it leaves in sight.

Pure text, no shell is run. Only as much of the shell's grammar as a line's
commands need: quotes, `$( )`, here-documents and their bodies, comments,
`&&`, `||`, `;`, `&`, `|`, new lines, redirections.
"""

from __future__ import annotations

import re
from typing import NamedTuple, Optional

# Say nothing about what a line does: `cd x && ls`, `ls; echo ---; cat y` only
# look around. A line of nothing else is judged on them, so `cd x` is hidden by
# `cd` and `echo hi` stays until someone hides `echo`.
_FILLER = {"cd", "pushd", "popd", "set-location", "echo", "printf", "write-host", "write-output",
           "sleep", "start-sleep", "true", "false", "export", "set", "unset", "[", "test", ":",
           "date", "clear", "exit"}
# After a pipe these only trim what the command before them printed:
# `grep x y | sort | head` is still `grep`, and `git log | head` still `git`.
_FILTERS = {"head", "tail", "grep", "rg", "sort", "uniq", "wc", "cut", "awk", "sed", "tr", "less",
            "more", "nl", "tac", "column", "jq", "cat", "fold", "findstr", "select-object",
            "select-string", "where-object", "sort-object", "measure-object", "out-string",
            "out-null", "format-table", "format-list"}
# A shell's own words: what follows them is the command.
_LEADING = {"if", "elif", "then", "else", "while", "until", "do", "time", "!", "{"}
# Lines of the shell's own, with no command to judge.
_NO_COMMAND = {"for", "done", "fi", "esac", "case", "}"}
_NULL = {"/dev/null", "nul", "$null", "/dev/stderr", "/dev/stdout"}

_ASSIGN = re.compile(r"""^(?:[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|\$\([^)]*\)|[^\s"'])*(?:\s+|$))+""")
_SUBSTITUTED = re.compile(r"\$\((.*)\)", re.S)
_PS_ASSIGN = re.compile(r"""^\$[\w:.]+\s*=\s*["'\d$@]""")
# What the scanner stops at; everything else is copied as it is.
_SPECIAL = re.compile(r"""['"\\$#\n;()&|<>]|[12]>""")
_DOUBLE_CLOSE = re.compile(r'''["\\]''')
_FIND_ACTS = {"-delete", "-exec", "-execdir", "-ok", "-okdir"}
# A step's `cmd` is an index key: words enough for any entry, not a whole script.
_MAX_WORDS = 120

# In front of a command nobody could run again, in a step's `cmd`: `~once python -`.
# `db.hide_entries` adds it to any list, so SQL and the setting need no other rule.
ONCE = "~once"
# A program as someone could type it. Not `$adb` (its value went with the shell),
# and not the `.count` or `---` of a PowerShell script read by these rules.
_PROGRAM = re.compile(r"^[a-z0-9_][a-z0-9_.+-]*$")
# Files that are gone by next week: the session's scratchpad, %TEMP%, /tmp.
_TEMP = re.compile(r"""temp[\\/]claude|appdata[\\/]local[\\/]temp|%te?mp%|\$(?:env:)?te?mp\b|(?:^|[\s"'=])/tmp/|\b[a-z]:[\\/]te?mp[\\/]|(?:^|[\s"'=])/[a-z]/te?mp/""", re.I)
# A value from a shell that has closed. `$1` in an awk program is not one, and
# these four mean the same thing next week.
_VARIABLE = re.compile(r"\$(?!(?:home|pwd|path|user)\b)[a-z_({]", re.I)
# Scripts, not commands: what their lines run means nothing without the rest.
_SCRIPT = re.compile(r"""[\w-]+\s*\(\)\s*\{|\bfunction\s+[\w-]+|\$_\b|\bforeach\s*\(|\bforeach-object\b|\btry\s*\{|\bcatch\s*\{|\bfinally\s*\{""", re.I)
_SCRIPT_PIECE = re.compile(r"^\s*(?:for|while|until|source|\.)\s", re.I)
_INTERPRETERS = {"python", "python3", "py", "node", "php", "perl", "ruby", "deno", "bun"}
# A flag of an interpreter that takes the next word with it.
_FLAG_WITH_VALUE = {"-x", "-w"}
_INLINE_FLAGS = {"-", "-c", "-e", "-r", "-p", "--eval", "--print"}
# Asking a tool about itself is not using it.
_ABOUT_ITSELF = {"--help", "-h", "/?", "--version", "-version", "-v"}
# Past this it is a script on one line, whatever it runs.
_MAX_TEXT = 300
_TIMEOUT = re.compile(r"^timeout\s+(?:-{1,2}[\w-]+(?:=\S+|\s+\d+[smhd]?(?=\s+\d))?\s+)*\d+[smhd]?\s+", re.I)
_CMD_C = re.compile(r"^cmd(?:\.exe)?\s+/+c\s+(.+)$", re.I | re.S)
_CD = {"cd", "pushd", "set-location"}


def _close_quote(text: str, at: int) -> int:
    """Where the quote opened at `at` closes, or -1."""
    if text[at] == "'":
        return text.find("'", at + 1)
    i = at + 1
    while True:
        found = _DOUBLE_CLOSE.search(text, i)
        if not found:
            return -1
        at_quote = found.start()
        if found.group() == '"':
            return at_quote
        # A Windows folder as Claude quotes it, `"C:\x\" && cat y`: that
        # backslash escapes nothing, or the rest of the line reads as one string.
        if text[at_quote + 1:at_quote + 2] == '"' and text[at_quote + 2:at_quote + 3] in ("", " ", "\n", ";", "&", "|"):
            return at_quote + 1
        i = at_quote + 2


def _close_paren(text: str, at: int) -> int:
    """Where the `(` at `at` closes, or -1."""
    depth, i = 0, at
    while i < len(text):
        ch = text[i]
        if ch in "'\"":
            i = _close_quote(text, i)
            if i < 0:
                return -1
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    return -1


def _word(text: str, at: int) -> tuple[str, int]:
    """The word starting at or after `at` - a redirection's target, a
    here-document's delimiter - and where it ends. Empty when there is none."""
    i = at
    while i < len(text) and text[i] in " \t":
        i += 1
    start = i
    while i < len(text) and not text[i].isspace() and text[i] not in ";|&<>()":
        if text[i] in "'\"":
            end = _close_quote(text, i)
            if end < 0:
                return "", len(text)
            i = end
        i += 1
    # `>&2`, `2>&1`: a target that is another stream.
    if i == start and text[i:i + 1] == "&":
        end = i + 1
        while end < len(text) and text[end].isalnum():
            end += 1
        return text[i:end], end
    return text[start:i], i


def _after_docs(text: str, at: int, docs: list[tuple[str, bool]]) -> int:
    """Past the bodies of the here-documents opened on the line that just
    ended; `at` is where the next line starts."""
    for delim, dash in docs:
        while at < len(text):
            end = text.find("\n", at)
            end = len(text) if end < 0 else end
            line = text[at:end]
            at = end + 1
            if (line.lstrip("\t") if dash else line) == delim:
                break
    return min(at, len(text))


def _pieces(body: str) -> Optional[list[tuple[str, bool, bool]]]:
    """Each simple command as `(text, comes after a pipe, writes a file)`.
    None for a line that does not parse."""
    out: list[tuple[str, bool, bool]] = []
    buf: list[str] = []
    piped = writes = False
    docs: list[tuple[str, bool]] = []

    def end(next_piped: bool = False) -> None:
        nonlocal piped, writes
        text = "".join(buf).strip()
        if text:
            out.append((text, piped, writes))
        buf.clear()
        piped, writes = next_piped, False

    i, n = 0, len(body)
    while i < n:
        special = _SPECIAL.search(body, i)
        if not special:
            buf.append(body[i:])
            break
        if special.start() > i:
            buf.append(body[i:special.start()])
            i = special.start()
        ch = body[i]
        two = body[i:i + 2]
        if ch in "'\"":
            close = _close_quote(body, i)
            if close < 0:
                return None
            buf.append(body[i:close + 1])
            i = close + 1
        elif ch == "\\":
            buf.append(" " if body[i + 1:i + 2] == "\n" else two)
            i += 2
        elif two == "$(":
            close = _close_paren(body, i + 1)
            if close < 0:
                return None
            buf.append(body[i:close + 1])
            i = close + 1
        elif ch == "#" and (not buf or buf[-1][-1:].isspace()):
            newline = body.find("\n", i)
            i = n if newline < 0 else newline
        elif ch == "\n":
            end()
            i += 1
            if docs:
                i = _after_docs(body, i, docs)
                docs = []
        elif ch == ";" or ch in "()":
            end()
            i += 1
        elif two in ("&&", "||"):
            end()
            i += 2
        elif ch == "|":
            end(next_piped=True)
            i += 2 if two == "|&" else 1
        elif ch == ">" or two == "&>" or (two in ("1>", "2>") and (not buf or buf[-1][-1:].isspace())):
            i += body[i:i + 3].index(">") + 1
            if body[i:i + 1] == ">":
                i += 1
            target, i = _word(body, i)
            if not target.startswith("&") and target.strip("\"'").lower() not in _NULL:
                writes = True
        elif ch == "&":
            end()
            i += 1
        elif body.startswith("<<<", i):
            _, i = _word(body, i + 3)
        elif two == "<<":
            i += 2
            dash = body[i:i + 1] == "-"
            i += 1 if dash else 0
            delim, i = _word(body, i)
            delim = delim.strip("\"'")
            if delim:
                docs.append((delim, dash))
        elif ch == "<":
            _, i = _word(body, i + 1)
        else:
            buf.append(ch)
            i += 1
    end()
    return out


def _inline_code(tokens: list[str]) -> bool:
    """An interpreter given its program on the spot: `python -`, `uv run python
    -X utf8 -c "…"`, `node -e`, a bare `python` fed by a here-document,
    `manage.py shell -c`. Not `python x.py -c y`: only the interpreter's own
    flags count."""
    for at, token in enumerate(tokens):
        if token == "shell" and tokens[at + 1:at + 2] == ["-c"]:
            return True
        name = re.split(r"[\\/]", token.strip("\"'"))[-1]
        if (name[:-4] if name.endswith(".exe") else name) not in _INTERPRETERS:
            continue
        rest = at + 1
        while rest < len(tokens) and tokens[rest].startswith("-"):
            flag = tokens[rest]
            if flag in _INLINE_FLAGS:
                return True
            if flag == "-m":
                return False
            rest += 2 if flag in _FLAG_WITH_VALUE else 1
        return rest >= len(tokens)
    return False


def _one_off(program: str, tokens: list[str], text: str) -> bool:
    """Whether a command could only ever have run that once."""
    return (not _PROGRAM.match(program.rstrip(">")) or bool(_TEMP.search(text)) or bool(_VARIABLE.search(text))
            or _inline_code(tokens) or tokens[-1] in _ABOUT_ITSELF or len(text) > _MAX_TEXT)


def _program_first(words: list[str]) -> list[str]:
    """The words with a quoted program, `"C:\\Program Files\\x.exe"`, as one."""
    first = words[0]
    if first[:1] in "\"'" and not (len(first) > 1 and first.endswith(first[0])):
        for end in range(1, len(words)):
            if words[end].endswith(first[0]):
                return [" ".join(words[:end + 1]), *words[end + 1:]]
    return words


def _words(text: str, writes: bool) -> str:
    """A simple command as an entry of the setting is compared with: lower
    case, its program without the folder or `.exe`, `~once` in front of one no
    one could run again. A program that writes a file is `cat>`, so `cat` does
    not hide it and the entry `cat >` does. '' for something with no command
    in it."""
    if _PS_ASSIGN.match(text):
        return ""
    bare = _ASSIGN.sub("", text, count=1)
    words = bare.lower().split()
    while words and words[0] in _LEADING:
        words.pop(0)
    if not words or words[0] in _NO_COMMAND:
        return ""
    words = _program_first(words)
    program = re.split(r"[\\/]", words[0].strip("\"'"))[-1]
    program = program[:-4] if program.endswith((".exe", ".bat", ".cmd")) else program
    if program == "find" and _FIND_ACTS & set(words):
        writes = True
    # `adb -s <serial> install x` is `adb install x`, on any phone.
    tail = words[3:] if program == "adb" and words[1:2] == ["-s"] else words[1:]
    once = _one_off(program, words, bare)
    return " ".join([ONCE] * once + [program + (">" if writes else ""), *tail])[:_MAX_WORDS]


def _unwrapped(text: str) -> tuple[str, Optional[str]]:
    """Without what Claude puts around a command for its own reasons: the
    `timeout 300` in front and `cmd /c "…"`. The second value is the command
    inside `cmd /c`, to read again."""
    text = _TIMEOUT.sub("", text, count=1)
    inner = _CMD_C.match(text)
    if not inner:
        return text, None
    wrapped = inner.group(1).strip()
    if len(wrapped) > 1 and wrapped[0] == wrapped[-1] and wrapped[0] in "\"'":
        wrapped = wrapped[1:-1]
    return text, wrapped


def _went_to(cwd: str, text: str) -> str:
    """Where a `cd` leaves a line that was in `cwd`."""
    to = " ".join(w for w in text.split()[1:] if w.lower() != "/d").strip("\"'")
    if not to or to == "-":
        return cwd
    if re.match(r"^(?:[a-z]:|[\\/~])", to, re.I) or not cwd:
        return to
    for step in re.split(r"[\\/]", to):
        if step == ".." and cwd:
            cwd = re.split(r"[\\/]", cwd)
            cwd = "/".join(cwd[:-1])
        elif step not in ("", "."):
            cwd = f"{cwd}/{step}" if cwd else step
    return cwd


class Command(NamedTuple):
    words: str  # as the setting compares it
    text: str   # as it can be typed again
    cwd: str    # the folder the line had gone to, '' when it had not


def commands(body: str, cwd: str = "") -> list[Command]:
    """The commands a line runs that say what it does, in order. Nothing when
    it cannot be read - and what is not read is not hidden."""
    pieces = _pieces(body or "")
    if pieces is None:
        return []
    read = "\n".join(p[0] for p in pieces)
    script = bool(_SCRIPT.search((body or "").split("<<", 1)[0] + "\n" + read)) or any(
        _SCRIPT_PIECE.match(p[0]) for p in pieces)
    real: list[Command] = []
    filler: list[Command] = []
    # After `cd "$S"` or into %TEMP%, what runs there is the session's own.
    lost = False
    for text, piped, writes in pieces:
        text, inner_cmd = _unwrapped(text)
        if inner_cmd is not None:
            real.extend(commands(inner_cmd, cwd))
            continue
        words = _words(text, writes)
        if not words:
            # `A=1` runs nothing; `A=$(rm x)` runs what is in it.
            inner = _SUBSTITUTED.search(text) if "=" in text else None
            real.extend(commands(inner.group(1), cwd) if inner else [])
            continue
        program = words.removeprefix(f"{ONCE} ").split(" ", 1)[0]
        if piped and program in _FILTERS:
            continue
        if program in _CD:
            cwd = _went_to(cwd, text)
            lost = "$" in cwd or "%" in cwd or bool(_TEMP.search(f" {cwd}/"))
        elif program == "popd":
            cwd, lost = "", False
        if (script or lost) and not words.startswith(ONCE):
            words = f"{ONCE} {words}"[:_MAX_WORDS]
        (filler if program in _FILLER else real).append(Command(words, text, cwd))
    return real or filler


def parts(body: str) -> list[str]:
    """`commands`, as the setting reads them, each once."""
    return list(dict.fromkeys(c.words for c in commands(body)))


def reuse_key(words: str) -> str:
    """What makes two commands the same one to run again: their words, whether
    or not one of them sent its output to a file."""
    return re.sub(r"^(\S+?)>(?=\s|$)", r"\1", words)
