r"""The real Sijil window - WebView2, its right-click menu and all - off-screen,
with a Chrome DevTools port, so it can be driven without touching the desktop.

    $env:SIJIL_DATA_DIR = "C:\Temp\sijiltest"     # a real path, never empty
    .venv\Scripts\python.exe tools\window_harness.py [--cdp 9340]
    .venv\Scripts\python.exe tools\cdp.py script.py   # drive it

The window sits at (-4000, -4000): nothing shows, and a screenshot through
CDP (`Page.captureScreenshot`) is of this window only - never the user's
screen. Input sent through CDP (`Input.dispatchMouseEvent` with the right
button) raises WebView2's real ContextMenuRequested, which a browser cannot.
"""

import argparse
import os
import sys
from pathlib import Path

data = os.environ.get("SIJIL_DATA_DIR", "")
if not data or Path(data).resolve() == (Path(os.environ.get("APPDATA", "")) / "Sijil").resolve():
    raise SystemExit("Set SIJIL_DATA_DIR to a throwaway folder first - never the real notebook.")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
parser = argparse.ArgumentParser()
parser.add_argument("--cdp", type=int, default=9340, help="DevTools port")
args = parser.parse_args()

import webview  # noqa: E402

webview.settings["REMOTE_DEBUGGING_PORT"] = args.cdp
import sijil.__main__ as app  # noqa: E402

app.window_geometry = lambda width=1500, height=950: (-4000, -4000, width, height)
# Last run's windows still open again (3.12), but never where they sat: a
# notebook copied from the real one brings the real windows.json with it.
app.restore_geometry = lambda saved: None
raise SystemExit(app.main([]))
