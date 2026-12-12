"""Sijil's icon beside the clock, while *Keep Sijil running* is on (3.10).

Closing the main window then hides it instead of quitting; this icon brings
it back (a click, or *Open Sijil*) and is the way out (*Quit Sijil*). pystray
runs its own hidden window and message loop on a thread of its own, which
Windows allows for a notification-area icon; it never touches pywebview's
GUI thread - the callbacks it is given do, through pywebview's own calls.
"""

from __future__ import annotations

import contextlib
import threading
from pathlib import Path
from typing import Any, Callable, Optional


class Tray:
    def __init__(self, icon_file: Path, on_open: Callable[[], Any], on_quit: Callable[[], Any]) -> None:
        self.icon_file = icon_file
        self.on_open = on_open
        self.on_quit = on_quit
        self._icon: Optional[Any] = None
        self._lock = threading.Lock()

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
            threading.Thread(target=icon.run, name="sijil-tray", daemon=True).start()
            return True

    def stop(self) -> None:
        with self._lock:
            icon, self._icon = self._icon, None
        if icon is not None:
            with contextlib.suppress(Exception):
                icon.stop()

    def notify(self, title: str, text: str) -> None:
        icon = self._icon
        if icon is None:
            return
        with contextlib.suppress(Exception):
            icon.notify(text, title)

    @staticmethod
    def _run(fn: Callable[[], Any]) -> None:
        # Off the tray's own thread: showing or closing a window waits on the
        # GUI thread, and the tray's menu must not hang while it does.
        threading.Thread(target=fn, name="sijil-tray-action", daemon=True).start()
