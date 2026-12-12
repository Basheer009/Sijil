"""Reading the system clipboard from Python instead of from the page.

Why this is not `navigator.clipboard.readText()`
------------------------------------------------
It used to be, and the webview asked for permission - *"See text and images
copied to the clipboard"* - on every single launch. That is not a bug in the
prompt: WebView2 stores a permission grant against the page's **origin**, and
this app's origin is `http://127.0.0.1:<ephemeral port>`, a different one every
time it starts (see `__main__.free_port`). A grant made against last launch's
port means nothing to this launch's, so the prompt comes back forever.

Pinning the port would fix the prompt and reintroduce a worse fault - the one
the desktop-shell audit was written about, where two apps bind the same port and
one window loads the other's page. So the clipboard is read here instead. The
server is not a web origin, has no permission model, and needs no grant: the
prompt is gone because nothing in the page asks for the clipboard any more.

Writing mostly stays in the page. `navigator.clipboard.writeText()`
inside a click handler is allowed without any prompt at all - it is only reading
that WebView2 gates.
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from typing import Optional

# CF_UNICODETEXT. The clipboard also offers CF_TEXT, which is the same content
# already mangled through the system codepage - which is precisely how Arabic
# arrives as question marks.
_CF_UNICODETEXT = 13


def available() -> bool:
    return sys.platform == "win32"


def read_text() -> Optional[str]:
    """Whatever text is on the clipboard, or None.

    None covers every failure equally - empty clipboard, an image rather than
    text, or another process holding the clipboard open - because the only
    caller offers to file what it finds and simply offers nothing otherwise.
    Never raises: this runs on every window focus.
    """
    if not available():
        return None
    try:
        return _read_windows()
    except Exception:  # noqa: BLE001 - a focus event must not surface an error
        return None


def _read_windows() -> Optional[str]:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    # GlobalLock returns a pointer, not an int: without these the handle is
    # truncated to 32 bits on a 64-bit build and the read lands on garbage.
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE

    if not user32.IsClipboardFormatAvailable(_CF_UNICODETEXT):
        return None

    # The clipboard is a single system-wide lock and the app that owns it may
    # still be closing. Three quick tries beats both failing on the first miss
    # and blocking the focus handler for any noticeable time.
    for attempt in range(3):
        if user32.OpenClipboard(None):
            break
        if attempt == 2:
            return None
        time.sleep(0.02)
    else:  # pragma: no cover - unreachable, the loop always breaks or returns
        return None

    try:
        handle = user32.GetClipboardData(_CF_UNICODETEXT)
        if not handle:
            return None
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return ctypes.c_wchar_p(pointer).value
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def write_text(text: str) -> bool:
    """Put text on the clipboard from here. For the window's own right-click
    menu: a native menu item is not a click in the page, so the page has no
    user gesture to write with. Never raises."""
    if not available():
        return False
    try:
        return _write_windows(text)
    except Exception:  # noqa: BLE001 - a menu item must not surface an error
        return False


def _write_windows(text: str) -> bool:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE

    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    handle = kernel32.GlobalAlloc(0x0002, size)          # GMEM_MOVEABLE
    if not handle:
        return False
    pointer = kernel32.GlobalLock(handle)
    if not pointer:
        kernel32.GlobalFree(handle)
        return False
    ctypes.memmove(pointer, data, size)
    kernel32.GlobalUnlock(handle)
    for attempt in range(3):
        if user32.OpenClipboard(None):
            break
        if attempt == 2:
            kernel32.GlobalFree(handle)
            return False
        time.sleep(0.02)
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(_CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            return False
        return True                      # the clipboard owns the memory now
    finally:
        user32.CloseClipboard()
