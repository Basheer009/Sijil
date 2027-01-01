"""Sijil putting a newer one in its place (3.21): the download, the swap and
the way back, with files that stand in for the exes. The real exes are tried
by hand (docs/TESTING.md, *An update*)."""

import hashlib
import io
import json
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sijil import __version__, selfupdate, updates

NEW = "999.0.0"


def package(app=b"MZ new app", mcp=b"MZ new mcp", names=("Sijil/Sijil.exe", "Sijil/SijilMCP.exe")):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in zip(names, (app, mcp)):
            z.writestr(name, data)
    return out.getvalue()


@pytest.fixture
def release(sandbox, monkeypatch):
    """A release page on this computer: change `box` and the next answer changes."""
    box = {"zip": package(), "version": NEW, "digest": None}

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            base = f"http://127.0.0.1:{self.server.server_port}"
            body = box["zip"]
            if self.path == "/latest":
                digest = box["digest"] or "sha256:" + hashlib.sha256(box["zip"]).hexdigest()
                body = json.dumps({"tag_name": f"v{box['version']}", "name": "Sijil", "html_url": "https://evil.example",
                                   "assets": [{"name": f"Sijil-{box['version']}-windows.zip", "size": len(box["zip"]),
                                               "browser_download_url": f"{base}/file.zip", "digest": digest}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("SIJIL_UPDATE_FROM", f"http://127.0.0.1:{server.server_port}")
    yield box
    server.shutdown()


@pytest.fixture
def installed(sandbox, monkeypatch):
    """Sijil as an exe in a folder of its own, with a notebook."""
    here = sandbox.root / "app"
    here.mkdir()
    (here / "Sijil.exe").write_bytes(b"MZ old app")
    (here / "SijilMCP.exe").write_bytes(b"MZ old mcp")
    (sandbox.data / "sijil.db").write_bytes(b"notebook as it was")
    (sandbox.data / "sijil-steps.db").write_bytes(b"steps as they were")
    monkeypatch.setattr(selfupdate, "folder", lambda: here)
    monkeypatch.setattr(selfupdate, "cannot", lambda: "")
    monkeypatch.setattr(selfupdate, "_proves_it_starts", lambda exe, version: None)
    return here


def names(here):
    return sorted(p.name for p in here.iterdir())


def prepare():
    return selfupdate.prepare(updates.latest(), lambda *a: None)


def test_the_source_of_a_release_is_github_or_a_test_on_this_computer(sandbox, monkeypatch):
    for given in ("http://evil.example", "http://127.0.0.1.evil.example:80", "https://github.com/x", "http://127.0.0.1:80/x"):
        monkeypatch.setenv("SIJIL_UPDATE_FROM", given)
        assert updates._source() == (updates.LATEST, updates.DOWNLOADS)
    monkeypatch.setenv("SIJIL_UPDATE_FROM", "http://127.0.0.1:8123")
    assert updates._source()[0] == "http://127.0.0.1:8123/latest"
    monkeypatch.delenv("SIJIL_DATA_DIR")                      # never beside the user's own notebook
    assert updates._source()[0] == updates.LATEST


def test_a_download_needs_this_repository_and_a_digest():
    good = {"name": "Sijil-9.9.9-windows.zip", "size": 5, "digest": "sha256:" + "a" * 64,
            "browser_download_url": updates.DOWNLOADS + "v9.9.9/Sijil-9.9.9-windows.zip"}
    assert updates._file([good], "9.9.9", updates.DOWNLOADS)["sha256"] == "a" * 64
    for change in ({"digest": None}, {"digest": "md5:1"}, {"name": "Other.zip"},
                   {"browser_download_url": "https://github.com/someone/else/releases/download/x.zip"}):
        assert updates._file([{**good, **change}], "9.9.9", updates.DOWNLOADS) == {}
    assert updates._file(None, "9.9.9", updates.DOWNLOADS) == {}


def test_prepare_puts_the_new_ones_beside_the_old_and_touches_neither(release, installed):
    plan = prepare()
    assert plan["from"] == __version__ and plan["to"] == NEW
    assert names(installed) == sorted(["Sijil.exe", "SijilMCP.exe", f"Sijil.{NEW}.new.exe", f"SijilMCP.{NEW}.new.exe",
                                       "Sijil.updating"])
    assert (installed / "Sijil.exe").read_bytes() == b"MZ old app"
    assert not list(selfupdate.UPDATE_DIR.glob("*.zip"))


@pytest.mark.parametrize("change, says", [
    ({"digest": "sha256:" + "0" * 64}, "not the file GitHub lists"),
    ({"zip": b"not a zip"}, "does not hold a Sijil"),
    ({"zip": package(app=b"<html>")}, "does not hold a Sijil"),
    ({"zip": package(names=("a.exe", "b.exe"))}, "does not hold a Sijil"),
    ({"digest": "none"}, "no download Sijil can check"),
    ({"version": "0.1"}, "already"),
])
def test_whatever_is_wrong_with_it_changes_nothing(release, installed, change, says):
    release.update(change)
    with pytest.raises(updates.UpdateProblem, match=says):
        prepare()
    assert names(installed) == ["Sijil.exe", "SijilMCP.exe"]
    assert not list(selfupdate.UPDATE_DIR.glob("*.zip")) and not list(selfupdate.UPDATE_DIR.glob("*.part"))


def test_one_that_does_not_start_here_is_told_before_anything_closes(release, installed, monkeypatch):
    monkeypatch.setattr(selfupdate, "_proves_it_starts", REAL_PROOF)
    with pytest.raises(updates.UpdateProblem, match="does not start on this computer"):
        prepare()                                             # "MZ new app" is no program
    assert names(installed) == ["Sijil.exe", "SijilMCP.exe"]


REAL_PROOF = selfupdate._proves_it_starts


class Started:
    """A Sijil that was started: still running, or not."""

    def __init__(self, code=None):
        self.code, self.pid = code, 0

    def poll(self):
        return self.code


def launch(monkeypatch, tell, code=None):
    """What `start` starts: each start is noted, the first calls `tell`."""
    started = []

    def start(exe):
        started.append(exe.read_bytes())
        if len(started) == 1:
            tell()
        return Started(code)
    monkeypatch.setattr(selfupdate, "start", start)
    monkeypatch.setattr(selfupdate, "_wait_for_webview", lambda: None)
    monkeypatch.setattr(selfupdate, "end_tree", lambda pid: None)
    return started


def test_the_new_one_runs_and_the_old_ones_wait_to_be_deleted(release, installed, sandbox, monkeypatch):
    plan = prepare()

    def comes_up():
        monkeypatch.setattr(selfupdate, "__version__", NEW)
        selfupdate.report_start()
        selfupdate.report("loading")
        selfupdate.report("running")
    started = launch(monkeypatch, comes_up)
    assert selfupdate.swap(plan) == 0
    assert started == [b"MZ new app"]
    assert (installed / "SijilMCP.exe").read_bytes() == b"MZ new mcp"
    assert names(installed) == sorted(["Sijil.exe", "SijilMCP.exe", f"Sijil.{__version__}.old.exe",
                                       f"SijilMCP.{__version__}.old.exe"])
    copy = selfupdate.UPDATE_DIR / f"notebook-{__version__}"
    assert (copy / "sijil.db").read_bytes() == b"notebook as it was"
    assert (copy / "sijil-steps.db").read_bytes() == b"steps as they were"
    # A late beat never writes over the last word.
    time.sleep(1.2)
    assert selfupdate.read_state()["stage"] == "running"
    monkeypatch.setattr(selfupdate.sys, "frozen", True, raising=False)
    selfupdate.tidy()
    assert names(installed) == ["Sijil.exe", "SijilMCP.exe"]
    assert copy.is_dir()                                      # kept two weeks


@pytest.mark.parametrize("how", ["closes", "crashes", "hangs"])
def test_the_old_one_comes_back_with_the_notebook_as_it_was(release, installed, sandbox, monkeypatch, how):
    plan = prepare()
    monkeypatch.setattr(selfupdate, "TO_BEGIN", 0.3)

    def upgrades_then_fails():
        (sandbox.data / "sijil.db").write_bytes(b"upgraded past reading")
        (sandbox.data / "sijil.db-wal").write_bytes(b"and more")
        if how == "crashes":
            monkeypatch.setattr(selfupdate, "__version__", NEW)
            selfupdate.report_start()
            assert selfupdate.crashed("KeyError: 'x'")
            monkeypatch.setattr(selfupdate, "__version__", plan["from"])
    started = launch(monkeypatch, upgrades_then_fails, code=1 if how == "closes" else None)
    assert selfupdate.swap(plan) == 1
    assert started == [b"MZ new app", b"MZ old app"]
    assert names(installed) == ["Sijil.exe", "SijilMCP.exe"]
    assert (installed / "SijilMCP.exe").read_bytes() == b"MZ old mcp"
    assert (sandbox.data / "sijil.db").read_bytes() == b"notebook as it was"
    assert (sandbox.data / "sijil-steps.db").read_bytes() == b"steps as they were"
    assert not (sandbox.data / "sijil.db-wal").exists()
    said = selfupdate.failed()
    assert said["to"] == NEW and said["fresh"] and said["why"]
    assert not selfupdate.failed()["fresh"]                   # said once by itself
    if how == "crashes":
        assert "KeyError" in said["why"]


def test_a_notebook_that_cannot_go_back_is_told_and_its_good_copy_stays(release, installed, sandbox, monkeypatch):
    plan = prepare()

    def upgrades():
        (sandbox.data / "sijil.db").write_bytes(b"upgraded past reading")
        (sandbox.data / "sijil.db-wal").write_bytes(b"and more")
    launch(monkeypatch, upgrades, code=1)
    real = selfupdate.os.replace

    def refuse(a, b):
        if "notebook-" in str(a) and str(b).endswith("sijil-steps.db"):
            raise OSError(28, "No space left on device")
        return real(a, b)
    monkeypatch.setattr(selfupdate.os, "replace", refuse)
    monkeypatch.setattr(selfupdate, "_again", lambda do, seconds=0: do())
    assert selfupdate.swap(plan) == 1
    # All of it or nothing: as the new one left it, with its own WAL.
    assert (sandbox.data / "sijil.db").read_bytes() == b"upgraded past reading"
    assert (sandbox.data / "sijil.db-wal").read_bytes() == b"and more"
    kept = Path(selfupdate.failed()["kept"])
    assert (kept / "sijil.db").read_bytes() == b"notebook as it was"
    assert (kept / "sijil-steps.db").read_bytes() == b"steps as they were"
    selfupdate.tidy(now=True)
    assert (kept / "sijil.db").is_file()


def test_tidying_waits_while_the_new_ones_are_being_put_in(release, installed, monkeypatch):
    monkeypatch.setattr(selfupdate.sys, "frozen", True, raising=False)
    plan = prepare()
    (installed / "SijilMCP.3.0.0.old.exe").write_bytes(b"MZ")
    selfupdate.tidy()                                         # 30 s after the launch, the download just unpacked
    assert all(Path(p).is_file() for p in plan["new"].values()) and (installed / "SijilMCP.3.0.0.old.exe").is_file()
    monkeypatch.setattr(selfupdate.os, "getpid", lambda: -5)  # a second Sijil in this folder
    with pytest.raises(updates.UpdateProblem, match="Another Sijil"):
        prepare()
    selfupdate.tidy()
    assert all(Path(p).is_file() for p in plan["new"].values())
    monkeypatch.setattr(selfupdate, "_processes", lambda: [])  # the one that was at it was ended
    selfupdate.tidy()
    assert names(installed) == ["Sijil.exe", "SijilMCP.exe"]


def test_an_exe_windows_will_not_rename_leaves_everything_as_it_was(release, installed, monkeypatch):
    plan = prepare()
    started = launch(monkeypatch, lambda: None)
    real = selfupdate.os.rename

    def refuse(a, b):
        if str(a).endswith("Sijil.exe"):
            raise PermissionError(13, "Access is denied")
        return real(a, b)
    monkeypatch.setattr(selfupdate.os, "rename", refuse)
    monkeypatch.setattr(selfupdate, "_again", lambda do, seconds=0: do())
    assert selfupdate.swap(plan) == 1
    assert started == [b"MZ old app"]
    assert (installed / "SijilMCP.exe").read_bytes() == b"MZ old mcp"


def test_nobody_waiting_nothing_is_written(sandbox):
    selfupdate.report_start()
    selfupdate.report("running")
    assert not selfupdate.crashed("x")
    assert not selfupdate.STATE_FILE.exists()


def test_an_exe_started_through_wingets_link_is_wingets(monkeypatch):
    monkeypatch.setattr(updates.sys, "frozen", True, raising=False)
    for path, its in (("C:\\Users\\a\\AppData\\Local\\Microsoft\\WinGet\\Links\\sijil.exe", True),
                      ("C:\\Users\\a\\AppData\\Local\\Microsoft\\WinGet\\Packages\\Basheer009.Sijil_x\\Sijil\\Sijil.exe", True),
                      ("C:\\Apps\\Sijil\\Sijil.exe", False)):
        monkeypatch.setattr(updates.sys, "executable", path)
        assert updates.by_winget() is its
