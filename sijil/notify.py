"""What is worth a Windows notification (3.18): a Claude Code session that
waits on the user (a permission question), and a long turn that finished.

Claude Code's file for a running session (`~/.claude/sessions/<pid>.json`)
says `busy`, `idle`, or - while it asks something - `waiting` with
`waitingFor` ("permission prompt", seen 21 Dec on 2.1.353). `Watcher.tick`
is handed what those files say now and answers what changed since the last
look; the server looks every few seconds and shows the answers. A turn is
timed from the moment its session left idle to the moment it came back,
questions included, so a long turn that stopped to ask still counts.

Nothing is said about a session whose terminal is the window in front: the
user is looking at it. That is told by the process tree - the foreground
window's process is the Claude process or one of its ancestors (Windows
Terminal is, for a session started in it; so a tab beside it counts too).

Pure but for `in_front`, which asks Windows. No database, no HTTP.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

LONG_TURN = 60.0


@dataclass
class Notice:
    kind: str            # "asks" | "done" | "todo"
    title: str
    text: str
    project_id: Optional[int] = None
    session_id: str = ""
    pid: int = 0
    todo_id: int = 0


@dataclass
class _Seen:
    status: str
    since: float                   # when this status began, by Claude Code's clock
    turn_from: Optional[float]     # when the turn began (left idle), if seen
    told: set[str] = field(default_factory=set)


def _name(s: dict[str, Any]) -> str:
    return str(s.get("title") or s.get("name") or "A Claude session")


def _where(s: dict[str, Any]) -> str:
    return str(s.get("project_name") or s.get("label") or "")


def _span(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 1:
        return f"{int(seconds)} seconds"
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min"


class Watcher:
    def __init__(self, long_turn: float = LONG_TURN) -> None:
        self.long_turn = long_turn
        self.seen: dict[str, _Seen] = {}

    def tick(self, live: Iterable[dict[str, Any]],
             in_front: Callable[[int], bool] = lambda pid: False) -> list[Notice]:
        """What changed since the last tick, as notices. The first tick after a
        start only learns: a session already waiting is told once, the rest
        is taken as it is."""
        out: list[Notice] = []
        now_ids = set()
        for s in live:
            sid = str(s.get("session_id") or "")
            if not sid:
                continue
            now_ids.add(sid)
            status = str(s.get("status") or "")
            at = float(s.get("updated_at") or 0)
            before = self.seen.get(sid)
            if before is None:
                # Never seen: a turn running now began at the latest when its
                # status did; one waiting began then too.
                seen = _Seen(status, at, at if status in ("busy", "waiting") else None)
                self.seen[sid] = seen
                if status == "waiting":
                    out += self._asks(s, seen, in_front)
                continue
            if status == before.status and at == before.since:
                continue
            if before.status == "idle" and status in ("busy", "waiting"):
                before.turn_from = at
            if status == "waiting" and (before.status != "waiting" or at != before.since):
                before.status, before.since = status, at
                out += self._asks(s, before, in_front)
                continue
            if status == "idle" and before.status in ("busy", "waiting"):
                took = at - before.turn_from if before.turn_from else 0.0
                key = f"done:{at}"
                if took >= self.long_turn and key not in before.told and not in_front(int(s.get("pid") or 0)):
                    before.told.add(key)
                    out.append(Notice("done", f"Claude finished - {_where(s)}".rstrip(" -"),
                                      f"{_name(s)}: done after {_span(took)}.",
                                      s.get("project_id"), sid, int(s.get("pid") or 0)))
                before.turn_from = None
            before.status, before.since = status, at
        for sid in set(self.seen) - now_ids:
            del self.seen[sid]
        return out

    def _asks(self, s: dict[str, Any], seen: _Seen, in_front: Callable[[int], bool]) -> list[Notice]:
        key = f"asks:{seen.since}"
        if key in seen.told:
            return []
        seen.told.add(key)
        if in_front(int(s.get("pid") or 0)):
            return []
        what = str(s.get("waiting_for") or "")
        return [Notice("asks", f"Claude needs you - {_where(s)}".rstrip(" -"),
                       f"{_name(s)} waits on a {what}." if what else f"{_name(s)} waits for you.",
                       s.get("project_id"), str(s.get("session_id") or ""), int(s.get("pid") or 0))]


def run(given: dict[str, Any], state: str, waits: str = "") -> Notice:
    """A todo given to Claude (4.0): it asks something, or it is done. Said
    by the todo's name, and however short it was: nobody watches it."""
    line = (str(given.get("text") or "").strip().splitlines() or ["A todo"])[0][:160]
    where = str(given.get("project_name") or "")
    head = {"asks": "Claude needs you", "answered": "Claude answered a todo"}.get(state, "A todo Claude could not finish")
    # Windows shows 255 characters of it: the command is what the user has to see.
    text = f"{line[:80]}\nIt asks to run: {waits}" if state == "asks" and ":" in waits else line
    return Notice("run", f"{head} - {where}".rstrip(" -"), text, given.get("project_id"),
                  str(given.get("session_id") or ""), todo_id=int(given.get("todo_id") or 0))


def reminder(todo: dict[str, Any]) -> Notice:
    """A todo's reminder has come (3.18, todo 50)."""
    text = str(todo.get("text") or "").strip().splitlines()
    where = str(todo.get("project_name") or "General")
    return Notice("todo", f"Reminder - {where}", (text[0] if text else "A todo")[:200],
                  todo.get("project_id"), todo_id=int(todo.get("id") or 0))


# ── which window is in front ────────────────────────────────────────────────
def _parents() -> dict[int, int]:
    """Every process's parent, from one snapshot of the process list."""
    import ctypes
    import ctypes.wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", w.DWORD),
                    ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)     # TH32CS_SNAPPROCESS
    if not snap or snap == w.HANDLE(-1).value:
        return {}
    out: dict[int, int] = {}
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            out[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return out


def in_front(pid: int) -> bool:
    """Whether the window in front belongs to `pid` or to a process it runs
    under - the terminal a Claude session is in."""
    if sys.platform != "win32" or not pid:
        return False
    try:
        import ctypes
        import ctypes.wintypes as w
        user32 = ctypes.windll.user32
        window = user32.GetForegroundWindow()
        if not window:
            return False
        owner = w.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        front = int(owner.value)
        parents = _parents()
        at = pid
        for _ in range(12):                  # a pid reused can make a loop
            if at == front:
                return True
            at = parents.get(at, 0)
            if not at:
                return False
    except Exception:  # noqa: BLE001 - when unsure, tell the user
        return False
    return False
