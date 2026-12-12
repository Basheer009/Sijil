"""Which Windows virtual desktop a window is on, and putting it back there.

3.12 reopened last run's windows where they sat, but all on the desktop
Sijil was started on; the user keeps project windows on desktops of their
own. `IVirtualDesktopManager` (shobjidl_core.h) is the documented part of
virtual desktops: it says which desktop a window is on and moves a window of
the calling process to another. It has no type library, so it is called
through its vtable, as `spelling.py` calls the spell checker.

Windows 11 keeps its desktops, and their ids, across a restart. A desktop
removed since is an id that no longer moves anything: the window stays where
it opened.
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import POINTER, byref, c_void_p, c_wchar_p, wintypes
from typing import Optional

_CLSID = "{AA509086-5CA9-4C25-8F95-589D3C07B48A}"
_IID = "{A5CD92FF-29BE-454C-8D04-D82879FB3F1B}"
# IVirtualDesktopManager, after IUnknown's three:
# 3 IsWindowOnCurrentVirtualDesktop, 4 GetWindowDesktopId, 5 MoveWindowToDesktop
_GET, _MOVE = 4, 5


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                ("d4", ctypes.c_ubyte * 8)]


def _method(obj: c_void_p, index: int, *argtypes):
    vtable = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(vtable[index])


def _release(obj: c_void_p) -> None:
    if obj:
        vtable = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(wintypes.ULONG, c_void_p)(vtable[2])(obj)


def _with_manager(work):
    """Run `work(manager)` with COM up on this thread; None on any failure.
    The callers are a window's FormClosing (the GUI thread, already an
    apartment: S_FALSE) and a `shown` handler (a thread of pywebview's)."""
    if sys.platform != "win32":
        return None
    ole32 = ctypes.oledll.ole32
    initialised = False
    manager = c_void_p()
    try:
        try:
            ole32.CoInitializeEx(None, 2)
            initialised = True
        except OSError:
            pass                                 # RPC_E_CHANGED_MODE: usable as it is
        clsid, iid = _GUID(), _GUID()
        ole32.CLSIDFromString(c_wchar_p(_CLSID), byref(clsid))
        ole32.CLSIDFromString(c_wchar_p(_IID), byref(iid))
        ole32.CoCreateInstance(byref(clsid), None, 1, byref(iid), byref(manager))
        return work(manager)
    except Exception:  # noqa: BLE001 - no desktops to speak of: say nothing
        return None
    finally:
        _release(manager)
        if initialised:
            ctypes.windll.ole32.CoUninitialize()


def desktop_of(hwnd: int) -> Optional[str]:
    """The id of the desktop a window is on, as `{…}` text - None when it
    has none (hidden, or not a desktop window) or Windows would not say."""
    def work(manager: c_void_p) -> Optional[str]:
        guid = _GUID()
        _method(manager, _GET, wintypes.HWND, POINTER(_GUID))(manager, hwnd, byref(guid))
        if not any((guid.d1, guid.d2, guid.d3, *guid.d4)):
            return None
        text = ctypes.create_unicode_buffer(40)
        ctypes.windll.ole32.StringFromGUID2(byref(guid), text, 40)
        return text.value or None
    return _with_manager(work)


def current() -> Optional[str]:
    """The id of the desktop the user is looking at. The documented manager
    cannot say, so it is read where Explorer keeps it; None before the user
    has ever made a second desktop (there is only one to be on)."""
    if sys.platform != "win32":
        return None
    try:
        import uuid
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\VirtualDesktops") as key:
            raw, _ = winreg.QueryValueEx(key, "CurrentVirtualDesktop")
        return "{" + str(uuid.UUID(bytes_le=bytes(raw))).upper() + "}"
    except (OSError, ValueError, TypeError):
        return None


def keep_on(hwnd: int, desktop: str, tries: int = 25, pause: float = 0.12) -> bool:
    """Move a window onto a desktop and make sure it got there (3.14.1).

    Windows can refuse a window it has only just been shown, and 3.12.1
    asked once and believed it: a window could stay on the wrong desktop.
    Never on the GUI thread - it waits."""
    for _ in range(tries):
        if (desktop_of(hwnd) or "").upper() == desktop.upper():
            return True
        move_to(hwnd, desktop)
        time.sleep(pause)
    return (desktop_of(hwnd) or "").upper() == desktop.upper()


def move_to(hwnd: int, desktop: str) -> bool:
    """Move a window of this process onto a desktop; False when it is
    already there, or the desktop is gone, or anything else says no."""
    def work(manager: c_void_p) -> bool:
        guid = _GUID()
        ctypes.oledll.ole32.CLSIDFromString(c_wchar_p(desktop), byref(guid))
        now = _GUID()
        _method(manager, _GET, wintypes.HWND, POINTER(_GUID))(manager, hwnd, byref(now))
        if bytes(now) == bytes(guid):
            return False
        _method(manager, _MOVE, wintypes.HWND, POINTER(_GUID))(manager, hwnd, byref(guid))
        return True
    return bool(_with_manager(work))
