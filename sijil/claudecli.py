"""Opening Claude Code in a project's folder (3.8): what `claude` would run
with there, and the command line a project's ⋯ starts.

Claude Code picks its model, highest first: `--model`, the `ANTHROPIC_MODEL`
variable (the shell's, or a settings file's `env`), then `model` in
`.claude/settings.local.json`, `.claude/settings.json` and
`~/.claude/settings.json` (https://code.claude.com/docs/en/model-config).
`configured` reads the same places, so the menu can say what plain `claude`
will use - and whether it is a model of the user's own (a third-party
endpoint, an alias pointed somewhere else).

Pure: no database, no HTTP. Starting the terminal is `commands.start`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Optional

ALIASES = ("default", "best", "opus", "sonnet", "haiku", "fable", "opusplan")
# What an alias resolves to when the user pointed it elsewhere.
_ALIAS_ENV = {"opus": "ANTHROPIC_DEFAULT_OPUS_MODEL", "sonnet": "ANTHROPIC_DEFAULT_SONNET_MODEL",
              "haiku": "ANTHROPIC_DEFAULT_HAIKU_MODEL", "fable": "ANTHROPIC_DEFAULT_FABLE_MODEL"}
_FAMILIES = ("opus", "sonnet", "haiku", "fable")


def claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def find_claude() -> str:
    """The `claude` program, or '' when Claude Code is not installed."""
    found = shutil.which("claude")
    if found:
        return found
    # The native installer's place, for a Sijil started before PATH knew it.
    local = Path.home() / ".local" / "bin" / "claude.exe"
    return str(local) if local.is_file() else ""


def in_powershell() -> str:
    """What a PowerShell line calls Claude Code by. From npm it comes as a
    `claude.ps1` too, which PowerShell takes before the `claude.cmd` beside it,
    and Windows runs no scripts until the user allows them: every terminal
    Sijil opened there ended in a red error (4.0.1). By its full path when
    PATH does not know it."""
    found = shutil.which("claude")
    if found:
        return "claude.cmd" if found.lower().endswith(".cmd") else "claude"
    program = find_claude()
    return f"& {_ps(program)}" if program else "claude"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def settings_files(folder: str) -> list[tuple[str, Path]]:
    """The settings files that apply in a folder, highest precedence first."""
    out: list[tuple[str, Path]] = []
    if folder:
        base = Path(folder) / ".claude"
        out += [("the project's local settings", base / "settings.local.json"),
                ("the project's settings", base / "settings.json")]
    out.append(("your settings", claude_home() / "settings.json"))
    return out


def configured(folder: str, environ: Optional[dict[str, str]] = None) -> dict[str, Any]:
    """What plain `claude` runs with in `folder`: `model` ('' is Claude
    Code's own default), `source` (where it was set), `label`, `custom`
    (a model of the user's own) and `endpoint` (a base URL, when set)."""
    environ = dict(os.environ if environ is None else environ)
    files = [(where, _read_json(path)) for where, path in settings_files(folder)]
    # A settings file's `env` applies as if the shell had it; the shell's
    # own variable is read first, then the files in precedence order.
    env: dict[str, tuple[str, str]] = {}
    for where, data in reversed(files):
        for key, value in (data.get("env") or {}).items() if isinstance(data.get("env"), dict) else []:
            env[str(key)] = (str(value), where)
    for key, value in environ.items():
        if key.startswith("ANTHROPIC_"):
            env[key] = (value, "your environment")

    model, source = "", ""
    if env.get("ANTHROPIC_MODEL", ("", ""))[0]:
        model, source = env["ANTHROPIC_MODEL"][0], env["ANTHROPIC_MODEL"][1]
    else:
        for where, data in files:
            if isinstance(data.get("model"), str) and data["model"].strip():
                model, source = data["model"].strip(), where
                break
    resolved = model
    base = model.split("[")[0].lower()
    if base in _ALIAS_ENV and env.get(_ALIAS_ENV[base], ("", ""))[0]:
        resolved = env[_ALIAS_ENV[base]][0]
    endpoint = env.get("ANTHROPIC_BASE_URL", ("", ""))[0]
    custom = bool(endpoint) or bool(resolved and not is_claude_model(resolved))
    return {"model": model, "resolved": resolved, "source": source, "endpoint": endpoint,
            "custom": custom, "label": model_label(resolved) if resolved else ""}


def is_claude_model(model: str) -> bool:
    base = model.split("[")[0].strip().lower()
    return base in ALIASES or base.startswith("claude-")


def model_label(model: str) -> str:
    """A model as people say it: `claude-opus-5-5` is Opus 5.5,
    `claude-sonnet-4-5-20250929` Sonnet 4.5, `sonnet[1m]` Sonnet (1M).
    Anything else - a model of the user's own - as it is written."""
    text = (model or "").strip()
    long = "[1m]" in text.lower()
    base = re.sub(r"\[[^\]]*\]$", "", text).strip()
    low = base.lower()
    label = ""
    if low in ALIASES:
        label = "Opus" if low == "best" else low.capitalize() if low != "opusplan" else "Opus plan mode"
    elif low.startswith("claude-"):
        parts = [p for p in low[len("claude-"):].split("-") if not re.fullmatch(r"\d{8}", p)]
        family = next((p for p in parts if p in _FAMILIES), "")
        numbers = [p for p in parts if p.isdigit()]
        if family:
            label = family.capitalize() + (" " + ".".join(numbers[:2]) if numbers else "")
    if not label:
        return text
    return f"{label} (1M)" if long else label


def model_version(model: str) -> tuple[int, ...]:
    """`claude-opus-5-5` is (5, 5): to tell the newest of a family."""
    parts = re.sub(r"\[[^\]]*\]$", "", model.lower()).split("-")
    return tuple(int(p) for p in parts if p.isdigit() and len(p) < 8)


def _ps(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def launch_line(*, model: str = "", resume: str = "", cont: bool = False, args: str = "",
                program: str = "claude") -> str:
    """The PowerShell line that starts Claude: `program` (`in_powershell`),
    then what was asked. `args` is a line the user wrote in Settings, kept as
    written."""
    bits = [program]
    if resume:
        bits += ["--resume", _ps(resume)]
    elif cont:
        bits.append("--continue")
    if model:
        bits += ["--model", _ps(model)]
    if args.strip():
        bits.append(args.strip())
    return " ".join(bits)
