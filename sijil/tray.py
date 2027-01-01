"""Sijil's icon beside the clock, while *Keep Sijil running* is on (3.10) or
notifications are (3.18): a notification comes from an icon there.

Closing the main window then hides it instead of quitting (*Keep Sijil
running* only); this icon brings it back (a click, or *Open Sijil*) and is
the way out (*Quit Sijil*). A click on a notification runs what came with it
(`notify(..., on_click)`) - pystray itself ignores that click. pystray
runs its own hidden window and message loop on a thread of its own, which
Windows allows for a notification-area icon; it never touches pywebview's
GUI thread - the callbacks it is given do, through pywebview's own calls.
"""

from __future__ import annotations

import contextlib
import threading
from pathlib import Path
from typing import Any, Callable, Optional

# Shell_NotifyIcon's word for a click on the notification itself.
NIN_BALLOONUSERCLICK = 0x0405
# What a notification holds in Windows' own structure, its closing zero left
# out. One character more and the call raises, so nothing was shown at all: a
# project with a long name, a session that asked for a long command (4.0.1).
TITLE, TEXT = 63, 255


def fit(text: str, most: int) -> str:
    """`text` in `most` characters as Windows counts them (an emoji is two)."""
    wide = text.encode("utf-16-le", "replace")
    if len(wide) <= most * 2:
        return text
    return wide[:(most - 1) * 2].decode("utf-16-le", "ignore").rstrip() + "…"


class Tray:
    def __init__(self, icon_file: Path, on_open: Callable[[], Any], on_quit: Callable[[], Any]) -> None:
        self.icon_file = icon_file
        self.on_open = on_open
        self.on_quit = on_quit
        self._icon: Optional[Any] = None
        self._lock = threading.Lock()
        self._on_click: Optional[Callable[[], Any]] = None

    @property
    def running(self) -> bool:
        return self._icon is not None

    def start(self) -> bool:
        with self._lock:
            if self._icon is not None:
                return True
            try:
                import pystray
                from PIL import Image
            except Exception:  # noqa: BLE001 - no tray library: the window just closes
                return False
            try:
                image = Image.open(self.icon_file)
                image.load()
            except Exception:  # noqa: BLE001
                image = Image.new("RGBA", (64, 64), (200, 140, 80, 255))
            menu = pystray.Menu(
                # The default item is what a click on the icon runs.
                pystray.MenuItem("Open Sijil", lambda: self._run(self.on_open), default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit Sijil", lambda: self._run(self.on_quit)),
            )
            self._icon = pystray.Icon("Sijil", image, "Sijil", menu)
            icon = self._icon
            self._hear_clicks(icon)
            threading.Thread(target=icon.run, name="sijil-tray", daemon=True).start()
            return True

    def stop(self) -> None:
        with self._lock:
            icon, self._icon = self._icon, None
        if icon is not None:
            with contextlib.suppress(Exception):
                icon.stop()

    def notify(self, title: str, text: str, on_click: Optional[Callable[[], Any]] = None) -> None:
        icon = self._icon
        if icon is None:
            return
        # The newest notification is the one a click can mean.
        self._on_click = on_click
        with contextlib.suppress(Exception):
            icon.notify(fit(text, TEXT), fit(title, TITLE))

    def _hear_clicks(self, icon: Any) -> None:
        """Wrap pystray's handler of the icon's messages (its Windows backend
        keeps them in `_message_handlers`) to hear a click on a notification."""
        with contextlib.suppress(Exception):
            from pystray._util import win32  # type: ignore[import-not-found]
            original = icon._message_handlers[win32.WM_NOTIFY]

            def on_notify(wparam: Any, lparam: Any) -> Any:
                if lparam == NIN_BALLOONUSERCLICK:
                    fn = self._on_click
                    if fn is not None:
                        self._run(fn)
                    return 0
                return original(wparam, lparam)
            icon._message_handlers[win32.WM_NOTIFY] = on_notify

    @staticmethod
    def _run(fn: Callable[[], Any]) -> None:
        # Off the tray's own thread: showing or closing a window waits on the
        # GUI thread, and the tray's menu must not hang while it does.
        threading.Thread(target=fn, name="sijil-tray-action", daemon=True).start()
