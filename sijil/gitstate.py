"""How many files in a folder git has not seen committed (3.18): Home's
*Pick up where you left off* says it beside each project, "3 files not
committed", because a session often ends with work still in the tree.

Only a folder that is the top of a git repository is asked (a `.git` beside
it): a project folder inside a bigger repository would count its parent's
changes. git missing, slow (4 s) or failing is the same as no repository -
the line is just not shown. Each answer is kept a minute, so Home asking
again on every sync costs nothing.

Pure: no database, no HTTP.
"""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from . import children

KEEP = 60.0
TIMEOUT = 4.0

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Optional[int]]] = {}


def _ask(folder: Path) -> Optional[int]:
    git = shutil.which("git")
    if not git or not (folder / ".git").exists():
        return None
    try:
        with children.plain():
            proc = subprocess.Popen(
                # Not the copies Claude Code makes for its own sessions: the
                # user changed nothing there.
                [git, "-C", str(folder), "status", "--porcelain=v1", "--untracked-files=normal",
                 "--", ".", ":(exclude).claude/worktrees"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            out, _ = proc.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return None
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return sum(1 for line in out.splitlines() if line.strip())


def uncommitted(folder: str | Path) -> Optional[int]:
    """Files changed, added or not tracked in `folder`'s repository - or None
    when it is not the top of one, or git could not tell."""
    if not folder:
        return None
    path = Path(folder)
    key = str(path).lower()
    now = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit[0] < KEEP:
            return hit[1]
    found = _ask(path) if path.is_dir() else None
    with _LOCK:
        _CACHE[key] = (now, found)
    return found
