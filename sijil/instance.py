"""One Sijil per notebook (3.10): a second launch brings the first one's
window back instead of opening another.

Two copies on one SQLite file is how a notebook earns `database is locked`,
and a second window reads as "it did not know it was open". The
first launch holds a named mutex for its notebook (`DATA_DIR`), so a portable
copy or a test notebook (`SIJIL_DATA_DIR`) is a different Sijil and starts
beside it. It writes `instance.json` - its pid, its port and a token - once
its server is up; a later launch that finds the mutex taken posts the token
to `/api/instance/show` and exits. Windows releases the mutex when the
process ends, however it ends, so a file left by a crash is never trusted on
its own.
"""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.request
from typing import Any

from .config import DATA_DIR

FILE = DATA_DIR / "instance.json"
_ERROR_ALREADY_EXISTS = 183
# Held for the life of the process: closing it would let a second Sijil in.
_held: list[Any] = []


def _mutex_name() -> str:
    key = os.path.normcase(os.path.abspath(str(DATA_DIR)))
    return "Local\\Sijil-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def claim() -> bool:
    """True when this process is the first Sijil on its notebook."""
    if sys.platform != "win32":
        return True
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        handle = kernel32.CreateMutexW(None, False, _mutex_name())
        already = ctypes.get_last_error() == _ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001 - no mutex is no single-instance, never no Sijil
        return True
    if not handle:
        return True
    _held.append(handle)
    return not already


def release() -> None:
    """Let another Sijil have this notebook while this process lives on: the
    old one waiting for the new one to start (`selfupdate.py`)."""
    while _held:
        with contextlib.suppress(Exception):
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle(_held.pop())


def publish(port: int) -> str:
    """Say where this Sijil answers. The token keeps whatever else might
    later bind the same port from being mistaken for it."""
    token = secrets.token_hex(16)
    with contextlib.suppress(OSError):
        FILE.write_text(json.dumps({"pid": os.getpid(), "port": port, "token": token}),
                        encoding="utf-8")
    return token


def forget() -> None:
    with contextlib.suppress(Exception):
        if json.loads(FILE.read_text(encoding="utf-8")).get("pid") == os.getpid():
            FILE.unlink()


def wake_first(timeout: float = 20.0) -> bool:
    """Ask the Sijil already running to show its window.

    It may still be starting - its file not written, its server not up - so
    this asks again until it answers or `timeout` passes. Whoever launched
    this process just clicked, so this one may bring a window to the front;
    `AllowSetForegroundWindow` hands that right to the other process, or
    Windows would only flash its taskbar button.
    """
    # No proxy: an HTTP_PROXY in the environment would send 127.0.0.1 to it.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            info = json.loads(FILE.read_text(encoding="utf-8"))
            if sys.platform == "win32":
                with contextlib.suppress(Exception):
                    ctypes.windll.user32.AllowSetForegroundWindow(int(info["pid"]))
            request = urllib.request.Request(
                f"http://127.0.0.1:{int(info['port'])}/api/instance/show", data=b"{}", method="POST",
                headers={"Content-Type": "application/json", "X-Sijil-Instance": str(info["token"])})
            with opener.open(request, timeout=3) as reply:
                if json.loads(reply.read().decode("utf-8")).get("shown"):
                    return True
        except Exception:  # noqa: BLE001 - not up yet, or the file is half written
            pass
        time.sleep(0.4)
    return False


def tell(title: str, text: str) -> None:
    """A message box for when there is no window to say it in."""
    if sys.platform != "win32":
        print(f"{title}: {text}", file=sys.stderr)
        return
    with contextlib.suppress(Exception):
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)   # MB_ICONINFORMATION
