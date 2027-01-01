"""Entry point: start the local API on a background thread, then open the window.

The server has to be running before the webview navigates to it, so we wait on
uvicorn's own `started` flag rather than sleeping and hoping.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import re
import socket
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlencode

import uvicorn

from . import children, desktops, instance, selfupdate, spelling
from .config import DATA_DIR, PORTABLE_DIR, WEB_DIR, WEBVIEW_DIR, ensure_dirs
from .server import CURRENT_WINDOW, create_app
from .tray import Tray

WINDOW_TITLE = "Sijil"
ICON_FILE = WEB_DIR / "icon.ico"
# This app's own identity in the Windows taskbar. Without it the process is
# filed under python.exe/pythonw.exe, and every Python-backed app on the machine
# shares a single taskbar button with the others stacked behind it.
APP_ID = "Basheer.Sijil.1"
# A portable copy is a different app to Windows, or the two stack on one button.
if PORTABLE_DIR:
    APP_ID += ".Portable"
NO_PROXY = "--no-proxy-server"
# bark-950, so the window does not flash white before the page paints.
WINDOW_BACKGROUND = "#14100D"
# The title bar wears the page's own colours (`surface-0` and `text-1` in
# app.css), in whichever theme the app is in - not the system's. pywebview
# paints it from the Windows setting, which put a black bar over a light page.
TITLE_COLORS = {"dark": ((36, 34, 32), (240, 237, 232)),
                "light": ((255, 254, 251), (40, 30, 21))}
# WebView2's own right-click menu items that make no sense in an app: it is
# not a browser, and there is nothing to go back to or print. What stays is
# the editing menu - and the spelling suggestions, which are why it is on.
# Every submenu goes too (More tools, which holds Share; Writing direction),
# and "other" - Import passwords and the like (2.3 dropped it too, and kept
# the suggestions).
_MENU_DROP = {"back", "forward", "reload", "saveAs", "print", "createQrCode", "share",
              "webCapture", "inspectElement", "openLinkInNewWindow", "saveLinkAs",
              "copyLinkToHighlight", "saveImageAs", "copyImageLocation", "saveMediaAs",
              "openLinkInNewTab", "readAloud", "translate", "emoji", "moreTools", "other"}
# A right-click WebView2 has handed to the page and is waiting on, per window:
# (event args, deferral, the WinForms control whose thread it must finish on).
_MNEMONIC = re.compile("&(.)")        # "Cu&t" is Cut, "&&" a literal &
_MENUS: dict[int, tuple[Any, Any, Any]] = {}


def forget_bootloader_env() -> None:
    """Take PyInstaller's own variables out of the environment, so nothing
    Sijil starts carries them.

    The frozen exe's bootloader hands its Python process `_PYI_ARCHIVE_FILE`,
    `_PYI_APPLICATION_HOME_DIR` (the `_MEI…` temp folder) and
    `_PYI_PARENT_PROCESS_LEVEL`; every child inherits them. A terminal opened
    by Run or *Open Claude* passed them on to everything started in it, and a
    PyInstaller app started there - Sijil itself, or any other - took itself
    for Sijil's own child and looked for its Python DLL in a temp folder that
    was gone ("Failed to load Python DLL"). Only the bootloader reads them,
    and it is done by now (PyInstaller's own splash module deletes its
    variable the same way). Run unfrozen too: `python main.py` started from
    such a terminal has them as well. Deleting from `os.environ` unsets the
    process environment, which `subprocess` and `os.startfile` both use.
    """
    for key in [k for k in os.environ if k.upper().startswith(("_PYI_", "_MEIPASS"))]:
        os.environ.pop(key, None)


def _set_app_id() -> None:
    """Claim a taskbar identity of our own. Must run before the window exists.

    `webview.start(icon=...)` sets the window icon; it does not affect grouping,
    which Windows decides from the AppUserModelID alone.
    """
    if sys.platform != "win32":
        return
    with contextlib.suppress(Exception):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def paint_title_bar(window: Any, theme: str) -> None:
    """Colour a window's title bar to match the page (Windows 11; older
    Windows takes only the dark-mode flag, and anything else ignores it)."""
    if sys.platform != "win32":
        return
    with contextlib.suppress(Exception):
        hwnd = int(window.native.Handle.ToInt64())
        dark = theme == "dark"
        caption, text = TITLE_COLORS["dark" if dark else "light"]
        dwm = ctypes.windll.dwmapi

        def put(attribute: int, value: int) -> None:
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(v), ctypes.sizeof(v))

        put(20, 1 if dark else 0)                                   # DWMWA_USE_IMMERSIVE_DARK_MODE
        put(35, caption[0] | caption[1] << 8 | caption[2] << 16)    # DWMWA_CAPTION_COLOR
        put(36, text[0] | text[1] << 8 | text[2] << 16)             # DWMWA_TEXT_COLOR


def _no_proxy(edgechromium: Any) -> None:
    """Sijil's pages never go through a proxy (3.14.1).

    Windows looks for one by itself (*Automatically detect settings*, on by
    default), and Chromium holds every request - those to 127.0.0.1 too -
    until that has an answer. While the network is coming up after a sleep
    there is none: a page took 22-31 s to make its first request, 0.7 s with
    this (measured in Edge). `--proxy-bypass-list` does not help; the wait
    comes before it. pywebview takes no browser arguments of ours, so they
    are added between its setting `CreationProperties` and its starting
    WebView2 - which is when it docks the control.
    """
    make = edgechromium.WebView2

    def webview2() -> Any:
        control = make()

        def add(sender: Any, _args: Any) -> None:
            with contextlib.suppress(Exception):
                props = sender.CreationProperties
                if props is not None and NO_PROXY not in (props.AdditionalBrowserArguments or ""):
                    props.AdditionalBrowserArguments = f"{props.AdditionalBrowserArguments or ''} {NO_PROXY}".strip()
        control.DockChanged += add
        return control
    edgechromium.WebView2 = webview2


def _quiet_windows() -> None:
    """Let a window open without taking the keyboard (`window.sijil_quiet`).

    pywebview focuses every window it shows. Last run's windows are moved to
    their own virtual desktops as they open, and focusing one that has just
    moved takes the user to that desktop with it (3.14.1).
    """
    with contextlib.suppress(Exception):       # another backend: nothing to patch
        from webview.platforms.winforms import BrowserView
        form = BrowserView.BrowserForm
        original = form.on_shown

        def on_shown(self: Any, *args: Any) -> None:
            if getattr(self.pywebview_window, "sijil_quiet", False):
                self.shown.set()
            else:
                original(self, *args)
        form.on_shown = on_shown


def _patch_webview2() -> None:
    """Turn WebView2's right-click menu back on, and draw it in the page.

    pywebview enables the default context menu only with `debug=True`, so a
    misspelled word had a red underline and no way to pick a suggestion. The
    menu itself is Sijil's (`window.sijilMenu`): WebView2 lists its items,
    the page draws what is left after `_MENU_DROP`, and `menu_pick` runs the
    one chosen - so spelling, cut, copy and paste look like every other menu.
    """
    if sys.platform != "win32":
        return
    try:
        from webview.platforms import edgechromium
    except Exception:  # noqa: BLE001 - another backend: nothing to patch
        return
    original = edgechromium.EdgeChrome.on_webview_ready
    if getattr(original, "_sijil", False):
        return
    _no_proxy(edgechromium)
    _quiet_windows()

    def items_of(menu, word: str) -> tuple[list[dict[str, Any]], bool]:
        """The items to draw, and whether a spelling suggestion came without
        a word to show. WebView2 sends suggestions unlabelled; the Windows
        spell checker - Chromium's source for them - names them, in order."""
        out: list[dict[str, Any]] = []
        suggestions: list[str] = []
        unlabelled = False
        for i in range(menu.Count):
            item = menu[i]
            kind, name = str(item.Kind), str(item.Name)
            if kind == "Separator":
                if out and out[-1]["kind"] != "sep":
                    out.append({"kind": "sep"})
                continue
            if kind == "Submenu" or name in _MENU_DROP:
                continue
            label = _MNEMONIC.sub(lambda m: m.group(1), str(item.Label))
            if name == "spellcheck" and not label:
                if not suggestions:
                    suggestions = spelling.suggest(word) or [""]
                seen = sum(1 for o in out if o.get("name") == "spellcheck")
                label = suggestions[seen] if seen < len(suggestions) else ""
                if not label:
                    unlabelled = True
                    continue
            out.append({"kind": "cmd", "id": int(item.CommandId), "name": name, "label": label,
                        "keys": str(item.ShortcutKeyDescription or ""),
                        "enabled": bool(item.IsEnabled)})
        while out and out[-1]["kind"] == "sep":
            out.pop()
        if out and out[0]["kind"] == "sep":
            out.pop(0)
        return out, unlabelled

    def trim(menu) -> None:
        """WebView2's own menu, less what an app has no use for - the fallback
        when a suggestion has no word to draw it with."""
        for i in range(menu.Count - 1, -1, -1):
            if str(menu[i].Name) in _MENU_DROP or str(menu[i].Kind) == "Submenu":
                menu.RemoveAt(i)
        for i in range(menu.Count - 1, -1, -1):
            sep = str(menu[i].Kind) == "Separator"
            if sep and (i == 0 or i == menu.Count - 1 or str(menu[i - 1].Kind) == "Separator"):
                menu.RemoveAt(i)

    def handler(edge):
        window = edge.pywebview_window

        def on_menu(sender, args) -> None:
            try:
                finish_menu(window, None)          # one still open: closed unchosen
                target = args.ContextMenuTarget
                word = str(target.SelectionText) if target.HasSelection else ""
                items, unlabelled = items_of(args.MenuItems, word)
                if unlabelled and not any(i.get("name") == "spellcheck" for i in items):
                    trim(args.MenuItems)            # suggestions matter more than looks
                    return
                args.Handled = True                 # never WebView2's own menu
                if not any(i["kind"] == "cmd" for i in items):
                    return
                _MENUS[id(window)] = (args, args.GetDeferral(), edge.webview)
                sender.ExecuteScriptAsync(f"window.sijilMenu && window.sijilMenu({json.dumps(items)})")
            except Exception:  # noqa: BLE001 - a menu that fails is just no menu
                finish_menu(window, None)
        return on_menu

    def on_webview_ready(self, sender, args):
        original(self, sender, args)
        with contextlib.suppress(Exception):
            if args.IsSuccess:
                sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True
                sender.CoreWebView2.ContextMenuRequested += handler(self)

    on_webview_ready._sijil = True  # type: ignore[attr-defined]
    edgechromium.EdgeChrome.on_webview_ready = on_webview_ready


def finish_menu(window: Any, command_id: Optional[int]) -> bool:
    """Close the window's pending right-click menu, running `command_id`.

    Called from a request's thread; the WebView2 objects belong to the GUI
    thread, so the work is posted there.
    """
    pending = _MENUS.pop(id(window), None) if window is not None else None
    if pending is None:
        return False
    args, deferral, control = pending

    def run() -> None:
        with contextlib.suppress(Exception):
            if command_id is not None:
                args.SelectedCommandId = command_id
        with contextlib.suppress(Exception):
            deferral.Complete()
    try:
        from System import Action  # type: ignore[import-not-found]
        control.BeginInvoke(Action(run))
    except Exception:  # noqa: BLE001 - already on the GUI thread, or no .NET
        run()
    return True


def free_port() -> Optional[int]:
    """A port on 127.0.0.1 for the server, or None when Windows gives none.

    Windows' own pick first. On some machines that bind is refused with
    WSAEACCES (10013, a stranger's first launch of 3.16.0 died on it): the
    dynamic range can be reserved in blocks (Hyper-V, WSL, Docker), or a
    firewall, antivirus or VPN filters the program. Ports of our own, below
    the dynamic range, get past the first."""
    import random

    tries = [0] + random.sample(range(20000, 48000), 20)
    for port in tries:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", port))
                return int(sock.getsockname()[1])
        except OSError:
            continue
    return None


NO_SERVER = (
    "Sijil could not start.\n\n"
    "Its window talks to a small server Sijil runs on this computer "
    "(127.0.0.1 - nothing leaves the computer), and Windows refused it a "
    "network port.\n\n"
    "A firewall, antivirus or VPN usually does this. Allow Sijil.exe in it, "
    "then start Sijil again.\n\n"
    "If that does not help, run  netsh winsock reset  in a terminal opened "
    "as administrator, and restart Windows.")


def tell_failure(text: str, windowed: bool) -> None:
    """Say why Sijil stops. The windowed exe has no console, so a print
    reaches nobody: a message box there. An older Sijil that waits for this
    one to start hears it instead, and comes back."""
    print(f"Sijil: {text}", file=sys.stderr)
    if selfupdate.crashed(text.split("\n")[0]):
        return
    if windowed and sys.platform == "win32":
        with contextlib.suppress(Exception):
            ctypes.windll.user32.MessageBoxW(None, text, "Sijil", 0x10)  # MB_ICONERROR


def window_geometry(width: int = 1500, height: int = 950) -> tuple[int, int, int, int]:
    """Centre the window inside the usable desktop area.

    Uses the work area rather than the raw screen size, so the window is never
    tucked behind the taskbar, and shrinks to fit on a smaller display.
    """
    left = top = 0
    avail_w = avail_h = 0

    if sys.platform == "win32":
        try:
            rect = wintypes.RECT()
            # SPI_GETWORKAREA = 0x0030 - the desktop minus taskbar and appbars.
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
                left, top = int(rect.left), int(rect.top)
                avail_w = int(rect.right) - left
                avail_h = int(rect.bottom) - top
        except Exception:  # noqa: BLE001 - fall through to the generic path
            avail_w = avail_h = 0

    if avail_w <= 0 or avail_h <= 0:
        try:
            import webview

            screen = webview.screens[0]
            avail_w, avail_h = int(screen.width), int(screen.height) - 64
        except Exception:  # noqa: BLE001
            avail_w, avail_h = 1600, 900

    win_w = max(960, min(width, avail_w - 40))
    win_h = max(640, min(height, avail_h - 40))
    return (
        left + max(0, (avail_w - win_w) // 2),
        top + max(0, (avail_h - win_h) // 2),
        win_w,
        win_h,
    )


# The windows open when Sijil last closed (3.12), and where each one sat:
# `{"main": geometry, "places": [{"key": "p12", ...geometry}]}`, a geometry
# being `x`, `y`, `w`, `h` (logical pixels, the window's normal size) and
# `max`. A file beside the notebook, not a setting: it is the desk, not the
# notebook, and a restored backup must not move windows about.
LAYOUT_FILE = DATA_DIR / "windows.json"


def read_layout() -> dict[str, Any]:
    try:
        data = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_layout(data: dict[str, Any]) -> None:
    with contextlib.suppress(OSError):
        tmp = LAYOUT_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, LAYOUT_FILE)


def restore_geometry(saved: Any) -> Optional[tuple[int, int, int, int]]:
    """Where a saved window goes back to - or None when there is nothing to
    go on, or it would land off every screen (a monitor unplugged since): a
    strip of its title bar has to be on one, or it could not be dragged."""
    try:
        x, y, w, h = (int(saved[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return None
    if w < 400 or h < 300:
        return None
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            scale = (user32.GetDpiForSystem() or 96) / 96
            strip = wintypes.RECT(int((x + 60) * scale), int(y * scale),
                                  int((x + w - 60) * scale), int((y + 30) * scale))
            user32.MonitorFromRect.restype = ctypes.c_void_p
            if not user32.MonitorFromRect(ctypes.byref(strip), 0):   # MONITOR_DEFAULTTONULL
                return None
        except Exception:  # noqa: BLE001 - unsure, so trust the saved place
            pass
    return x, y, w, h


class _Placement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("show", wintypes.UINT),
                ("min_at", wintypes.POINT), ("max_at", wintypes.POINT), ("normal", wintypes.RECT)]


class _Monitor(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT),
                ("flags", wintypes.DWORD)]


_SW_SHOWNOACTIVATE, _SW_SHOWMINNOACTIVE = 4, 7
_RESTORE_TO_MAX = 2                       # WPF_RESTORETOMAXIMIZED


def _placement(hwnd: int) -> Optional[_Placement]:
    place = _Placement(length=ctypes.sizeof(_Placement))
    ok = ctypes.windll.user32.GetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(place))
    return place if ok else None


def window_place(hwnd: int) -> Optional[dict[str, Any]]:
    """Where a window is: its normal place and size in pywebview's logical
    pixels, whether it is maximized or minimized, and the virtual desktop it
    is on. Asked of Windows by handle, so any thread may ask - and a window
    that opened minimized, which WinForms has no `RestoreBounds` for, answers
    like any other. No `desk` for a hidden one (in the tray)."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        user32 = ctypes.windll.user32
        handle = wintypes.HWND(hwnd)
        place = _placement(hwnd)
        if place is None:
            return None
        small, big = bool(user32.IsIconic(handle)), bool(user32.IsZoomed(handle))
        box = wintypes.RECT()
        if small or big:
            # Workspace coordinates: from the work area's corner, not the screen's.
            box = place.normal
            user32.MonitorFromRect.restype = ctypes.c_void_p
            monitor = _Monitor(size=ctypes.sizeof(_Monitor))
            if user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromRect(ctypes.byref(box), 2)),
                                      ctypes.byref(monitor)):
                dx = monitor.work.left - monitor.all.left
                dy = monitor.work.top - monitor.all.top
                box = wintypes.RECT(box.left + dx, box.top + dy, box.right + dx, box.bottom + dy)
        elif not user32.GetWindowRect(handle, ctypes.byref(box)):
            return None
        scale = (user32.GetDpiForWindow(handle) or 96) / 96
    except Exception:  # noqa: BLE001
        return None
    out: dict[str, Any] = {
        "x": round(box.left / scale), "y": round(box.top / scale),
        "w": round((box.right - box.left) / scale), "h": round((box.bottom - box.top) / scale),
        "max": big or (small and bool(place.flags & _RESTORE_TO_MAX)), "min": small}
    desk = desktops.desktop_of(hwnd)
    if desk:
        out["desk"] = desk
    return out


def cloak(hwnd: int, on: bool) -> None:
    """Keep a window shown but not drawn (DWMWA_CLOAK), or draw it again."""
    with contextlib.suppress(Exception):
        value = ctypes.c_int(1 if on else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 13, ctypes.byref(value), 4)


def show_quietly(hwnd: int, minimized: bool, maximized: bool, behind: int = 0) -> None:
    """Show a window for the first time without activating it: in the
    taskbar, or open behind `behind`. On the GUI thread."""
    user32 = ctypes.windll.user32
    handle = wintypes.HWND(hwnd)
    # Making the form and its WebView2 already made it this thread's active
    # window, hidden as it is: the keyboard goes back to the one it took it from.
    if behind and user32.GetActiveWindow() == hwnd:
        user32.SetActiveWindow(wintypes.HWND(behind))
    # No way to maximize one without activating it: it waits in the taskbar.
    minimized = minimized or maximized
    if minimized:
        cloak(hwnd, True)
    # Open first, always: Windows does not tell a window shown straight to
    # the taskbar that it is shown, and WinForms would not load its page.
    user32.ShowWindow(handle, _SW_SHOWNOACTIVATE)
    if minimized:
        user32.ShowWindow(handle, _SW_SHOWMINNOACTIVE)
        place = _placement(hwnd) if maximized else None
        if place is not None:
            place.flags |= _RESTORE_TO_MAX
            user32.SetWindowPlacement(handle, ctypes.byref(place))
        cloak(hwnd, False)
    elif behind:                           # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        user32.SetWindowPos(handle, wintypes.HWND(behind), 0, 0, 0, 0, 0x0013)


class ServerThread(threading.Thread):
    def __init__(self, app, port: int) -> None:
        super().__init__(name="sijil-server", daemon=True)
        # `log_config=None`: uvicorn's default config builds a formatter that
        # asks `sys.stdout.isatty()`, and in the windowed exe there is no
        # stdout at all - the exe died at launch with "Unable to configure
        # formatter 'default'". The app logs nothing worth a config anyway.
        config = uvicorn.Config(app, host="127.0.0.1", port=port,
                                log_level="warning", access_log=False, log_config=None,
                                # uvicorn's 5 s is less than the page's own 10 s
                                # tick, so every tick was a new connection.
                                timeout_keep_alive=65)
        self.server = uvicorn.Server(config)
        self.port = port

    def run(self) -> None:
        self.server.run()

    def wait_until_ready(self, timeout: float = 30.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.server.started:
                return True
            if not self.is_alive():
                return False
            time.sleep(0.05)
        return False

    def shutdown(self) -> None:
        self.server.should_exit = True
        self.join(timeout=8)


def main(argv: Optional[list[str]] = None) -> int:
    try:
        return _main(argv)
    except Exception as exc:
        # The windowed exe answers an exception with a dialog, and stays: the
        # older Sijil that waits for this one would wait for a click.
        if selfupdate.crashed(f"{type(exc).__name__}: {exc}"):
            os._exit(1)
        raise


def _main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="sijil", description="Sijil project notebook")
    parser.add_argument("--no-window", action="store_true",
                        help="run the server only and print its URL (open it in a browser)")
    parser.add_argument("--port", type=int, default=0, help="fixed port instead of an ephemeral one")
    parser.add_argument("--debug", action="store_true", help="open the webview devtools")
    parser.add_argument("--self-check", metavar="FILE", default="",
                        help="load everything, write the version to FILE and stop (an older Sijil asks, "
                             "before it updates itself)")
    args = parser.parse_args(argv)

    # A `console=False` PyInstaller build starts with no stdout or stderr, so
    # any library that prints, or checks `isatty()`, raises instead. Give it
    # somewhere to write that goes nowhere.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))

    forget_bootloader_env()
    children.adopt()
    if args.self_check:
        return selfupdate.self_check(Path(args.self_check))
    ensure_dirs()
    _set_app_id()

    # One Sijil per notebook (3.10): launched again, it shows the window that
    # is already open and goes. `--no-window` is a server for tests and a
    # browser and never stops for another; it only holds the notebook (and
    # writes instance.json, for SijilMCP - 3.11) when nothing else does.
    first = instance.claim()
    if not args.no_window and not first:
        if instance.wake_first():
            return 0
        instance.tell("Sijil", "Sijil is already running, but it did not answer. "
                               "Close it from the tray or Task Manager, then open it again.")
        return 1

    selfupdate.report_start()

    # Every open window by key: "main", or "p<id>" for a project in a window
    # of its own ("p0" is General). The dialogs below resolve it lazily - the
    # windows do not exist yet - and open over whichever window asked.
    windows: dict[str, Any] = {}
    minimized: set[str] = set()

    def asking_window() -> Any:
        """The window that sent the request being served, or any still open."""
        return (windows.get(CURRENT_WINDOW.get()) or windows.get("main")
                or next(iter(windows.values()), None))

    def pick_folder() -> Optional[str]:
        """A folder, `None` on cancel, `""` when there is no window to ask."""
        window = asking_window()
        if window is None:
            return ""
        try:
            import webview
            chosen = window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception:  # noqa: BLE001 - a cancelled dialog must not crash the app
            return None
        if not chosen:
            return None
        return chosen[0] if isinstance(chosen, (list, tuple)) else str(chosen)

    def pick_save_path(suggested: str, file_types: tuple[str, ...] = ()) -> Optional[str]:
        """Ask the window where to write an export.

        Three outcomes, and the difference matters: a path, `""` for "there is
        no dialog here" (headless, or the dialog failed) so the server falls
        back to its own exports folder, and `None` for "the user pressed
        cancel" so nothing is written. Collapsing the last two makes a
        `--no-window` export silently do nothing.
        """
        window = asking_window()
        if window is None:
            return ""
        documents = Path.home() / "Documents"
        try:
            import webview
            chosen = window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=str(documents if documents.is_dir() else Path.home()),
                save_filename=suggested,
                **({"file_types": file_types} if file_types else {}),
            )
        except Exception:  # noqa: BLE001 - a broken dialog must not lose the export
            return ""
        if not chosen:
            return None
        return chosen[0] if isinstance(chosen, (list, tuple)) else str(chosen)

    def pick_files(file_types: tuple[str, ...] = ("Sijil database (*.db)", "All files (*.*)"),
                   multiple: bool = False) -> Optional[list[str]]:
        """Files to open - a database to restore, text to read. `None` on
        cancel, and when there is no window to ask."""
        window = asking_window()
        if window is None:
            return None
        try:
            import webview
            chosen = window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=multiple, file_types=file_types,
            )
        except Exception:  # noqa: BLE001 - a cancelled dialog must not crash the app
            return None
        if not chosen:
            return None
        return [str(c) for c in chosen] if isinstance(chosen, (list, tuple)) else [str(chosen)]

    base_url: dict[str, str] = {}

    def open_places() -> list[int]:
        """The places that have a window of their own, as project ids (0 is
        General). The main window keeps its hands off them."""
        return sorted(int(k[1:]) for k in list(windows) if k.startswith("p"))

    def announce() -> None:
        """Tell the main window which places now have a window of their own -
        the only one that asks (`app.elsewhere`); it reads them afresh when
        it opens, so with it closed there is no one to tell.

        From a thread of its own: `evaluate_js` waits for the page, and the
        window events that call this run on the GUI thread it would wait on.
        """
        if "main" in windows:
            places = json.dumps(open_places())
            tell_windows(f"window.sijilWindows && window.sijilWindows({places})", "sijil-announce",
                         only="main")

    def tell_windows(script: str, name: str, only: Optional[str] = None) -> None:
        """Run a line in every open window, from a thread.

        Never while Sijil is closing: windows closed together (Windows
        shutting down, *Quit Sijil*) each called this for the others, whose
        GUI threads were gone - and an `Invoke` into a dead thread while the
        runtime shut down crashed the process (3.12, found closing three
        windows at once). A window that is closing is skipped too.
        """
        if shell["quitting"] or shell["ending"]:
            return

        def send() -> None:
            for key, window in list(windows.items()):
                if (only and key != only) or key not in windows or key in closing or shell["quitting"] or shell["ending"]:
                    continue
                with contextlib.suppress(Exception):
                    window.evaluate_js(script)
        threading.Thread(target=send, name=name, daemon=True).start()

    def close_place(project_id: int) -> bool:
        window = windows.get(f"p{project_id}")
        if window is None:
            return False
        with contextlib.suppress(Exception):
            window.destroy()
        return True

    def paint_title_bars(theme: str) -> None:
        for window in list(windows.values()):
            paint_title_bar(window, theme)

    # ── the windows of the next launch (3.12) ───────────────────────────────
    # `layout` is what windows.json will say: the windows to open next time,
    # in the order they were opened, each with where it last sat. A project
    # window closed by hand while the main window is open is gone from it - the
    # user closed it. One that closes after the main window did, or because
    # Sijil quits or Windows shuts down, is Sijil closing, and stays.
    layout: dict[str, Any] = {"main": None, "places": {}}
    places: dict[str, Optional[dict[str, Any]]] = layout["places"]
    saved = {} if args.no_window else read_layout()
    layout["main"] = saved.get("main")

    layout_lock = threading.Lock()
    hwnds: dict[str, int] = {}
    settling: set[str] = set()            # on their way to their own desktop

    def save_layout() -> None:
        if not args.no_window:
            with layout_lock:
                write_layout({"main": layout["main"],
                              "places": [{"key": k, **(g or {})} for k, g in list(places.items())]})

    def note_place(key: str, hwnd: int) -> bool:
        """Write down where a window is now; True when that is news."""
        now = window_place(hwnd) if key not in settling else None
        old = layout["main"] if key == "main" else places.get(key)
        if not now or (key != "main" and key not in places):
            return False
        now = {**({"desk": old["desk"]} if old and old.get("desk") else {}), **now}
        if now == old:
            return False
        if key == "main":
            layout["main"] = now
        else:
            places[key] = now
        return True

    def watch_places(stop: threading.Event) -> None:
        """Where the windows are, while they are open (3.14.1). It was written
        only as each one closed, so a crash or a power cut took it all back
        to the last clean close - and nothing says when a window changes
        desktop, so it is looked at."""
        while not stop.wait(8):
            if shell["quitting"] or shell["ending"]:
                return
            with contextlib.suppress(Exception):
                news = [note_place(k, h) for k, h in list(hwnds.items()) if k not in closing]
                if any(news):
                    save_layout()

    def ending() -> bool:
        return shell["quitting"] or shell["ending"] or "main" not in windows

    closing: set[str] = set()

    def remember(key: str, sender: Any, event: Any) -> None:
        """Every window's FormClosing: where it sat, and why it is closing."""
        closing.add(key)                      # to_tray takes "main" back out
        with contextlib.suppress(Exception):
            from System.Windows.Forms import CloseReason  # type: ignore[import-not-found]
            # Not `!= UserClosing`: a window Sijil closes itself (Bring it
            # back here) closes for no reason at all, and is still closed.
            if event.CloseReason in (CloseReason.WindowsShutDown, CloseReason.TaskManagerClosing):
                shell["ending"] = True
        with contextlib.suppress(Exception):
            if note_place(key, int(sender.Handle.ToInt64())):
                save_layout()

    def closed(key: str) -> None:
        windows.pop(key, None)
        minimized.discard(key)
        hidden.discard(key)
        closing.discard(key)
        hwnds.pop(key, None)
        if key != "main" and not ending():
            places.pop(key, None)
            save_layout()
        announce()

    def track(key: str, window: Any, geometry: Optional[dict[str, Any]] = None) -> None:
        windows[key] = window
        window.events.closed += lambda: closed(key)
        window.events.minimized += lambda: minimized.add(key)
        window.events.restored += lambda: minimized.discard(key)
        window.events.maximized += lambda: minimized.discard(key)

        def hook() -> None:
            with contextlib.suppress(Exception):
                window.native.FormClosing += lambda sender, event: remember(key, sender, event)
                hwnds[key] = int(window.native.Handle.ToInt64())
        window.events.shown += hook
        if key == "main":
            # Back after closing while other windows kept Sijil open: what is
            # open now is the desk again, not what was open when it closed.
            for gone in [k for k in places if k not in windows]:
                places.pop(gone, None)
        else:
            # What is known of where it was, until it says where it is.
            places[key] = geometry or places.get(key)
        save_layout()

    def open_window(project_id: Optional[int], title: str, extra: dict[str, str],
                    geometry: Optional[dict[str, Any]] = None, quiet: bool = False) -> bool:
        """A place in a window of its own; one window per place.

        Asked for a place that already has a window, that window comes to the
        front - and is told what to open, when there is something to open.
        `quiet` (last run's windows, at launch): it opens without taking the
        keyboard, and one that was on another desktop opens there, minimized.
        """
        if not windows or not base_url:
            return False                       # --no-window: the page opens a tab
        import webview

        key = "main" if project_id is None else f"p{project_id}"
        existing = windows.get(key)
        if existing is not None:
            if extra:
                with contextlib.suppress(Exception):
                    existing.evaluate_js(f"window.sijilOpen && window.sijilOpen({json.dumps(extra)})")
            return bring(key)

        params = {"w": key, **({} if project_id is None else {"project": project_id}), **extra}
        # Cascade from the main window's spot, so a new window never lands
        # exactly on top of the one it came from.
        # Last run's place for a window opened again at launch.
        step = 36 * (len(windows) % 8)
        x, y, win_w, win_h = window_geometry(1320 if project_id is not None else 1500, 900)
        x, y = x + step, y + step
        spot = restore_geometry(geometry)
        if spot:
            x, y, win_w, win_h = spot
        window = webview.create_window(
            title, f"{base_url['url']}?{urlencode(params)}",
            width=win_w, height=win_h, x=x, y=y,
            min_size=(860, 600) if project_id is not None else (1040, 680),
            background_color=WINDOW_BACKGROUND, text_select=True, confirm_close=False,
            maximized=bool(spot and geometry and geometry.get("max") and not quiet),
        )
        saved_place = {k: v for k, v in (geometry or {}).items() if k != "key"} or None
        track(key, window, saved_place)
        if quiet and key != "main":
            open_quietly(key, window, saved_place or {})
        if key == "main":
            window.events.shown += lambda: hook_close(window)
        announce()
        return True

    def open_quietly(key: str, window: Any, was: dict[str, Any]) -> None:
        """A restored window's way onto the desk (3.14.1). `before_show` runs on
        the GUI thread just before pywebview shows - and so activates - the
        form: already shown by then, its `Show` has nothing left to do. Then
        the virtual desktop it was on (3.12.1), even when its place was
        refused: a desktop is not a monitor. Never the main window: it opens
        where Sijil was started, in front of the user who started it."""
        desk, here = str(was.get("desk") or ""), desktops.current() or ""
        away = bool(desk and here and desk.upper() != here.upper())
        if away:
            settling.add(key)

        def before_show() -> None:
            with contextlib.suppress(Exception):
                main_window = windows.get("main")
                front = int(main_window.native.Handle.ToInt64()) if main_window else 0
                show_quietly(int(window.native.Handle.ToInt64()), away or bool(was.get("min")),
                             bool(was.get("max")), front)

        def shown() -> None:                   # a thread of pywebview's
            try:
                if away:
                    desktops.keep_on(int(window.native.Handle.ToInt64()), desk)
            except Exception:  # noqa: BLE001 - it stays where it opened
                pass
            finally:
                settling.discard(key)
                window.sijil_quiet = False
        window.sijil_quiet = True
        window.events.before_show += before_show
        window.events.shown += shown

    def menu_pick(command_id: Optional[int]) -> bool:
        return finish_menu(asking_window(), command_id)

    # ── the tray (3.10) ─────────────────────────────────────────────────────
    # With `keep_running` on, closing the main window hides it; Sijil goes on
    # in the tray - the server, the windows of single projects, auto sync -
    # until *Quit Sijil*.
    shell = {"keep_running": False, "notify": False, "quitting": False, "told": False, "ending": False}
    hidden: set[str] = set()

    def bring(key: str) -> bool:
        """A window back on screen and in front: out of the tray, out of the
        taskbar if minimized."""
        window = windows.get(key)
        if window is None:
            return False
        with contextlib.suppress(Exception):
            if key in minimized:
                window.restore()
            window.show()                      # Show + Activate
        hidden.discard(key)
        return True

    def show_main() -> bool:
        if not base_url:
            return False
        if "main" in windows:
            return bring("main")
        # Closed while a project's own window kept Sijil open: a new one.
        return open_window(None, WINDOW_TITLE, {}, layout["main"])

    def quit_all() -> None:
        shell["quitting"] = True
        for window in list(windows.values()):
            with contextlib.suppress(Exception):
                window.destroy()
        tray.stop()

    tray = Tray(ICON_FILE, on_open=show_main, on_quit=quit_all)

    # What to do once every window is closed: a newer Sijil waits beside this
    # one (3.21). Empty nearly always.
    update_plan: dict[str, Any] = {}

    def update_to(plan: dict[str, Any]) -> None:
        update_plan.update(plan)
        # The new one's window may come to the front: the user just clicked here.
        with contextlib.suppress(Exception):
            ctypes.windll.user32.AllowSetForegroundWindow(-1)          # ASFW_ANY
        quit_all()

    def on_settings(settings: dict[str, Any]) -> None:
        on = bool(settings.get("keep_running"))
        shell["keep_running"] = on
        shell["notify"] = bool(settings.get("notify"))
        if args.no_window:
            return
        # The icon is there for either: a notification comes from it (3.18).
        if on or shell["notify"]:
            tray.start()
        else:
            tray.stop()
        if not on and "main" in hidden:       # switched off from a project's window
            bring("main")

    def notify(notice: Any) -> None:
        """A notification from the server's watcher (3.18). A click opens
        Home - or the todo it is about - in the main window."""
        if args.no_window or shell["quitting"] or shell["ending"]:
            return
        extra = {"open": f"todo:{notice.todo_id}:{notice.project_id or 0}"} if notice.todo_id else {"tab": "home"}
        tray.start()
        tray.notify(notice.title, notice.text,
                    on_click=lambda: open_window(None, WINDOW_TITLE, extra) or show_main())

    def to_tray(sender: Any, event: Any) -> None:
        """The main window's FormClosing, after pywebview's own: a close the
        user asked for hides the window instead. Windows shutting down, Task
        Manager and *Quit Sijil* still close it - `CloseReason` tells them
        apart, which pywebview's `closing` event cannot."""
        try:
            if shell["quitting"] or not shell["keep_running"] or not tray.running:
                return
            from System.Windows.Forms import CloseReason  # type: ignore[import-not-found]
            if event.CloseReason != CloseReason.UserClosing:
                return
            event.Cancel = True
            sender.Hide()
            hidden.add("main")
            closing.discard("main")
            if not shell["told"]:              # once a run: the user knows after that
                shell["told"] = True
                tray.notify("Sijil is still running",
                            "It keeps working in the background. Click its icon by the "
                            "clock to open it again, or right-click it to quit.")
        except Exception:  # noqa: BLE001 - when in doubt, let the window close
            pass

    def hook_close(window: Any) -> None:
        with contextlib.suppress(Exception):
            window.native.FormClosing += to_tray

    token: dict[str, str] = {}

    def wake(given: str) -> Optional[bool]:
        """`/api/instance/show`: None for a wrong token, else whether the
        window is on its way (False only while there is none to show yet)."""
        if not given or given != token.get("value"):
            return None
        return show_main()

    def told(change: dict[str, Any]) -> None:
        """A Claude Code session wrote to the notebook through SijilMCP, or a
        sync filed something (3.16): every window hears it, to refresh. From a
        thread, as `announce` does."""
        tell_windows(f"window.sijilChanged && window.sijilChanged({json.dumps(change)})", "sijil-told")

    app = create_app(open_folder_dialog=pick_folder, save_file_dialog=pick_save_path,
                     open_file_dialog=pick_files, open_window=open_window,
                     open_places=open_places, close_place=close_place,
                     paint_title_bars=paint_title_bars, menu_pick=menu_pick,
                     wake=None if args.no_window else wake, on_settings=on_settings,
                     instance_token=lambda: token.get("value", ""), told=told,
                     notify=None if args.no_window else notify,
                     update_to=None if args.no_window else update_to)
    port = args.port or free_port()
    if not port:
        tell_failure(NO_SERVER, not args.no_window)
        tray.stop()
        return 1
    server = ServerThread(app, port)
    server.start()

    if not server.wait_until_ready():
        tell_failure(NO_SERVER, not args.no_window)
        tray.stop()
        return 1

    url = f"http://127.0.0.1:{port}/"
    base_url["url"] = url
    if first:
        token["value"] = instance.publish(port)

    selfupdate.report("loading")

    if args.no_window:
        print(f"Sijil server running at {url}  (Ctrl+C to stop)")
        try:
            while server.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            if first:
                instance.forget()
            server.shutdown()
        return 0

    try:
        import webview
    except ImportError:
        print(f"pywebview is not installed. Open {url} in a browser instead.", file=sys.stderr)
        return 1
    _patch_webview2()

    x, y, win_w, win_h = window_geometry()
    spot = restore_geometry(layout["main"])
    if spot:
        x, y, win_w, win_h = spot
    window = webview.create_window(
        WINDOW_TITLE,
        url,
        width=win_w,
        height=win_h,
        x=x,
        y=y,
        maximized=bool(spot and layout["main"].get("max")),
        min_size=(1040, 680),
        background_color=WINDOW_BACKGROUND,
        # Unlike an image grid, this app is *made* of text the user wants to
        # copy back out, so selection stays on.
        text_select=True,
        confirm_close=False,
    )
    track("main", window)
    # `native` is the WinForms form, there once the window is shown.
    window.events.shown += lambda: hook_close(window)

    # Last run's other windows, each a place of its own (3.12) - a project
    # deleted since is skipped. The main window opens on its own last place,
    # as it always has.
    title_of = getattr(app.state, "window_title", None)
    for entry in saved.get("places") or []:
        key = str(entry.get("key", "")) if isinstance(entry, dict) else ""
        if not re.fullmatch(r"p\d+", key) or key in windows:
            continue
        with contextlib.suppress(Exception):
            name = title_of(int(key[1:])) if title_of else None
            if name:
                open_window(int(key[1:]), name, {}, entry, quiet=True)

    # pywebview's winforms backend honours `icon` even though the docstring
    # claims GTK/QT only - without it the window and taskbar inherit whatever
    # python.exe is wearing.
    icon = str(ICON_FILE) if ICON_FILE.exists() else None

    stop = threading.Event()
    threading.Thread(target=watch_places, args=(stop,), name="sijil-places", daemon=True).start()

    def tidy_later() -> None:
        # The Sijil before this one is still leaving when this one starts.
        for wait in (30, 300):
            if stop.wait(wait):
                return
            selfupdate.tidy()
    threading.Thread(target=tidy_later, name="sijil-tidy", daemon=True).start()
    try:
        # private_mode=False: pywebview's default runs WebView2 InPrivate, and
        # Chromium marks every copy out of an InPrivate page as kept from
        # Windows' clipboard history - Win+V never showed what was copied here.
        # The pinned-port trap of private_mode=False (42001) is only for a
        # local-file URL; this window loads the server's own URL.
        webview.start(debug=args.debug, icon=icon, private_mode=False,
                      storage_path=str(WEBVIEW_DIR))
    finally:
        stop.set()
        tray.stop()
        instance.forget()
        with contextlib.suppress(Exception):
            # A sync waiting for its turn never gets one now.
            server.server.force_exit = bool(update_plan)
            server.shutdown()
    if update_plan:
        app.state.close_notebook()
        # Not `return`: a request's thread may still wait for the notebook,
        # and the process would wait for it.
        os._exit(selfupdate.swap(update_plan))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
