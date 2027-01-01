"""Sijil puts a newer Sijil in its own place (3.21).

While its windows are open (`prepare`): the release's zip is downloaded and
checked against GitHub's digest, the two new exes are put beside the old ones
under other names, and the new Sijil is asked to prove that it starts here
(`--self-check`). Whatever fails up to there has changed nothing.

Then the windows close and the same process, holding the notebook alone, does
the rest (`swap`): it copies the notebook and its steps file, renames the old
exes away and the new ones in, starts the new Sijil and waits for it. A
running exe cannot be written over, but it can be renamed, so neither the old
Sijil nor a SijilMCP some session is using has to stop first.

The new Sijil says how far it is in `update/state.json`: a beat while it opens
the notebook - an upgrade of a big one may take minutes - and `running` once
its page has loaded. If that never comes, because it closed or
went quiet, the old Sijil ends it, puts the exes and the notebook back as they
were, and starts itself again. The notebook has to go back too: the new one
may have upgraded it past what the old one reads.

No HTTP here but for the download (`updates.py`), and no window.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable

from . import __version__, children, instance, updates
from .config import DATA_DIR, DB_FILE, DIST_DIR

UPDATE_DIR = DATA_DIR / "update"
STATE_FILE = UPDATE_DIR / "state.json"
EXES = ("Sijil.exe", "SijilMCP.exe")
# What an update leaves beside the exes, by name: `Sijil.3.21.0.old.exe`.
_LEFT = re.compile(r"(?:Sijil|SijilMCP)\.\d+(?:\.\d+)*\.(?:old|new|failed)\d*\.exe", re.I)
# How long each part of a start may take. The first is long for a virus
# scanner that reads 30 MB of an exe it has never seen.
TO_BEGIN, TO_OPEN, TO_LOAD = 180.0, 1800.0, 180.0
KEEP_COPY = 14 * 86_400

UpdateProblem = updates.UpdateProblem
Say = Callable[[str, int, int], None]


# ── before anything closes ──────────────────────────────────────────────────

def folder() -> Path:
    return Path(sys.executable).resolve().parent


def cannot() -> str:
    """Why this Sijil cannot replace itself, for the screen - or ''."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return "This Sijil runs from its source: update it with git pull, then build it."
    if updates.by_winget():
        return "You installed Sijil with winget, which updates it."
    here = folder()
    probe = here / f"Sijil.{__version__}.new0.exe"
    try:
        probe.write_bytes(b"")
        probe.unlink()
    except OSError:
        return (f"Sijil cannot write in its own folder ({here}). Move Sijil.exe and SijilMCP.exe to a folder "
                "of yours, or put the new ones there by hand.")
    return ""


def notebook_files() -> list[Path]:
    """The notebook and its steps file, each with what SQLite has not folded
    into it yet."""
    steps = DB_FILE.with_name(f"{DB_FILE.stem}-steps{DB_FILE.suffix}")
    every = [Path(f"{base}{tail}") for base in (DB_FILE, steps) for tail in ("", "-wal", "-shm")]
    return [p for p in every if p.is_file()]


def prepare(found: dict[str, Any], say: Say) -> dict[str, Any]:
    """Everything that can go wrong while Sijil is still open. Answers the
    plan `swap` follows. `say(stage, done, total)` is for the screen."""
    version = str(found.get("version") or "")
    why = cannot()
    if why:
        raise UpdateProblem(why)
    if not updates.newer(version, __version__):
        raise UpdateProblem(f"You are on {__version__} already.")
    here = folder()
    _room(here, 120_000_000, "")
    # Twice: the new Sijil backs it up at its launch, beside the copy made here.
    _room(DATA_DIR, 60_000_000 + 2 * sum(p.stat().st_size for p in notebook_files()), " to keep a copy of your notebook")
    if _at_it(here, others=True):
        raise UpdateProblem("Another Sijil in this folder is putting a new version in right now. Wait for it.")
    with contextlib.suppress(OSError):
        _mark(here).write_text(str(os.getpid()), encoding="ascii")
    tidy(now=True)
    package = UPDATE_DIR / f"Sijil-{version}-windows.zip"
    new = {name: here / f"{Path(name).stem}.{version}.new.exe" for name in EXES}
    try:
        say("download", 0, int((found.get("file") or {}).get("bytes") or 0))
        updates.download(found.get("file") or {}, package, lambda done, total: say("download", done, total))
        say("check", 0, 0)
        _unpack(package, new)
        _proves_it_starts(new["Sijil.exe"], version)
    except BaseException:
        for path in new.values():
            _gone(path)
        _gone(_mark(here))
        raise
    finally:
        package.unlink(missing_ok=True)
    return {"from": __version__, "to": version, "folder": str(here),
            "new": {name: str(path) for name, path in new.items()}}


def _room(where: Path, need: int, what: str) -> None:
    with contextlib.suppress(OSError):
        if shutil.disk_usage(where).free < need:
            raise UpdateProblem(f"There is not enough room on {where.drive or where}{what}. "
                                f"Free {need // 1_000_000 + 1} MB there, then try again.")


def _unpack(package: Path, new: dict[str, Path]) -> None:
    """The two exes out of the zip, by name: nothing else in it is read."""
    try:
        with zipfile.ZipFile(package) as z:
            for name, target in new.items():
                with z.open(f"Sijil/{name}") as source, open(target, "wb") as out:
                    if source.read(2) != b"MZ":
                        raise UpdateProblem("The download does not hold a Sijil. Nothing was replaced.")
                    out.write(b"MZ")
                    shutil.copyfileobj(source, out, 1024 * 1024)
    except (KeyError, zipfile.BadZipFile) as exc:
        raise UpdateProblem("The download does not hold a Sijil. Nothing was replaced.") from exc
    except OSError as exc:
        raise UpdateProblem(f"The new version could not be written beside the old one: {exc.strerror or exc}. "
                            "Nothing was replaced.") from exc


def _proves_it_starts(exe: Path, version: str) -> None:
    """The new exe unpacks, loads and is the version it says it is, on this
    machine: a virus scanner that takes it away does it now, and not when
    the old one is out of the way."""
    answer = UPDATE_DIR / "self-check.json"
    answer.unlink(missing_ok=True)
    try:
        with children.plain():
            proc = subprocess.Popen([str(exe), "--self-check", str(answer)], cwd=str(exe.parent),  # noqa: S603
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            proc.wait(timeout=TO_BEGIN)
        except subprocess.TimeoutExpired:
            end_tree(proc.pid)
        said = json.loads(answer.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        said = {}
    finally:
        answer.unlink(missing_ok=True)
    if not isinstance(said, dict) or said.get("version") != version:
        raise UpdateProblem(f"Sijil {version} does not start on this computer, so nothing was replaced. An antivirus "
                            "may have stopped it. You can go on with this one.")


def self_check(answer: Path) -> int:
    """`Sijil.exe --self-check <file>`: load what a launch loads, touch no
    notebook, and write down the version. Kept in every version from 3.21 on:
    the older Sijil asks the newer one."""
    import sqlite3

    import webview  # noqa: F401
    if sys.platform == "win32":
        from webview.platforms import winforms  # noqa: F401 - .NET, the part most likely to be missing
    if not (DIST_DIR / "index.html").is_file():
        return 1
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
    answer.write_text(json.dumps({"version": __version__}), encoding="utf-8")
    return 0


# ── with every window closed ────────────────────────────────────────────────

def swap(plan: dict[str, Any]) -> int:
    """Put the new Sijil in and start it; the old one back if it does not
    come up. The notebook is closed by now, and this process holds its name
    (`instance`), so nobody else has it open."""
    here, to = Path(plan["folder"]), str(plan["to"])
    copy = UPDATE_DIR / f"notebook-{plan['from']}"
    moved: list[tuple[Path, Path]] = []
    why = kept = ""
    started = False
    try:
        _wait_for_webview()
        shutil.rmtree(copy, ignore_errors=True)
        copy.mkdir(parents=True)
        for path in notebook_files():
            shutil.copy2(path, copy / path.name)
        write_state({"stage": "starting", "from": plan["from"], "to": to, "at": time.time()})
        # SijilMCP first: with only it exchanged, Sijil still starts.
        for name in reversed(EXES):
            current = here / name
            if current.exists():
                old = _free_name(here, f"{current.stem}.{plan['from']}.old")
                _again(lambda a=current, b=old: os.rename(a, b))
                moved.append((old, current))
            _again(lambda a=Path(plan["new"][name]), b=current: os.rename(a, b))
        started = True
        instance.release()
        proc = start(here / EXES[0])
        why = watch(proc)
        if not why:
            _gone(_mark(here))
            return 0
        end_tree(proc.pid)
    except OSError as exc:
        why = f"Windows would not let it: {exc.strerror or exc}"
    _put_back(here, to, moved)
    if started:
        kept = _notebook_back(copy)
    _gone(_mark(here))
    write_state({"stage": "failed", "from": plan["from"], "to": to, "why": why, "kept": kept, "at": time.time()})
    instance.release()
    start(here / EXES[0])
    return 1


def _put_back(here: Path, to: str, moved: list[tuple[Path, Path]]) -> None:
    for old, current in moved:
        with contextlib.suppress(OSError):
            if current.exists():
                failed = _free_name(here, f"{current.stem}.{to}.failed")
                _again(lambda a=current, b=failed: os.rename(a, b))
                _gone(failed)
        with contextlib.suppress(OSError):
            _again(lambda a=old, b=current: os.rename(a, b))


def _notebook_back(copy: Path) -> str:
    """The notebook as it was, in the place of the one the new Sijil opened.
    Only by renaming: a full disk may be what stopped the new one, and it must
    not stop this. All of it or nothing - '' when it is back, else where the
    good copy is, out of `tidy`'s way."""
    aside: list[tuple[Path, Path]] = []
    placed: list[tuple[Path, Path]] = []
    try:
        for path in notebook_files():
            away = path.with_name(f"{path.name}.failed")
            _again(lambda a=path, b=away: os.replace(a, b))
            aside.append((away, path))
        for path in [p for p in copy.iterdir() if p.is_file()]:
            target = DB_FILE.with_name(path.name)
            _again(lambda a=path, b=target: os.replace(a, b))
            placed.append((target, path))
    except OSError:
        for now, was in [*reversed(placed), *reversed(aside)]:
            with contextlib.suppress(OSError):
                _again(lambda a=now, b=was: os.replace(a, b))
        safe = copy.with_name(f"kept-{copy.name}-{int(time.time())}")
        try:
            _again(lambda: os.rename(copy, safe))
        except OSError:
            safe = copy
        return str(safe)
    for away, _ in aside:
        _gone(away)
    shutil.rmtree(copy, ignore_errors=True)
    return ""


def start(exe: Path) -> "subprocess.Popen[bytes]":
    """A Sijil of its own, with the arguments this one had. Its environment is
    the user's (`children.adopt`), so it needs no Explorer to start it."""
    with children.plain():
        return subprocess.Popen([str(exe), *sys.argv[1:]], cwd=str(exe.parent),  # noqa: S603
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def watch(proc: "subprocess.Popen[bytes]") -> str:
    """'' once the new Sijil has its page on screen, or why it never will."""
    began = time.time()
    ended = 0.0
    while True:
        state = read_state()
        stage, beat = state.get("stage"), float(state.get("beat") or 0)
        now = time.time()
        if stage == "running":
            return ""
        if stage == "crashed":
            return f"it stopped while starting: {state.get('why')}"
        if proc.poll() is not None:
            # A moment for its last word: the page may have loaded just now.
            ended = ended or now
            if now - ended > 2:
                return "it closed again at once"
        elif stage == "starting" and now - began > TO_BEGIN:
            return "it did not start"
        elif stage == "opening" and (now - beat > 120 or now - began > TO_OPEN):
            return "it did not finish opening the notebook"
        elif stage == "loading" and now - beat > TO_LOAD:
            return "its window did not load"
        time.sleep(0.2)


# ── the new Sijil's side ────────────────────────────────────────────────────

# What this Sijil last told the older one that waits for it. Empty: nobody waits.
_told: dict[str, Any] = {}


def report_start() -> None:
    """At launch: if an older Sijil waits to hear from this one, say so, and
    go on saying so while the notebook opens."""
    state = read_state()
    if state.get("stage") not in UNDER_WAY or state.get("to") != __version__:
        return
    _told.update(state, stage="opening")

    def beat() -> None:
        while True:
            # Under the lock: a late beat must never write over `running`.
            with _state_lock:
                if _told.get("stage") != "opening":
                    return
                write_state({**_told, "beat": time.time()})
            time.sleep(1)
    threading.Thread(target=beat, name="sijil-update-beat", daemon=True).start()


def report(stage: str) -> None:
    """`loading` with the server up, `running` once a page has asked for the
    notebook. Nothing when nobody waits, or after `running`."""
    if not _told:
        return
    with _state_lock:
        write_state({**_told, "stage": stage, "beat": time.time()}, seconds=20)
        _told["stage"] = stage
        if stage in ("running", "crashed"):
            _told.clear()


def crashed(why: str) -> bool:
    """This Sijil stops before its window is up. True when an older one waits:
    it puts itself back, so there is nothing to show the user here."""
    if not _told:
        return False
    _told["why"] = why
    report("crashed")
    return True


def failed() -> dict[str, Any]:
    """The last update, if it did not work and this is the Sijil that came
    back: `{to, why, fresh}` - `fresh` the first time it is asked."""
    state = read_state()
    if state.get("stage") != "failed" or state.get("from") != __version__:
        return {}
    if not state.get("told"):
        write_state({**state, "told": True})
    return {"to": str(state.get("to") or ""), "why": str(state.get("why") or ""), "kept": str(state.get("kept") or ""),
            "fresh": not state.get("told")}


# ── small things ────────────────────────────────────────────────────────────

_state_lock = threading.RLock()
UNDER_WAY = ("starting", "opening", "loading")


def read_state() -> dict[str, Any]:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_state(state: dict[str, Any], seconds: float = 3) -> None:
    with _state_lock:
        UPDATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(f".{os.getpid()}.tmp")
        with contextlib.suppress(OSError):
            tmp.write_text(json.dumps(state), encoding="utf-8")
            # The other Sijil may be reading it this moment.
            _again(lambda: os.replace(tmp, STATE_FILE), seconds)


def _again(do: Callable[[], Any], seconds: float = 20) -> None:
    """Windows refuses a file another program has open for a moment - a virus
    scanner, a process just ended - so ask again for a while."""
    until = time.monotonic() + seconds
    while True:
        try:
            do()
            return
        except OSError:
            if time.monotonic() > until:
                raise
            time.sleep(0.15)


def _gone(path: Path) -> None:
    with contextlib.suppress(OSError):
        _again(lambda: path.unlink(missing_ok=True), 5)


def _free_name(here: Path, stem: str) -> Path:
    """`<stem>.exe`, or with a number: an old SijilMCP a session still runs
    keeps its name until that session ends."""
    for n in range(1, 1000):
        path = here / f"{stem}{n if n > 1 else ''}.exe"
        if not path.exists():
            return path
    raise OSError("too many old versions beside Sijil.exe")


def _mark(here: Path) -> Path:
    """Beside the exes while a Sijil exchanges them, with its pid: another one
    in this folder, with a notebook of its own, does not know of it."""
    return here / "Sijil.updating"


def _at_it(here: Path, others: bool = False) -> bool:
    """Whether a Sijil that still runs is exchanging the exes in `here`;
    `others`: one that is not this."""
    try:
        pid = int(_mark(here).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return False
    return not (others and pid == os.getpid()) and any(p == pid for p, _parent, _name in _processes())


def tidy(now: bool = False) -> None:
    """Take away what the last update left: the old exes, once nothing runs
    them any more, and the notebook's copy after two weeks. `now`: the next
    update makes its own copy."""
    if not now and (read_state().get("stage") in UNDER_WAY or _at_it(folder())):
        return                                    # an older Sijil may still want them, or one is at it now
    if getattr(sys, "frozen", False) and not updates.by_winget():
        with contextlib.suppress(OSError):
            if not now:
                _mark(folder()).unlink(missing_ok=True)     # of one that was ended in the middle
            for path in folder().iterdir():
                if _LEFT.fullmatch(path.name):
                    with contextlib.suppress(OSError):     # still running: the next launch
                        path.unlink()
    with contextlib.suppress(OSError):
        for copy in UPDATE_DIR.glob("notebook-*"):
            if now or time.time() - copy.stat().st_mtime > KEEP_COPY:
                shutil.rmtree(copy, ignore_errors=True)


class _Entry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("parent", wintypes.DWORD), ("base", wintypes.LONG), ("flags", wintypes.DWORD),
                ("name", wintypes.WCHAR * 260)]


def _processes() -> list[tuple[int, int, str]]:
    """`(pid, parent, exe name)` of everything that runs."""
    if sys.platform != "win32":
        return []
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = kernel.CreateToolhelp32Snapshot(0x2, 0)         # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    out = []
    try:
        entry = _Entry(size=ctypes.sizeof(_Entry))
        more = kernel.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            out.append((int(entry.pid), int(entry.parent), str(entry.name)))
            more = kernel.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snap)
    return out


def _below(root: int, every: list[tuple[int, int, str]]) -> list[int]:
    """The processes `root` started, and theirs."""
    out, look = [], [root]
    while look:
        parent = look.pop()
        for pid, ppid, _name in every:
            if ppid == parent and pid not in out and pid != root:
                out.append(pid)
                look.append(pid)
    return out


def end_tree(root: int) -> None:
    """End a Sijil this process started, and everything it did: a one-file
    exe is two processes, and its window a few more."""
    if sys.platform != "win32":
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    for pid in [root, *_below(root, _processes())]:
        handle = kernel.OpenProcess(0x00100001, False, pid)     # SYNCHRONIZE | PROCESS_TERMINATE
        if handle:
            kernel.TerminateProcess(handle, 1)
            kernel.WaitForSingleObject(handle, 5000)
            kernel.CloseHandle(handle)


def _wait_for_webview(seconds: float = 15) -> None:
    """The closed windows' WebView2 takes a moment to go. A new Sijil that
    starts on its profile meanwhile may be refused one."""
    until = time.monotonic() + seconds
    me = os.getpid()
    while time.monotonic() < until:
        every = _processes()
        mine = set(_below(me, every))
        if not any(pid in mine and name.lower() == "msedgewebview2.exe" for pid, _p, name in every):
            return
        time.sleep(0.2)
