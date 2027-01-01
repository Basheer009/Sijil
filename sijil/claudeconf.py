"""Claude Code's own settings, read and changed (3.15).

Where they live (https://code.claude.com/docs/en/settings):

    ~/.claude/settings.json               the user's, everywhere
    <project>/.claude/settings.json       the project's, in git
    <project>/.claude/settings.local.json the project's, on this computer only
    ~/.claude.json                        Claude Code's own state: the user's
                                          MCP servers, and per folder the ones
                                          switched off (`disabledMcpServers`)
    <project>/.mcp.json                   the project's MCP servers, in git

A project's local file beats its shared one, which beats the user's.

Three rules keep this from breaking Claude Code, or being broken by it:

- Sijil changes only the keys in `CATALOGUE` and the few lists it knows (MCP,
  plugins, skills, agents), one value at a time through `jsonedit`.
  Everything else is shown, never written.
- A value of a shape Sijil does not know makes that row view-only; a file that
  does not parse makes the whole file view-only.
- Under a project it writes `settings.local.json`, which stays out of git.

No HTTP and no database here; `claudeapi` has the routes.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from . import claudecli, claudeguide, jsonedit
from .claudecli import claude_home
from .config import DATA_DIR
from .jsonedit import REMOVE, EditProblem
from .tokens import about

# ── the files ───────────────────────────────────────────────────────────────


def claude_json() -> Path:
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(override) / ".claude.json" if override else Path.home() / ".claude.json"


def norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)) if path else ""


def file_of(which: str, folder: str = "") -> Path:
    if which == "user":
        return claude_home() / "settings.json"
    if which == "claude":
        return claude_json()
    if not folder:
        raise EditProblem("that file belongs to a project")
    base = Path(folder)
    return {"local": base / ".claude" / "settings.local.json",
            "project": base / ".claude" / "settings.json",
            "mcp": base / ".mcp.json"}[which]


NAMES = {"user": "your settings", "project": "the project's shared settings",
         "local": "this project's own settings", "claude": "Claude Code's own file", "mcp": ".mcp.json"}


def load(path: Path) -> dict[str, Any]:
    """A file as read: `data` ({} when missing), and `ok` false - with why -
    when it is there but cannot be understood. Then nothing writes to it."""
    out: dict[str, Any] = {"path": str(path), "exists": False, "ok": True, "error": "", "data": {}}
    try:
        text = path.read_bytes().decode("utf-8-sig")
        out["exists"] = True
    except (FileNotFoundError, NotADirectoryError):
        return out
    except (OSError, UnicodeDecodeError) as exc:
        return {**out, "exists": True, "ok": False, "error": f"It could not be read: {exc}"}
    if not text.strip():
        return out
    try:
        data = json.loads(text)
    except ValueError as exc:
        return {**out, "ok": False, "error": f"It is not valid JSON ({exc}). Claude Code skips such a file."}
    if not isinstance(data, dict):
        return {**out, "ok": False, "error": "It does not hold settings."}
    out["data"] = data
    return out


def layers(folder: str) -> list[tuple[str, dict[str, Any]]]:
    """The settings files that apply in a folder, strongest first. In the
    home folder the "project" file is the user's own: it is listed once."""
    which = []
    if folder and norm(str(Path(folder) / ".claude")) != norm(str(claude_home())):
        which = ["local", "project"]
    return [(w, load(file_of(w, folder))) for w in [*which, "user"]]


def target(folder: str) -> str:
    """The file a change is written to: the project's own, or the user's."""
    return "local" if folder and norm(str(Path(folder) / ".claude")) != norm(str(claude_home())) else "user"


BACKUPS = DATA_DIR / "claude-backups"
BACKUPS_KEEP = 10


def _backup(path: Path, raw: bytes) -> None:
    """The file as it was, kept beside the notebook: ten of each."""
    BACKUPS.mkdir(parents=True, exist_ok=True)
    tag = hashlib.sha256(norm(str(path)).encode()).hexdigest()[:8]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (BACKUPS / f"{tag}_{stamp}_{path.name}").write_bytes(raw)
    for old in sorted(BACKUPS.glob(f"{tag}_*"))[:-BACKUPS_KEEP]:
        old.unlink(missing_ok=True)


def save(which: str, folder: str, keys: list[str], value: Any) -> bool:
    if value is REMOVE:
        # The last thing in a group takes the group with it.
        data = load(file_of(which, folder))["data"]
        while len(keys) > 1:
            group = _at(data, keys[:-1])
            if not isinstance(group, dict) or set(group) != {keys[-1]}:
                break
            keys = keys[:-1]
    return save_file(file_of(which, folder), keys, value)


def save_file(path: Path, keys: list[str], value: Any) -> bool:
    return save_all(path, [(keys, value)])


def save_all(path: Path, edits: list[tuple[list[str], Any]]) -> bool:
    return jsonedit.write(path, edits, lock=norm(str(path)) == norm(str(claude_json())), backup=_backup)


# ── what must not be shown or stored ────────────────────────────────────────

HIDDEN = "(hidden)"
_SECRET_KEY = re.compile(r"key|token|secret|passw|auth|credential|cookie|bearer|session", re.I)
_OPEN_ENV = re.compile(r"^(CLAUDE_CODE_|DISABLE_|ENABLE_|MAX_|BASH_|MCP_)", re.I)
_TOKENISH = re.compile(
    r"(?i:bearer\s+)\S+"
    r"|\b(?:sk|pk|ghp|gho|ghs|glpat|xox[abp]|AIza|ya29|eyJ)[-_A-Za-z0-9.]{10,}"
    r"|(?<![\w/\\.-])(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}(?![\w/\\.-])")
_FLAGGED = re.compile(r"(?i)(--?[\w-]*(?:key|token|secret|password|auth)[\w-]*[= ]+)(\S+)")
_URL = re.compile(r"(?i)(https?://)(?:[^/\s@]+@)?([^\s?#\"']+)(\?[^\s\"']*)?")


def scrub(text: str) -> str:
    """Text with anything that looks like a key or a token taken out."""
    text = _URL.sub(lambda m: m.group(1) + m.group(2) + ("?…" if m.group(3) else ""), text)
    text = _FLAGGED.sub(lambda m: m.group(1) + HIDDEN, text)
    return _TOKENISH.sub(HIDDEN, text)


def clean(value: Any, keys: tuple[str, ...] = ()) -> Any:
    """A value with its secrets hidden: what may be shown, kept, compared."""
    name = keys[-1] if keys else ""
    parent = keys[-2] if len(keys) > 1 else ""
    if isinstance(value, dict):
        return {k: clean(v, (*keys, str(k))) for k, v in value.items()}
    if isinstance(value, list):
        out, hide = [], False
        for item in value:
            if hide and isinstance(item, str) and not item.startswith("-"):
                out.append(HIDDEN)
                hide = False
                continue
            # `--api-key`, then its value as the next argument
            hide = isinstance(item, str) and item.startswith("-") and "=" not in item and bool(_SECRET_KEY.search(item))
            out.append(clean(item, keys))
        return out
    if isinstance(value, bool) or value is None:
        return value
    if parent in ("env", "headers"):
        # A switch or a number of Claude Code's own is worth reading; anything
        # else in there may be a key.
        plain = re.fullmatch(r"\d{1,9}|true|false|on|off|yes|no", str(value), re.I)
        return value if plain and _OPEN_ENV.match(name) else HIDDEN
    if isinstance(value, str):
        # `oauth.clientSecret`, `apiKeyHelper` (a command: shown, scrubbed)
        if _SECRET_KEY.search(name) and name not in ("apiKeyHelper", "preferredNotifChannel") and len(value) > 11 \
                and " " not in value and "/" not in value:
            return HIDDEN
        return scrub(value)
    return value


# ── the settings Sijil knows ────────────────────────────────────────────────
# `type` is choice, bool or text. `default` is what Claude Code does when it is
# not set; `wins` is the value that beats every other file wherever it is
# set. `user` ones are the same in every project, so a project does not list
# them. `env` is a variable that overrides it.


def _opt(*pairs: tuple[Any, str]) -> list[dict[str, Any]]:
    return [{"value": v, "label": text} for v, text in pairs]


CATALOGUE: list[dict[str, Any]] = [
    {"group": "Context", "key": "autoCompactWindow", "label": "Context size", "type": "choice", "number": True,
     "min": 100_000, "env": "CLAUDE_CODE_AUTO_COMPACT_WINDOW",
     "hint": "How long a chat can get before Claude shortens it.",
     "options": _opt((100_000, "100K"), (150_000, "150K"), (200_000, "200K"), (300_000, "300K"), (400_000, "400K"),
                     (500_000, "500K"), (750_000, "750K"), (1_000_000, "1M - all of it"))},
    {"group": "Context", "key": "autoCompactEnabled", "label": "Shorten long chats", "type": "bool", "default": True,
     "hint": "By itself, when a chat reaches the size above."},
    {"group": "Context", "key": "autoMemoryEnabled", "label": "Claude's memory", "type": "bool", "default": True,
     "hint": "Notes it keeps about a project between sessions."},
    {"group": "Context", "key": "includeGitInstructions", "label": "Git help", "type": "bool", "default": True,
     "hint": "Claude starts out knowing your git state and how to commit."},
    {"group": "Context", "key": "disableBundledSkills", "label": "Turn off built-in skills", "type": "bool",
     "default": False, "hint": "The ones that come with Claude Code."},

    {"group": "Model", "key": "model", "label": "Model", "type": "choice",
     "env": "ANTHROPIC_MODEL",
     "hint": "Which Claude a new session uses.",
     "options": _opt(("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku"), ("fable", "Fable"),
                     ("opusplan", "Opus to plan, Sonnet to work"))},
    # A project's only: the newest models do not read it from the user's file,
    # so everywhere it is a row per model instead (`model_row`).
    {"group": "Model", "key": "effortLevel", "label": "Effort", "type": "choice", "place": True,
     "env": "CLAUDE_CODE_EFFORT_LEVEL",
     "hint": "How hard Claude thinks before it answers.",
     "options": _opt(("low", "Low"), ("medium", "Medium"), ("high", "High"), ("xhigh", "Extra high"))},
    {"group": "Model", "key": "language", "label": "Language", "type": "text",
     "hint": "The language Claude answers in."},
    {"group": "Model", "key": "outputStyle", "label": "Answer style", "type": "choice",
     "hint": "How Claude writes its answers.",
     "options": _opt(("Concise", "Concise"), ("Explanatory", "Explanatory"), ("Learning", "Learning"),
                     ("Proactive", "Proactive"))},

    {"group": "Permissions", "key": "permissions.defaultMode", "label": "Asking permission", "type": "choice",
     "hint": "What Claude may do without asking you.",
     "options": _opt(("default", "Ask before changes"), ("acceptEdits", "Edit files without asking"),
                     ("plan", "Plan first"), ("dontAsk", "Refuse instead of asking"), ("auto", "Auto")),
     "everywhere_only": ["auto"]},

    {"group": "While it works", "key": "fileCheckpointingEnabled", "label": "Undo points", "type": "bool",
     "default": True, "hint": "Lets /rewind undo Claude's edits."},
    {"group": "While it works", "key": "enableArtifact", "label": "Web pages (artifacts)", "type": "bool", "default": True, "wins": False,
     "hint": "Claude may publish private pages on claude.ai."},
    {"group": "While it works", "key": "verbose", "label": "Show full output", "type": "bool", "default": False,
     "hint": "Everything each command prints, not one line."},
    {"group": "While it works", "key": "showThinkingSummaries", "label": "Show its thinking", "type": "bool",
     "default": False, "hint": "A summary, when you press Ctrl+O."},
    {"group": "While it works", "key": "promptSuggestionEnabled",
     "telemetry": "CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION", "label": "Guess my next message", "type": "bool",
     "default": True, "hint": "In grey, in the box you type in."},
    {"group": "While it works", "key": "awaySummaryEnabled", "label": "Recap when you come back", "type": "bool",
     "default": True, "hint": "One line about where the session was."},

    {"group": "How it looks", "key": "theme", "label": "Colours", "type": "choice", "user": True,
     "hint": "In the terminal.",
     "options": _opt(("auto", "Follow the terminal"), ("dark", "Dark"), ("light", "Light"),
                     ("dark-daltonized", "Dark, colour-blind friendly"), ("light-daltonized", "Light, colour-blind friendly"),
                     ("dark-ansi", "Dark, the terminal's colours"), ("light-ansi", "Light, the terminal's colours"))},
    {"group": "How it looks", "key": "tui", "label": "Screen", "type": "choice", "user": True,
     "hint": "Like an app, or like any command.",
     "options": _opt(("fullscreen", "Full screen"), ("default", "Classic"))},
    {"group": "How it looks", "key": "editorMode", "label": "Typing keys", "type": "choice", "user": True,
     "hint": "How the box you type in behaves.", "options": _opt(("normal", "Normal"), ("vim", "Vim"))},
    {"group": "How it looks", "key": "preferredNotifChannel", "label": "Notifications", "type": "choice",
     "user": True, "hint": "When it finishes, or needs you.",
     "options": _opt(("auto", "Automatic"), ("terminal_bell", "Ring the terminal's bell"),
                     ("notifications_disabled", "None"))},
    {"group": "How it looks", "key": "showTurnDuration", "label": "Show how long it took", "type": "bool", "default": True,
     "user": True, "hint": "After each answer."},
    {"group": "How it looks", "key": "spinnerTipsEnabled", "label": "Tips while you wait", "type": "bool", "default": True,
     "user": True, "hint": "About Claude Code."},
    {"group": "How it looks", "key": "prefersReducedMotion", "label": "Less motion", "type": "bool", "default": False,
     "user": True, "hint": "Fewer animations."},

    {"group": "Housekeeping", "key": "cleanupPeriodDays", "label": "Keep chats for", "type": "choice", "number": True,
     "min": 1, "user": True,
     "hint": "Then Claude Code deletes them.",
     "options": _opt((7, "7 days"), (30, "30 days"), (60, "60 days"), (90, "90 days"), (180, "6 months"), (365, "A year"))},
    {"group": "Housekeeping", "key": "autoUpdatesChannel", "label": "Updates", "type": "choice", "user": True,
     "hint": "How soon new versions arrive.",
     "options": _opt(("latest", "The latest"), ("stable", "Stable"))},
    {"group": "Housekeeping", "key": "remoteControlAtStartup", "label": "Remote Control", "type": "bool", "default": False,
     "user": True, "hint": "Reach your sessions from your phone."},
]

# Not a row of its own: the switch over the claude.ai connectors, in MCP.
CONNECTORS: dict[str, Any] = {
    "group": "", "key": "disableClaudeAiConnectors", "label": "Connectors from claude.ai", "type": "bool",
    "default": False, "wins": True, "hint": ""}

_KNOWN = {row["key"]: row for row in [*CATALOGUE, CONNECTORS]}

# The settings kept for one model, in `modelSettings`, by what the page calls them.
_PER_MODEL = {"effort": "effortLevel", "window": "autoCompactWindow"}
# The effort each starts at, where it is known; a newer model says "its own".
_EFFORT_DEFAULT = {"claude-fable-5-2": "Medium", "claude-opus-5-6": "Medium", "claude-sonnet-5-6": "Medium",
                   "claude-opus-5-5": "Medium", "claude-sonnet-5-5": "Medium", "claude-fable-5-1": "High",
                   "claude-haiku-5-5": "Medium", "claude-opus-5": "High", "claude-sonnet-5": "High",
                   "claude-opus-4-8": "High", "claude-opus-4-7": "Extra high", "claude-opus-4-6": "High",
                   "claude-sonnet-4-6": "High"}
# Two that are always offered, until History knows which models are used.
_MODELS = ["claude-opus-5-6", "claude-sonnet-5-6"]


def model_row(kind: str, model: str) -> dict[str, Any]:
    """A row for what is saved for one model: where `/effort` and
    `/autocompact` write, and the only place the newest models read."""
    base = _KNOWN[_PER_MODEL[kind]]
    name = claudecli.model_label(model)
    options = [*_opt(("auto", "Claude Code's own")), *base["options"]] if kind == "window" else base["options"]
    return {"group": base["group"], "key": f"{kind}:{model}", "label": f"{base['label']} - {name}", "type": "choice",
            "path": ["modelSettings", model, _PER_MODEL[kind]], "min": base.get("min", 0), "env": base["env"],
            "options": options, "values": [o["value"] for o in options], "number": kind == "window",
            "hint": base["hint"] if kind == "effort" else "For this model only.",
            "standard": _EFFORT_DEFAULT.get(model) if kind == "effort" else None}


def _takes_effort(model: str) -> bool:
    version = claudecli.model_version(model)
    return model.startswith("claude-") and version >= ((5, 5) if "haiku" in model else (4, 6))


def model_rows(data: dict[str, Any], used: list[str]) -> list[dict[str, Any]]:
    """Everywhere's rows per model: an effort for each in use, and a context
    size only where one was saved."""
    saved = data.get("modelSettings")
    saved = {m: v for m, v in saved.items() if isinstance(v, dict)} if isinstance(saved, dict) else {}
    used = [re.sub(r"(-\d{8})?(\[1m\])?$", "", m) for m in used]
    models = dict.fromkeys([m for m in used if _takes_effort(m)][:3] or _MODELS)
    models |= dict.fromkeys(m for m, v in saved.items() if "effortLevel" in v)
    return [*[model_row("window", m) for m, v in saved.items() if "autoCompactWindow" in v],
            *[model_row("effort", m) for m in models]]


# Shown in a section of their own.
_ELSEWHERE = {"enabledPlugins", "skillOverrides", "disabledMcpjsonServers", "disableClaudeAiConnectors", "$schema"}


def _get(data: dict[str, Any], key: str) -> Any:
    here: Any = data
    for part in key.split("."):
        if not isinstance(here, dict) or part not in here:
            return None
        here = here[part]
    return here


def _at(data: Any, path: list[str]) -> Any:
    for part in path:
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def _path(row: dict[str, Any]) -> list[str]:
    return row.get("path") or row["key"].split(".")


def _fits(row: dict[str, Any], value: Any) -> bool:
    """Whether Sijil knows this value well enough to offer to change it."""
    if "values" in row and value == "auto" and "auto" in row["values"]:
        return True
    if row["type"] == "bool":
        return isinstance(value, bool)
    if row.get("number"):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, str)


def setting(row: dict[str, Any], files: list[tuple[str, dict[str, Any]]], mine: str) -> dict[str, Any]:
    """One setting as it stands: its `value` (null when nothing sets it),
    the file that decides (`source`), whether that is the one Sijil writes
    (`here`), what applies without that (`base`), and why it cannot be
    changed, if it cannot (`locked`)."""
    found = [(which, _at(f["data"], _path(row))) for which, f in files]
    given = [(which, value) for which, value in found if value is not None]
    source, value = given[0] if given else ("", None)
    if "wins" in row:
        forced = next(((w, v) for w, v in given if v is row["wins"]), None)
        if forced:
            source, value = forced
    here = next((v for w, v in given if w == mine), None)
    locked = ""
    if here is not None and not _fits(row, here):
        locked = "It is set to something Sijil does not know, so it is left alone."
    elif "wins" in row and source and source != mine and value is row["wins"]:
        locked = f"Decided in {NAMES[source]}; nothing else can change it."
    note = ""
    if row.get("env"):
        for _, f in files:
            env = f["data"].get("env")
            if isinstance(env, dict) and row["env"] in env:
                note = f"Something stronger decides this: {row['env']}, under env below."
    if row.get("telemetry"):
        env = {k: v for _, f in reversed(files) for k, v in (f["data"].get("env") or {}).items()} \
            if all(isinstance(f["data"].get("env") or {}, dict) for _, f in files) else {}
        if env.get("DISABLE_TELEMETRY") and row["telemetry"] not in env:
            note = "Does nothing now: it needs telemetry, and DISABLE_TELEMETRY is set under env below."
    out = {k: v for k, v in row.items()
           if k not in ("wins", "env", "everywhere_only", "min", "place", "path", "values", "telemetry")}
    out["guide"] = claudeguide.GUIDE.get(row["key"].split(":")[0] + ":" if ":" in row["key"] else row["key"])
    if out.pop("standard", None):
        out["guide"] = {**(out["guide"] or {}), "default": row["standard"]}
    base = next((v for w, v in given if w != mine), None)
    options = row.get("options")
    if options is not None:
        if mine == "local":
            options = [o for o in options if o["value"] not in row.get("everywhere_only", [])]
        # A value of the user's own - another model, another size - stays in
        # the list, or the control would show something else.
        extra = [v for v in dict.fromkeys([value, here, base]) if isinstance(v, (str, int, float)) and not isinstance(v, bool)
                 and v not in [o["value"] for o in options]]
        out["options"] = [*options, *_opt(*[(v, str(clean(v))) for v in extra])]
    return {**out, "value": clean(value, (row["key"],)), "source": source, "here": here is not None,
            "base": clean(base, (row["key"],)),
            "locked": locked, "note": note}


def _hook_lines(value: Any) -> list[dict[str, str]]:
    """The hooks as sentences: when, and what runs."""
    out = []
    for event, sets in (value.items() if isinstance(value, dict) else ()):
        for one in sets if isinstance(sets, list) else []:
            for hook in (one.get("hooks") or []) if isinstance(one, dict) else []:
                if isinstance(hook, dict):
                    runs = next((hook[k] for k in ("command", "prompt", "url", "tool") if isinstance(hook.get(k), str)), "")
                    only = f" ({one['matcher']})" if isinstance(one.get("matcher"), str) and one["matcher"] not in ("", "*") else ""
                    out.append({"when": claudeguide.EVENTS.get(event, event) + only, "runs": runs[:400]})
    return out


def settings_view(folder: str, files: list[tuple[str, dict[str, Any]]], used: list[str]) -> dict[str, Any]:
    """`used` are the models answering lately, the most first."""
    mine = target(folder)
    local = mine == "local"
    catalogue = [row for row in CATALOGUE if not (row.get("user") if local else row.get("place"))]
    if not local:
        for row in model_rows(next((f["data"] for w, f in files if w == "user"), {}), used):
            # After the setting it is the one model's answer to.
            after = "autoCompactWindow" if row["key"].startswith("window:") else "model"
            at = max(i for i, r in enumerate(catalogue)
                     if r["key"] == after or (r["key"].split(":")[0] == row["key"].split(":")[0] and ":" in r["key"]))
            catalogue.insert(at + 1, row)
    above = [(w, f) for w, f in files if w != "user"]
    rows = [setting(row, above if row.get("place") else files, mine) for row in catalogue]
    saved = next((f["data"].get("modelSettings") for w, f in files if w == "user"), None)
    sized = [claudecli.model_label(m) for m, v in saved.items() if isinstance(v, dict) and "autoCompactWindow" in v] \
        if isinstance(saved, dict) else []
    for row in rows:
        if row["key"] == "autoCompactWindow" and sized and not row["note"] and row["source"] in ("", "user"):
            row["note"] = f"{', '.join(sized)} {'has a size of its' if len(sized) == 1 else 'have sizes of their'} own" \
                + (", set under Everywhere." if local else ", below.")
    other = []
    known_top = {r["key"].split(".")[0] for r in CATALOGUE if "." not in r["key"]} | _ELSEWHERE
    for which, f in files:
        for key, value in f["data"].items():
            if key in known_top and not (key == "effortLevel" and which == "user"):
                continue
            if key == "permissions" and isinstance(value, dict):
                value = {k: v for k, v in value.items() if k != "defaultMode"}
                if not value:
                    continue
            if key == "modelSettings" and which == "user" and isinstance(value, dict):
                # What has a row of its own, everywhere.
                value = {m: {k: x for k, x in v.items() if k not in _PER_MODEL.values()} if isinstance(v, dict) else v
                         for m, v in value.items()}
                value = {m: v for m, v in value.items() if v}
                if not value:
                    continue
            about, default = claudeguide.ABOUT.get(key, ("", ""))
            shown = clean(value, (key,))
            other.append({"key": key, "file": which, "about": about, "default": default,
                          "lines": _hook_lines(shown) if key == "hooks" else [],
                          "value": json.dumps(shown, indent=2, ensure_ascii=False)[:6000]})
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(row["group"], []).append(row)
    return {"groups": [{"label": g, "rows": r} for g, r in groups.items()], "other": other}


def set_setting(folder: str, key: str, value: Any) -> None:
    """Set one known setting (None takes it out) in the file that is ours."""
    mine = target(folder)
    kind, _, model = key.partition(":")
    if kind in _PER_MODEL and re.fullmatch(r"claude-[a-z0-9][a-z0-9.-]*", model):
        if mine != "user":
            raise EditProblem("that is set for every project")
        row = model_row(kind, model)
    else:
        row = _KNOWN.get(key) or {}
    if not row:
        raise EditProblem("that is not a setting Sijil changes")
    if row.get("place") and mine == "user":
        raise EditProblem("everywhere, it is set for each model")
    if row.get("user") and mine != "user":
        raise EditProblem("that setting is the same in every project")
    now = _at(load(file_of(mine, folder))["data"], _path(row))
    if now is not None and not _fits(row, now):
        raise EditProblem("it is set to something Sijil does not know, so it is left alone")
    if value is not None:
        if not _fits(row, value):
            raise EditProblem("that is not a value it can have")
        if row.get("number") and value != "auto":
            value = int(value)
            if value < row.get("min", 0):
                raise EditProblem(f"the smallest it can be is {row['min']:,}")
        if row["type"] == "text":
            value = " ".join(value.split())
        if mine == "local" and value in row.get("everywhere_only", []):
            raise EditProblem("that can only be set for every project")
        if row["type"] == "choice" and not row.get("number") and key != "model" \
                and value not in [o["value"] for o in row["options"]]:
            raise EditProblem("that is not a value it can have")
    save(mine, folder, _path(row), REMOVE if value in (None, "") else value)


# ── MCP servers ─────────────────────────────────────────────────────────────

_PLUGIN_MCP = (".mcp.json", ".claude-plugin/plugin.json")


def _strings(value: Any) -> list[str]:
    return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []


def repo_of(folder: str) -> str:
    """The folder Claude Code keeps a folder's switches under: its git
    repository's top, or itself. (Not documented; seen with `claude mcp get`
    in a subfolder, 2.1.339: the subfolder's own entry is not read.)"""
    here = Path(folder)
    return next((str(p) for p in (here, *here.parents) if (p / ".git").exists()), folder)


def _entry_keys(data: dict[str, Any], folder: str) -> list[str]:
    """Claude Code's `projects` keys for a folder: it has written both
    slashes over time."""
    projects = data.get("projects")
    if not isinstance(projects, dict) or not folder:
        return []
    want = norm(repo_of(folder))
    return [k for k in projects if norm(k) == want and isinstance(projects[k], dict)]


def _disabled(data: dict[str, Any], folder: str) -> set[str]:
    return {n for k in _entry_keys(data, folder) for n in _strings(data["projects"][k].get("disabledMcpServers"))}


def _server_line(conf: Any) -> str:
    if not isinstance(conf, dict):
        return ""
    if conf.get("url"):
        return scrub(str(conf["url"]))
    args = clean([str(a) for a in conf.get("args") or []]) if isinstance(conf.get("args"), list) else []
    return " ".join([str(conf.get("command") or ""), *args])[:300]


def _servers(value: Any) -> dict[str, Any]:
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else {}


def mcp_view(folder: str, files: list[tuple[str, dict[str, Any]]], plugins: list[dict[str, Any]],
             claude: dict[str, Any], folders: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Every MCP server a session here would meet, and whether it would
    connect. Under Everywhere: the ones every project gets, each with the
    projects it is switched off in."""
    data = claude["data"]
    off = _disabled(data, folder)
    found: dict[str, dict[str, Any]] = {}

    def add(name: str, source: str, line: str = "", **more: Any) -> None:
        found[name] = {"name": name, "source": source, "line": line, "label": name, "locked": "", "note": "",
                       "on": name not in off, **more}

    # Names switched off somewhere that nothing here defines: Claude Code's own.
    projects = data.get("projects") if isinstance(data.get("projects"), dict) else {}
    ours = {norm(f["folder"]) for f in folders}
    local_names = {n for p in projects.values() if isinstance(p, dict) for n in _servers(p.get("mcpServers"))}
    for path, entry in projects.items():
        if isinstance(entry, dict) and (norm(path) in ours or norm(path) == norm(folder)):
            for name in _strings(entry.get("disabledMcpServers")):
                if not name.startswith(("plugin:", "claude.ai ")) and name not in local_names:
                    add(name, "builtin")
    for name in _strings(data.get("claudeAiMcpEverConnected")):
        add(name, "connector", label=name.removeprefix("claude.ai "))
    for plugin in plugins:
        for name, conf in plugin["servers"].items():
            if plugin["on"]:
                add(f"plugin:{plugin['name']}:{name}", "plugin", _server_line(conf), label=name, plugin=plugin["name"])
    for name, conf in _servers(data.get("mcpServers")).items():
        add(name, "user", _server_line(conf))
    if folder:
        mcpjson = load(file_of("mcp", folder))
        rejected = {w: _strings(f["data"].get("disabledMcpjsonServers")) for w, f in files}
        old = [n for k in _entry_keys(data, folder) for n in _strings(projects[k].get("disabledMcpjsonServers"))]
        approved = any(f["data"].get("enableAllProjectMcpServers") is True for _, f in files)
        approved_names = {n for _, f in files for n in _strings(f["data"].get("enabledMcpjsonServers"))}
        approved_names |= {n for k in _entry_keys(data, folder) for n in _strings(projects[k].get("enabledMcpjsonServers"))}
        for name, conf in _servers(mcpjson["data"].get("mcpServers")).items():
            by = [w for w, names in rejected.items() if name in names]
            on = name not in off and not by and name not in old
            add(name, "project", _server_line(conf), on=on,
                locked=f"Refused in {NAMES[by[0]]}." if by and "local" not in by and target(folder) == "local" else "",
                note="Claude Code asks about it at the start of the next session."
                     if on and not approved and name not in approved_names else "")
        for key in _entry_keys(data, folder):
            for name, conf in _servers(projects[key].get("mcpServers")).items():
                add(name, "local", _server_line(conf))
    connectors = setting(CONNECTORS, files, target(folder))
    known_folder = bool(_entry_keys(data, folder)) if folder else True
    where = []
    if not folder:
        for f in folders:
            if _entry_keys(data, f["folder"]):
                where.append({**f, "off": sorted(_disabled(data, f["folder"]))})
    order = {"project": 0, "local": 1, "user": 2, "plugin": 3, "connector": 4, "builtin": 5}
    servers = sorted(found.values(), key=lambda s: (order[s["source"]], s["label"].lower()))
    for s in servers:
        if folder and not known_folder and s["source"] != "project":
            s["locked"] = "Open Claude Code in this folder once first."
        if s["source"] == "connector" and connectors["value"] is True:
            s["on"], s["note"] = False, "Every connector is off here."
    repo = repo_of(folder) if folder else ""
    return {"servers": servers, "connectors": connectors, "folders": where,
            "repo": repo if norm(repo) != norm(folder) else "",
            "error": "" if claude["ok"] else claude["error"]}


def _names(holder: dict[str, Any], field: str) -> list[str]:
    """One of the lists of servers, when it is a list of names."""
    names = holder.get(field)
    if names is not None and (not isinstance(names, list) or len(_strings(names)) != len(names)):
        raise EditProblem("the list of servers is kept in a way Sijil does not know")
    return names or []


def set_mcp(folders: list[str], name: str, on: bool) -> None:
    """Switch one server on or off in each of these folders. Claude Code's
    own file is written once for all of them."""
    claude = load(claude_json())
    if not claude["ok"]:
        raise EditProblem(f"{NAMES['claude']} could not be read")
    data = claude["data"]
    edits: dict[tuple[str, str], tuple[list[str], Any]] = {}
    local: list[tuple[Path, list[str]]] = []
    for folder in folders:
        mine = target(folder)
        if mine == "local" and name in _servers(load(file_of("mcp", folder))["data"].get("mcpServers")):
            # The project's own: refused in its local settings, the
            # documented way. Switching it on looks in the other lists too.
            path = file_of(mine, folder)
            names = _names(load(path)["data"], "disabledMcpjsonServers")
            if (name in names) == on:
                local.append((path, [n for n in names if n != name] if on else [*names, name]))
            if not on:
                continue
        keys = _entry_keys(data, folder)
        if not keys and not on:
            raise EditProblem("Claude Code has not been opened in this folder yet. Open it once, then try again")
        for key in keys:
            for field in ("disabledMcpServers", *(["disabledMcpjsonServers"] if on else [])):
                names = _names(data["projects"][key], field)
                if (name in names) == on:
                    edits[key, field] = (["projects", key, field],
                                         [n for n in names if n != name] if on else [*names, name])
    for path, names in local:
        save_file(path, ["disabledMcpjsonServers"], names or REMOVE)
    if edits:
        save_all(claude_json(), list(edits.values()))
        # What was asked must be what is there: a running session writes it too.
        after = load(claude_json())["data"]
        projects = after.get("projects") if isinstance(after.get("projects"), dict) else {}
        if any((name in _strings((projects.get(key) or {}).get(field))) == on for key, field in edits):
            raise EditProblem("Claude Code wrote over the change. Try again, or use /mcp in a session there")


# ── plugins ─────────────────────────────────────────────────────────────────


def _front(path: Path) -> dict[str, str]:
    """`name` and `description` from a markdown file's front matter."""
    try:
        with path.open(encoding="utf-8-sig", errors="replace") as fh:
            head = fh.read(12_000)
    except OSError:
        return {}
    match = re.match(r"---\r?\n(.*?)\r?\n---", head, re.S)
    if not match:
        return {}
    out: dict[str, str] = {}
    key = ""
    for line in match.group(1).splitlines():
        found = re.match(r"([A-Za-z_-]+):\s*(.*)$", line)
        if found:
            key, text = found.group(1), found.group(2).strip()
            out[key] = "" if text in ("|", ">", "|-", ">-") else text.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def tokens(*texts: str) -> int:
    """About how many tokens some text is."""
    return about(sum(len(t) for t in texts))


def _skills_in(base: Path) -> list[dict[str, Any]]:
    out = []
    try:
        folders = sorted(p for p in base.iterdir() if p.is_dir())
    except OSError:
        return out
    for folder in folders:
        path = folder / "SKILL.md"
        if path.is_file():
            front = _front(path)
            about = " ".join(x for x in (front.get("description", ""), front.get("when_to_use", "")) if x)
            quiet = front.get("disable-model-invocation", "").lower() == "true"
            out.append({"name": front.get("name") or folder.name, "about": about[:1536], "path": str(path),
                        "tokens": 0 if quiet else tokens(folder.name, about[:1536])})
    return out


def _agents_in(base: Path) -> list[dict[str, Any]]:
    out = []
    try:
        files = sorted(base.rglob("*.md"))
    except OSError:
        return out
    for path in files:
        front = _front(path)
        if front.get("name"):
            out.append({"name": front["name"], "about": front.get("description", "").replace("\\n", " "),
                        "path": str(path), "tokens": tokens(front["name"], front.get("description", ""))})
    return out


def plugins_view(folder: str, files: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    installed = load(claude_home() / "plugins" / "installed_plugins.json")["data"].get("plugins")
    mine = target(folder)
    out = []
    for pid, copies in (installed.items() if isinstance(installed, dict) else []):
        copies = [c for c in copies if isinstance(c, dict)] if isinstance(copies, list) else []
        here = [c for c in copies if c.get("scope") == "user"
                or (folder and norm(str(c.get("projectPath") or "")) == norm(folder))]
        if not here:
            continue
        root = Path(str(here[0].get("installPath") or ""))
        about = load(root / ".claude-plugin" / "plugin.json")["data"] if here[0].get("installPath") else {}
        given = [(w, f["data"]["enabledPlugins"][pid]) for w, f in files
                 if isinstance(f["data"].get("enabledPlugins"), dict) and pid in f["data"]["enabledPlugins"]]
        source, on = given[0] if given else ("", False)
        listed = about.get("skills")
        if isinstance(listed, list):
            skills = [s for p in _strings(listed) for s in ([{"tokens": 0, **x} for x in [_skill_at(root / p)] if x])]
        else:
            skills = _skills_in(root / "skills")
        agents = _agents_in(root / "agents") if (root / "agents").is_dir() else []
        commands = list((root / "commands").glob("*.md")) if (root / "commands").is_dir() else []
        servers: dict[str, Any] = {}
        for name in _PLUGIN_MCP:
            servers.update(_servers(load(root / name)["data"].get("mcpServers")))
        if not servers and (root / ".mcp.json").is_file():
            # The other shape a plugin's file takes: the servers at the top.
            servers = {k: v for k, v in load(root / ".mcp.json")["data"].items()
                       if isinstance(v, dict) and ("command" in v or "url" in v)}
        out.append({
            "id": pid, "name": pid.split("@")[0], "from": pid.partition("@")[2],
            "about": str(about.get("description") or ""), "version": str(here[0].get("version") or ""),
            "on": on is True, "source": source, "here": any(w == mine for w, _ in given),
            "locked": "" if isinstance(on, bool) else "It is set to something Sijil does not know.",
            "skills": len(skills), "agents": len(agents), "commands": len(commands), "servers": servers,
            "tokens": sum(s["tokens"] for s in [*skills, *agents]),
        })
    return sorted(out, key=lambda p: p["name"].lower())


def _skill_at(folder: Path) -> Optional[dict[str, Any]]:
    path = folder if folder.name == "SKILL.md" else folder / "SKILL.md"
    if not path.is_file():
        return None
    front = _front(path)
    quiet = front.get("disable-model-invocation", "").lower() == "true"
    return {"name": front.get("name") or path.parent.name,
            "tokens": 0 if quiet else tokens(front.get("name", ""), front.get("description", ""))}


def set_plugin(folder: str, pid: str, on: Optional[bool]) -> None:
    installed = load(claude_home() / "plugins" / "installed_plugins.json")["data"].get("plugins")
    mine = target(folder)
    now = load(file_of(mine, folder))["data"].get("enabledPlugins")
    if now is not None and not isinstance(now, dict):
        raise EditProblem("the list of plugins is not one Sijil knows")
    if pid not in (installed or {}) and pid not in (now or {}):
        raise EditProblem("that plugin is not installed any more")
    if on is None and mine == "user":
        raise EditProblem("a plugin is either on or off")
    save(mine, folder, ["enabledPlugins", pid], REMOVE if on is None else on)


# ── skills and agents ───────────────────────────────────────────────────────

SKILL_STATES = ("on", "name-only", "user-invocable-only", "off")


def skills_view(folder: str, files: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    mine = target(folder)
    found: dict[str, dict[str, Any]] = {}
    places = [("user", claude_home() / "skills")]
    if mine == "local":
        places.append(("project", Path(folder) / ".claude" / "skills"))
    for where, base in places:
        for skill in _skills_in(base):
            found[skill["name"]] = {**skill, "from": where}
    given = [(w, f["data"]["skillOverrides"]) for w, f in files if isinstance(f["data"].get("skillOverrides"), dict)]
    for _, names in given:
        for name in names:
            found.setdefault(name, {"name": name, "about": "", "path": "", "from": "builtin", "tokens": 0})
    for name, skill in found.items():
        source, state = next(((w, names[name]) for w, names in given if name in names), ("", "on"))
        skill.update(state=state, source=source, here=any(w == mine and name in names for w, names in given),
                     locked="" if state in SKILL_STATES else "It is set to something Sijil does not know.")
        if state == "name-only":
            skill["tokens"] = tokens(name)
        elif state != "on":
            skill["tokens"] = 0
    order = {"project": 0, "user": 1, "builtin": 2}
    return sorted(found.values(), key=lambda s: (order[s["from"]], s["name"].lower()))


def set_skill(folder: str, name: str, state: Optional[str]) -> None:
    if state is not None and state not in SKILL_STATES:
        raise EditProblem("that is not something a skill can be")
    mine = target(folder)
    now = load(file_of(mine, folder))["data"].get("skillOverrides")
    if now is not None and not isinstance(now, dict):
        raise EditProblem("the list of skills is not one Sijil knows")
    # Everywhere, "on" is what it is anyway; under a project it may be
    # undoing an "off" from everywhere, so it is written.
    gone = state is None or (mine == "user" and state == "on")
    save(mine, folder, ["skillOverrides", name], REMOVE if gone else state)


def _denied(data: dict[str, Any], name: str) -> list[str]:
    rules = _get(data, "permissions.deny")
    return [r for r in _strings(rules) if r in (f"Agent({name})", f"Task({name})")]


def agents_view(folder: str, files: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    mine = target(folder)
    found: dict[str, dict[str, Any]] = {}
    places = [("user", claude_home() / "agents")]
    if mine == "local":
        places.append(("project", Path(folder) / ".claude" / "agents"))
    for where, base in places:
        for agent in _agents_in(base):
            found[agent["name"]] = {**agent, "from": where}
    for name, agent in found.items():
        by = [w for w, f in files if _denied(f["data"], name)]
        agent.update(on=not by, here=mine in by,
                     locked=f"Off in {NAMES[by[0]]}." if by and (mine not in by or len(by) > 1) else "")
        if by:
            agent["tokens"] = 0
    order = {"project": 0, "user": 1}
    return sorted(found.values(), key=lambda a: (order[a["from"]], a["name"].lower()))


def set_agent(folder: str, name: str, on: bool) -> None:
    if not name or len(name) > 100 or re.search(r"[()\n]", name):
        raise EditProblem("that is not an agent's name")
    mine = target(folder)
    data = load(file_of(mine, folder))["data"]
    rules = _get(data, "permissions.deny")
    if rules is not None and (not isinstance(rules, list) or len(_strings(rules)) != len(rules)):
        raise EditProblem("the list of what Claude may not do is not one Sijil knows")
    rules = rules or []
    mine_rules = _denied(data, name)
    if on and mine_rules:
        save(mine, folder, ["permissions", "deny"], [r for r in rules if r not in mine_rules] or REMOVE)
    elif not on and not mine_rules:
        save(mine, folder, ["permissions", "deny"], [*rules, f"Agent({name})"])


# ── what changed ────────────────────────────────────────────────────────────
# Each file is kept as a flat list of its values, secrets hidden; the next
# look is compared with it. `~/.claude.json` is mostly counters and caches,
# so only these parts of it count.

_GLOBAL_KEYS = ("mcpServers", "theme", "verbose", "editorMode", "autoCompactEnabled", "remoteControlAtStartup",
                "respectGitignore", "preferredNotifChannel", "autoConnectIde", "autoInstallIdeExtension",
                "claudeInChromeDefaultEnabled", "copyFullResponse", "copyOnSelect", "defaultToAgentsView", "diffTool",
                "externalEditorContext", "leftArrowOpensAgents", "prStatusFooterEnabled")
_PROJECT_KEYS = ("mcpServers", "disabledMcpServers", "enabledMcpServers", "enabledMcpjsonServers",
                 "disabledMcpjsonServers")


def watched(folders: Iterable[str]) -> list[dict[str, str]]:
    """The files whose changes are kept: `kind`, `path`, and the folder."""
    out = [{"kind": "user", "path": str(file_of("user")), "folder": ""},
           {"kind": "claude", "path": str(claude_json()), "folder": ""},
           {"kind": "plugins", "path": str(claude_home() / "plugins" / "installed_plugins.json"), "folder": ""}]
    seen = {norm(f["path"]) for f in out}
    for folder in folders:
        for which in ("local", "project", "mcp"):
            path = str(file_of(which, folder))
            if norm(path) not in seen:
                seen.add(norm(path))
                out.append({"kind": which, "path": path, "folder": folder})
    return out


def _flat(value: Any, keys: tuple[str, ...], out: dict[str, str]) -> None:
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            _flat(inner, (*keys, str(key)), out)
        return
    shown = clean(value, keys)
    text = json.dumps(shown, ensure_ascii=False, sort_keys=True)
    if shown != value:
        # Enough of a mark to see that it changed, and nothing of what it is.
        mark = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:8]
        text += f" #{mark}"
    out[json.dumps(list(keys), ensure_ascii=False)] = text


def picture(kind: str, data: dict[str, Any]) -> dict[str, str]:
    """A file's values, flat: the key's path as JSON -> the value as JSON
    (then ` #mark` when part of it is hidden)."""
    out: dict[str, str] = {}
    if kind == "plugins":
        for pid, copies in _servers(data.get("plugins")).items():
            for copy in copies if isinstance(copies, list) else []:
                if isinstance(copy, dict):
                    where = norm(str(copy.get("projectPath") or "")) if copy.get("scope") != "user" else ""
                    _flat(str(copy.get("version") or ""), tuple(x for x in (pid, where) if x), out)
    elif kind == "claude":
        for key in _GLOBAL_KEYS:
            if key in data:
                _flat(data[key], (key,), out)
        for path, entry in _servers(data.get("projects")).items():
            for key in _PROJECT_KEYS if isinstance(entry, dict) else ():
                # An empty list is Claude Code's way of having none.
                if entry.get(key):
                    _flat(entry[key], ("projects", path, key), out)
    else:
        _flat({k: v for k, v in data.items() if k != "$schema"}, (), out)
        out.pop("[]", None)
    return out


def differences(before: dict[str, str], after: dict[str, str]) -> list[dict[str, Any]]:
    return [{"key": key, "old": before.get(key), "new": after.get(key)}
            for key in dict.fromkeys([*after, *before]) if before.get(key) != after.get(key)]


def stored_value(text: Optional[str]) -> tuple[bool, Any]:
    """A kept value back as it was - or (False, …) when part of it is hidden."""
    if text is None:
        return True, REMOVE
    if re.search(r" #[0-9a-f]{8}$", text):
        return False, None
    try:
        return True, json.loads(text)
    except ValueError:
        return False, None


# ── folders that are gone ───────────────────────────────────────────────────


def _log_dir(path: str) -> Path:
    return claude_home() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", path)


def gone(links: dict[str, dict[str, Any]], kept: Iterable[str] = ()) -> list[dict[str, Any]]:
    """The folders Claude Code or Sijil still keeps something about that are
    not on disk any more - moved, renamed, deleted. `kept` are the ones
    cleaned in part, which Claude Code may not name any more. What is kept
    about each is `cleanup`'s to say."""
    projects = load(claude_json())["data"].get("projects")
    found: dict[str, dict[str, Any]] = {}
    for path in projects if isinstance(projects, dict) else {}:
        found.setdefault(norm(path), {"path": os.path.normpath(path), "claude": True, "link": None})
    for cwd, row in links.items():
        if cwd and row["linked"]:
            found.setdefault(norm(cwd), {"path": os.path.normpath(cwd), "claude": False, "link": None})["link"] = row
    for path in kept:
        found.setdefault(norm(path), {"path": os.path.normpath(path), "claude": False, "link": None})
    out = []
    for item in found.values():
        path = Path(item["path"])
        if path.exists() or not path.is_absolute():
            continue
        logs = _log_dir(item["path"])
        sessions, memory = 0, 0
        # Two folders can share a log folder's name (`a-b`, `a b`): left out
        # when a folder that is still there owns it too.
        shared = any(other is not item and Path(other["path"]).exists()
                     and _log_dir(other["path"]).name.lower() == logs.name.lower() for other in found.values())
        if logs.is_dir():
            sessions = sum(1 for _ in logs.glob("*.jsonl"))
            memory = sum(1 for f in (logs / "memory").rglob("*") if f.is_file())
        link = item["link"]
        out.append({"path": item["path"], "claude": item["claude"], "sessions": sessions,
                    "memory": memory, "shared": shared,
                    # A drive not plugged in is not a folder that is gone.
                    "away": not Path(path.anchor).exists() if path.anchor else False,
                    "project_id": link["project_id"] if link else None, "linked": bool(link)})
    return sorted(out, key=lambda g: (g["away"], g["path"].lower()))
