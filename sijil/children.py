"""What a process Sijil starts must not inherit from the frozen exe.

Two things leak from PyInstaller's bootloader into every child (3.9):

- its environment variables (`_PYI_ARCHIVE_FILE`, `_PYI_APPLICATION_HOME_DIR`,
  `_PYI_PARENT_PROCESS_LEVEL`) - dropped once, at launch, by
  `__main__.forget_bootloader_env`;
- the DLL search path, which the bootloader points at its `_MEI…` folder
  with `SetDllDirectoryW` - inherited by a child at the moment it is created
  (PyInstaller's docs, *Launching external programs*). Sijil still needs it
  for itself, so it is reset only while a child is being made: `plain()`.

A terminal opened by Run or *Open Claude* passed both on to everything
started in it, and a PyInstaller app started there - Sijil itself, or any
other - took itself for Sijil's own child: "Failed to load Python DLL".

A Claude Code session leaks too (3.14). Claude Code gives everything it
runs its own per-session variables - `CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`,
`CLAUDE_CODE_CHILD_SESSION` and others. A session that restarted Sijil to test
a build handed them to that Sijil, and through it to every terminal Run or
*Open Claude* opened: `claude` there took itself for a child session and saved
no transcript ("Transcript saving is off - inherited CLAUDE_CODE_CHILD_SESSION
marker"). `forget_claude_session()` drops them at launch. The user's own
settings (`CLAUDE_CODE_MAX_OUTPUT_TOKENS`, `ANTHROPIC_*`, ...) stay.

Naming what leaks lost twice: the next one was `NO_COLOR=1`, from the shell of
a session that started Sijil, and every Claude opened from Sijil was white
(3.14.1). So the environment is no longer cleaned but replaced: `adopt()` takes
Windows' own for this user - what Explorer gives whatever it starts - at
launch, and a terminal gets a fresh copy (`user_environment()`).

Pure: no database, no HTTP.
"""

from __future__ import annotations

import contextlib
import os
import sys
import threading
from typing import Iterator, Optional

_LOCK = threading.Lock()

# What Claude Code sets for the one session it runs, never the user's choice.
CLAUDE_SESSION_VARS = (
    "CLAUDECODE", "CLAUDE_PID", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_CHILD_NOTES_DIR",
    "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN",
    "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH",
)


def forget_claude_session(env: "os._Environ[str] | dict[str, str] | None" = None) -> list[str]:
    """Take a Claude Code session's own variables out of `env` (the process
    environment by default), so nothing Sijil starts inherits them. Returns
    the names it removed."""
    env = os.environ if env is None else env
    wanted = {name.upper() for name in CLAUDE_SESSION_VARS}
    gone = [key for key in env if key.upper() in wanted]
    for key in gone:
        env.pop(key, None)
    return gone


def user_environment() -> Optional[dict[str, str]]:
    """The environment Windows makes for this user from the registry, as if
    Explorer had started the process - nothing from whoever started Sijil.
    None when Windows would not say. Read afresh each time, so a terminal also
    sees a program installed since Sijil opened."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        userenv = ctypes.WinDLL("userenv", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                              ctypes.POINTER(wintypes.HANDLE)]
        userenv.CreateEnvironmentBlock.argtypes = [ctypes.POINTER(ctypes.c_void_p),
                                                   wintypes.HANDLE, wintypes.BOOL]
        userenv.DestroyEnvironmentBlock.argtypes = [ctypes.c_void_p]
        token, block = wintypes.HANDLE(), ctypes.c_void_p()
        # TOKEN_QUERY | TOKEN_DUPLICATE
        if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008 | 0x0002,
                                         ctypes.byref(token)):
            return None
        try:
            if not userenv.CreateEnvironmentBlock(ctypes.byref(block), token, False):
                return None
            try:
                out: dict[str, str] = {}
                at = block.value or 0
                # NAME=value strings one after another, an empty one at the end.
                while line := ctypes.wstring_at(at):
                    at += (len(line.encode("utf-16-le")) + 2)
                    name, sep, value = line.partition("=")
                    if name and sep:            # "=C:=C:\..." is cmd's own, per drive
                        out[name] = value
            finally:
                userenv.DestroyEnvironmentBlock(block)
        finally:
            kernel32.CloseHandle(token)
    except Exception:  # noqa: BLE001 - the process's own environment, then
        return None
    # A block with no PATH or SystemRoot would start nothing at all.
    have = {k.upper() for k in out}
    return out if {"PATH", "SYSTEMROOT"} <= have else None


def terminal_environment() -> Optional[dict[str, str]]:
    """For a terminal the user works in: Windows' own environment, and the
    Claude Code folder Sijil was pointed at, if it was. None - inherit - when
    Windows would not say."""
    fresh = user_environment()
    if fresh and os.environ.get("CLAUDE_CONFIG_DIR"):
        fresh["CLAUDE_CONFIG_DIR"] = os.environ["CLAUDE_CONFIG_DIR"]
    return fresh


def _ours(name: str) -> bool:
    """What Sijil is told through its own environment: a test's notebook, the
    Claude Code and claude-mem folders it reads."""
    up = name.upper()
    return up.startswith("SIJIL_") or up in ("CLAUDE_CONFIG_DIR", "CLAUDE_MEM_DATA_DIR")


def adopt(fresh: Optional[dict[str, str]] = None,
          env: "os._Environ[str] | dict[str, str] | None" = None) -> list[str]:
    """Make the process's environment Windows' own (`user_environment`), so
    that nothing Sijil starts inherits from whoever started Sijil. Returns the
    names it removed. Called first thing: nothing has read it yet."""
    env = os.environ if env is None else env
    fresh = user_environment() if fresh is None else fresh
    if not fresh:
        return forget_claude_session(env)
    keep = {k.upper() for k in fresh}
    gone = [k for k in env if k.upper() not in keep and not _ours(k)]
    for key in gone:
        env.pop(key, None)
    for key, value in fresh.items():
        if not _ours(key):
            env[key] = value
    return gone


@contextlib.contextmanager
def plain() -> Iterator[None]:
    """Create a child process inside this: it gets Windows' own DLL search
    order, not the bundle's. Hold it only while the process is created -
    `Popen` returns once it exists - never while waiting on one."""
    home = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
    if sys.platform != "win32" or not home:
        yield
        return
    import ctypes
    kernel32 = ctypes.windll.kernel32
    with _LOCK:
        kernel32.SetDllDirectoryW(None)
        try:
            yield
        finally:
            kernel32.SetDllDirectoryW(home)
