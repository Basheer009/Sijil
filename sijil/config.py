"""Application paths and user settings.

Settings live in SQLite (the `settings` table) rather than a JSON file, so a
single database file is the whole of the user's state and can be copied,
backed up or restored on its own. This module only owns the paths and the
defaults; `db.Database` does the reading and writing.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

APP_NAME = "Sijil"


def _data_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / APP_NAME


def _portable_dir() -> Path | None:
    """A built exe with a `sijil.db` beside it keeps its data there.

    That is what lets a frozen copy of an older build sit in a folder of its
    own, with its own database, next to the installed app.
    """
    if not getattr(sys, "frozen", False):
        return None
    here = Path(sys.executable).parent
    return here if (here / "sijil.db").is_file() else None


PORTABLE_DIR = _portable_dir()

# SIJIL_DATA_DIR lets a second copy of the app run against its own database -
# never test a migration against the real one.
DATA_DIR = Path(os.environ.get("SIJIL_DATA_DIR") or PORTABLE_DIR or _data_dir())
DB_FILE = DATA_DIR / "sijil.db"
BACKUP_DIR = DATA_DIR / "backups"
# Where an export lands when the user does not pick a location. The webview has
# no download folder of its own, so an export has to have a real path on disk.
EXPORT_DIR = DATA_DIR / "exports"
# The Media tab's pictures, one file per image named by its hash. Beside the
# database, not in it: see `media.py`.
MEDIA_DIR = DATA_DIR / "media"
# Scratchpad files the user kept, as they were: <folder>/<session>/<name>.
PAD_DIR = DATA_DIR / "scratchpad"
# WebView2's profile. Not InPrivate: an InPrivate window marks everything
# copied out of it as kept from Windows' clipboard history (Win+V).
WEBVIEW_DIR = DATA_DIR / "webview"
WEB_DIR = Path(__file__).parent / "web"
# v3: the Svelte frontend, built from frontend/ by Vite.
DIST_DIR = WEB_DIR / "dist"

# Palette slugs the UI understands. Kept server-side too because project
# colours are validated on write - an unknown slug would render as an unstyled
# chip rather than fail loudly.
# In hue order: the order the swatches are drawn in.
COLORS = ["tan", "amber", "gold", "olive", "lime", "sage", "pine", "teal", "sky",
          "ocean", "indigo", "violet", "plum", "berry", "rose", "coral", "clay", "slate"]
# The order a new project takes them in (the least used first, ties in this
# order): neighbouring hues far apart, so projects made one after another
# never look alike.
COLOR_ORDER = ["tan", "teal", "berry", "gold", "ocean", "sage", "coral", "violet", "lime",
               "sky", "clay", "indigo", "pine", "rose", "amber", "slate", "plum", "olive"]

# The hidden_commands list as Settings shows it. An entry is a program (`git`), or
# a program and its first words (`adb shell input`); `cat >` is a cat that writes
# a file. Chosen by reading tens of thousands of real commands: what is left is what someone
# could run again - builds, tests, servers, the project's own tools. A program
# nobody listed stays in sight, because that is what a project's own tool looks like.
COMMAND_HIDE_GROUPS: list[tuple[str, list[str]]] = [
    ("Reading and searching", [
        "cat", "cd", "ls", "dir", "pwd", "type", "grep", "rg", "find", "head", "tail", "more", "less",
        "wc", "tree", "stat", "file", "which", "where", "sed", "awk", "cut", "sort", "uniq", "tr", "nl",
        "strings", "od", "xxd", "hexdump", "diff", "comm", "du", "df", "basename", "dirname", "realpath",
        "readlink", "sha256sum", "md5sum", "Get-Content", "Get-ChildItem", "Get-Item", "Select-String",
        "Test-Path", "Measure-Object", "Get-FileHash", "Resolve-Path",
    ]),
    ("Writing files", [
        "cat >", "echo >", "printf >", "sed >", "awk >", "tee", "find >", "grep >", "ls >", "head >",
        "tail >", "cut >", "sort >", "Set-Content", "Add-Content", "Out-File",
    ]),
    ("Moving files around", [
        "cp", "mv", "rm", "mkdir", "rmdir", "touch", "chmod", "chown", "ln", "unzip", "zip", "tar", "gzip",
        "scp", "rsync", "xargs", "mktemp", "Remove-Item", "New-Item", "Copy-Item", "Move-Item",
        "Rename-Item", "Compress-Archive", "Expand-Archive",
    ]),
    ("Git and GitHub", ["git", "git >", "gh"]),
    ("Processes and the machine", [
        "ps", "kill", "pkill", "killall", "tasklist", "taskkill", "Get-Process", "Stop-Process",
        "Start-Process", "Wait-Process", "Get-CimInstance", "Get-WmiObject", "Get-NetTCPConnection",
        "netstat", "lsof", "ping", "nslookup", "whoami", "hostname", "uname", "env", "printenv", "sleep",
        "Start-Sleep", "timeout /t", "wait", "npm root", "npm config", "pip show", "pip list",
    ]),
    ("The shell's own words", [
        "echo", "printf", "export", "set", "unset", "alias", "source", "exit", "break", "continue",
        "return", "throw", "read", "clear", "date", "true", "false", "test", "try", "catch", "finally",
        "Write-Host", "Write-Output", "Write-Error", "Add-Type", "Join-Path", "Split-Path", "Push-Location",
        "Pop-Location", "Get-Date", "Get-Command", "ConvertFrom-Json", "ConvertTo-Json", "Out-Null",
        "Out-String", "Select-Object", "Where-Object", "Sort-Object", "Format-Table", "Format-List",
    ]),
    ("Poking a phone", [
        "adb >", "adb exec-out", "adb pull", "adb push", "adb shell input", "adb shell screencap",
        "adb shell uiautomator", "adb shell dumpsys", "adb shell wm", "adb shell settings", "adb shell getprop",
        "adb shell ls", "adb shell cat", "adb shell rm", "adb shell run-as", "adb shell pm", "adb shell ps",
        "adb shell pidof", "adb shell mkdir", "adb reverse", "adb kill-server", "adb start-server",
    ]),
    ("Upkeep Claude does by itself", ["claude"]),
]

DEFAULTS: dict[str, Any] = {
    "theme": "dark",                  # dark | light
    "entry_font_size": 13,
    # How wide the reading column grows - responses, notes, docs and memory,
    # Library files - in pixels; 0 fills the window.
    "read_width": 1100,
    "sidebar_width": 248,
    # Where the app reopens: a project id, 0 for General, and the tab.
    "last_project_id": 0,
    "last_tab": "responses",
    # What a project opens on: "remember" its own last tab, always "responses",
    # or "keep" whichever tab was showing. `tab_by_place` is the memory behind
    # "remember", keyed by project id ("0" is General).
    "project_tab": "remember",
    "tab_by_place": {},
    # Collapsed panes. The rail folds to an icon strip; the inner lists fold
    # away entirely and come back from a handle on the edge.
    "rail_collapsed": False,
    # Groups of projects in the rail (3.8). Off for every notebook since
    # 3.10; switched off, the groups are kept, unseen.
    "project_groups": False,
    # Project groups folded shut in the rail, by group id (3.8).
    "rail_groups_folded": [],
    # The Library (imported text files, split into sections) in the rail.
    # Off for a new notebook: it began as a home for one person's old notes.
    # A notebook that already has files in it turns it on (legacy.library_on).
    "show_library": False,
    # More ways to open Claude from a project's ⋯, each a line of arguments
    # after `claude` (`--model sonnet`, `--permission-mode plan`). A project
    # can keep its own (3.8).
    "claude_launchers": [],
    "notes_list_collapsed": False,
    # Note folders folded shut in the note list: "f<id>", or "u" for Unfiled.
    "notes_folded": [],
    # Docs-tab folders folded shut: "<place>|<kind>|<folder path>".
    "docs_folded": [],
    "files_list_collapsed": False,
    # The note editor. `scratch_font_size` keeps its pre-2.5 name: it was the
    # scratch editor's, and every note is edited in that editor now.
    "note_wrap": True,
    "note_line_numbers": False,
    # 3.9: the words already in a note, offered after three letters; Tab
    # takes one.
    "note_complete": True,
    # What the place's Export sheet last took (3.9); empty is all of it.
    "export_parts": [],
    # Ask a model, only when the user asks: a title for a note, the todos in
    # a response, a question about a note, response or doc, related things,
    # the day's digest. Off until asked for. `ai_provider` is `claude` (the
    # user's own `claude -p`, `ai_model` the alias it asks) or `ollama` (a
    # local model, `ollama_model`, at `ollama_url`). See sijil/ai.py.
    "ai_enabled": False,
    "ai_provider": "claude",
    "ai_model": "haiku",
    "ollama_url": "http://localhost:11434",
    "ollama_model": "",
    # Related notes, responses and todos under a note (local, no AI).
    "show_related": True,
    "scratch_font_size": 13,
    # The newest version whose "What's new" the user has seen.
    "last_seen_version": "",
    "collapse_threshold": 1400,       # characters before a response gets "show all"
    # Whether a long response opens collapsed or expanded. The toolbar's
    # expand-all / collapse-all overrides it until the next project is opened.
    "entries_expanded": False,
    # Search Everywhere's recent queries, newest first.
    "search_history": [],
    # The MCP tools a Claude Code session may not use (3.13, Settings › MCP),
    # by name. Sijil refuses them; SijilMCP leaves them out of its list.
    "mcp_tools_off": [],
    # While searching: open every matching response in full and land on the
    # first hit, instead of showing the matching lines as excerpts.
    "search_expand": False,
    # The rail is ordered by when work last happened, not by when a project was
    # made: activity | manual | name | size.
    "project_order": "activity",
    # How far back the feed looks when a project is opened. Claude files
    # hundreds of responses a week, so "everything, newest first" buries this
    # week's work under a year of it.
    "default_range": "week",          # today | week | month | all
    # What a paste with nothing focused becomes: note | todo. ("scratch",
    # stored before 2.5, reads as note.)
    "paste_target": "note",
    # v3 notes. A note is plain text - always edited, no Read view - unless
    # it is Markdown, which reads rendered and edits on E. `note_format` is
    # what a new note starts as: text | markdown.
    "note_format": "text",
    # A note being edited fills the pane; the reading width is Read's.
    "note_full_width": True,
    # A project whose folder moved while the user had renamed it: the new
    # folder name, offered once in its header ({pid: name}).
    "folder_moves": {},
    # Folders that are gone and were cleaned up in part (3.16): what is left
    # of one may be all that still names it.
    "gone_folders": [],
    # Tabs a place does not show, by key (`responses`, `pad`, `cmem`…).
    # Hiding one keeps everything in it; a project can have its own list.
    # The four a newcomer needs least start hidden (3.2);
    # each shows again from Settings › Tabs.
    "hidden_tabs": ["commands", "media", "pad", "cmem"],
    # The room either side of the text in the editor: comfortable | compact |
    # none. None puts the text right after the line numbers and runs it up
    # to the scrollbar.
    "note_margins": "comfortable",
    # Double-click in a Markdown note's Read view edits it. Off, a
    # double-click selects a word, as it does anywhere else.
    "note_dblclick_edit": True,
    # The note's bar: which actions sit on it; the rest are in its ⋯ menu.
    # find, replace, wrap, numbers, pin, copy, todo, link, archive, delete,
    # format.
    "note_toolbar": ["find", "wrap", "numbers", "copy", "archive", "delete"],
    # A project's own value for a few settings (`app.OVERRIDABLE` in the
    # frontend), keyed by project id like `tab_by_place`. Anything not
    # here is the same as everywhere.
    "place_overrides": {},
    # Claude Code session ingest.
    "sync_sessions_on_launch": True,
    # Read new turns on a timer as well (3.10): minutes between syncs, 0 off.
    # The main window runs it, also while Sijil waits in the tray.
    "auto_sync_minutes": 0,
    # Closing the main window leaves Sijil in the tray instead of quitting
    # (3.10); the tray's menu quits.
    "keep_running": False,
    # The launch screen that shows the sync's progress before the app opens.
    "launch_splash": True,
    # Set once every session log has been read for the images the user showed
    # Claude - the first launch of 2.4 does that, behind the launch screen.
    "media_backfilled": False,
    # The same once-only reread, for prompts: before 2.4.1 a prompt was cut at
    # 2,000 characters, and a card can now show all of it.
    "prompts_full": False,
    # And for 3.4's steps: the commands and agents of each turn, its model,
    # and a row per session.
    "steps_read": False,
    # And for 3.5's messages between sessions, and the prompts that were
    # only "(a message from another Claude session)".
    "messages_read": False,
    # The Commands tab's own tab each place was left on (3.6): {pid: tab id};
    # missing is Main.
    "command_tab": {},
    # Keep what each command printed (its start and end). Off, a log read
    # from then on keeps the command lines and no output - most of the
    # steps file's bytes.
    "keep_command_output": True,
    # What stays out of History's commands, the Dashboard's most run and a
    # turn's steps (one click shows it): what Claude runs that nobody would run
    # again. See COMMAND_HIDE_GROUPS.
    "hidden_commands": [entry for _, entries in COMMAND_HIDE_GROUPS for entry in entries],
    # History's commands: "runs" (most run first) or "recent".
    "commands_sort": "runs",
    # The Media tab's screenshot inbox: the folder ("" finds Windows' own) and
    # the moment the user last cleared it, as a POSIX time.
    "screenshots_dir": "",
    "screenshots_cleared_at": 0,
    # Screenshots skipped one at a time from the inbox, by path.
    "screenshots_skipped": [],
    # The Media grid's tile size: s | m | l.
    "media_tile": "m",
    # Keep every new file in Claude's session scratchpads without asking, on
    # each sync - copied into the data folder before Windows clears %TEMP%.
    "pad_auto_keep": False,
    # Scratchpad tab session folders folded shut, by session id.
    "pad_folded": [],
    "session_min_chars": 200,
    # A snapshot of the whole database every launch, the newest N kept.
    "backup_on_launch": True,
    "backups_keep": 10,
}

# Time windows the feed offers. `days: 0` means no cutoff at all.
RANGES: list[dict[str, Any]] = [
    {"key": "today", "label": "Today", "short": "Today", "days": 1},
    {"key": "week", "label": "This week", "short": "Week", "days": 7},
    {"key": "month", "label": "This month", "short": "Month", "days": 31},
    {"key": "all", "label": "All time", "short": "All", "days": 0},
]


def range_cutoff(key: str) -> float:
    """The oldest `occurred_at` a range admits, as a POSIX timestamp.

    Anchored on local midnight rather than on "now minus N days": a rolling
    cutoff moves under the reader all afternoon, so a response that was in the
    list at 09:00 has silently dropped out of it by 17:00. Midnight-anchored,
    "today" means today all day. 0 means no cutoff at all.
    """
    days = next((r["days"] for r in RANGES if r["key"] == key), 0)
    if not days:
        return 0.0
    import datetime as _dt

    midnight = _dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return (midnight - _dt.timedelta(days=days - 1)).timestamp()


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)


def coerce(key: str, value: Any) -> Any:
    """Force a stored setting back to the type of its default.

    Everything arrives from JSON, where a checkbox can turn up as `true`, `1`
    or `"1"` depending on the control that sent it.
    """
    default = DEFAULTS.get(key)
    if default is None:
        return value
    if isinstance(default, bool):
        return value in (True, 1, "1", "true", "True", "on")
    if isinstance(default, int):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    if isinstance(default, str):
        return str(value)
    if isinstance(default, dict):
        return value if isinstance(value, dict) else dict(default)
    if isinstance(default, list):
        return [str(v) for v in value] if isinstance(value, list) else list(default)
    return value
