"""Every test runs against throwaway folders, never the user's notebook.

`config.DATA_DIR` - and the paths other modules copy from it - are fixed when
`sijil` is first imported, and an empty `SIJIL_DATA_DIR` falls through to the
real `%APPDATA%\\Sijil`. So the variables are set here, before anything
imports `sijil`, to a throwaway folder; then the `sandbox` fixture gives each
test folders of its own and points every import-time path at them.
"""

from __future__ import annotations

import os
import shutil
import socket
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Where the user's real things are, read before anything is changed.
_APPDATA = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
REAL = [Path(_APPDATA) / "Sijil", Path.home() / ".claude", Path.home() / ".claude.json",
        Path.home() / ".claude-mem"]

# A placeholder for import time only: each test moves to its own tmp_path.
_SESSION = Path(tempfile.mkdtemp(prefix="sijiltests-"))
_ENV = {
    "SIJIL_DATA_DIR": _SESSION / "data",
    "CLAUDE_CONFIG_DIR": _SESSION / "claude",
    "CLAUDE_MEM_DATA_DIR": _SESSION / "claude-mem",
    "SIJIL_PAD_DIR": _SESSION / "pad",
}
for _key, _path in _ENV.items():
    _path.mkdir(parents=True, exist_ok=True)
    os.environ[_key] = str(_path)
# A session's folder decides its project in SijilMCP; the one running the
# tests is not a test's.
os.environ.pop("CLAUDE_PROJECT_DIR", None)


def assert_throwaway(path: Path | str) -> None:
    """Refuse a path that is, or is inside, one of the user's real places."""
    assert str(path).strip(), "an empty path falls through to the real notebook"
    full = Path(path).resolve()
    for real in REAL:
        real = real.resolve()
        assert full != real and real not in full.parents, f"{full} is the user's real {real}"


for _path in _ENV.values():
    assert_throwaway(_path)

# Only now may sijil be imported.
from sijil import config  # noqa: E402

assert config.DATA_DIR == _ENV["SIJIL_DATA_DIR"], "sijil was imported before conftest set its folder"
assert_throwaway(config.DATA_DIR)

import sijil.claudeapi  # noqa: E402,F401 - every module that copies a path at import time
import sijil.cleanup  # noqa: E402,F401
import sijil.instance  # noqa: E402,F401
import sijil.mcpserver  # noqa: E402,F401
import sijil.relocate  # noqa: E402,F401
import sijil.server  # noqa: E402,F401
from sijil import db as sijil_db  # noqa: E402


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # Each test works in its own tmp_path. Anything written to the
    # import-time folder slipped past the sandbox fixture.
    leaked = [p for p in _SESSION.rglob("*") if p.is_file()]
    if leaked:
        print(f"\nsijil tests: files escaped the sandbox into {_SESSION}: {leaked[:5]}")
        session.exitstatus = 1
    shutil.rmtree(_SESSION, ignore_errors=True)


@dataclass
class Sandbox:
    root: Path
    data: Path        # Sijil's data folder (SIJIL_DATA_DIR)
    claude: Path      # CLAUDE_CONFIG_DIR: .claude.json, projects/, history.jsonl
    mem: Path         # CLAUDE_MEM_DATA_DIR, left empty: claude-mem is not there
    pad: Path         # SIJIL_PAD_DIR
    home: Path        # the user's home, as far as Path.home() can tell
    work: Path        # where a test's "project folders" live

    @property
    def db_file(self) -> Path:
        return self.data / "sijil.db"


@pytest.fixture
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sandbox:
    box = Sandbox(root=tmp_path, data=tmp_path / "data", claude=tmp_path / "claude",
                  mem=tmp_path / "claude-mem", pad=tmp_path / "pad", home=tmp_path / "home",
                  work=tmp_path / "work")
    for path in (box.data, box.claude, box.mem, box.pad, box.home, box.work):
        path.mkdir()
        assert_throwaway(path)
    monkeypatch.setenv("SIJIL_DATA_DIR", str(box.data))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(box.claude))
    monkeypatch.setenv("CLAUDE_MEM_DATA_DIR", str(box.mem))
    monkeypatch.setenv("SIJIL_PAD_DIR", str(box.pad))
    # Path.home() reads USERPROFILE on Windows and HOME elsewhere: anything
    # that falls back to the home folder lands in the sandbox too.
    monkeypatch.setenv("USERPROFILE", str(box.home))
    monkeypatch.setenv("HOME", str(box.home))
    # The editors' lists of recent projects are looked for here.
    monkeypatch.setenv("APPDATA", str(box.home / "AppData" / "Roaming"))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)

    # Every path a sijil module copied from the import-time data folder,
    # moved to this test's.
    base = _ENV["SIJIL_DATA_DIR"]
    for name, module in list(sys.modules.items()):
        if module is None or not (name == "sijil" or name.startswith("sijil.")):
            continue
        for attr, value in list(vars(module).items()):
            if isinstance(value, Path) and (value == base or base in value.parents):
                monkeypatch.setattr(module, attr, box.data.joinpath(*value.relative_to(base).parts))
    # `Database(path=DB_FILE)`: the default was taken when the class was made.
    monkeypatch.setattr(sijil_db.Database.__init__, "__defaults__", (box.db_file,))
    assert config.DATA_DIR == box.data and sijil_db.Database.__init__.__defaults__[0] == box.db_file

    # Every notebook a test opens is closed after it, so Windows lets the
    # folder go.
    opened: list[sijil_db.Database] = []
    original = sijil_db.Database._open

    def tracked_open(self: sijil_db.Database) -> None:
        assert_throwaway(self.path)
        original(self)
        opened.append(self)

    monkeypatch.setattr(sijil_db.Database, "_open", tracked_open)
    yield box
    for database in opened:
        try:
            database.close()
        except Exception:  # noqa: BLE001 - already closed by the test
            pass


@pytest.fixture
def client(sandbox: Sandbox):
    """The API, in-process, on the sandbox's notebook."""
    from fastapi.testclient import TestClient

    from sijil.server import create_app

    with TestClient(create_app()) as c:
        yield c


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class StandIn:
    """The made-up `claude` a test runs (`standin.py`), and what it was told."""

    def __init__(self, here: Path) -> None:
        self.here = here

    def says(self, **what: object) -> None:
        import json
        (self.here / "says.json").write_text(json.dumps({"state": "done", **what}), encoding="utf-8")

    def now(self, job: str, **what: object) -> None:
        """A run changes by itself."""
        import json
        path = self.here / "runs.json"
        runs = json.loads(path.read_text(encoding="utf-8"))
        runs[job].update(what)
        path.write_text(json.dumps(runs), encoding="utf-8")

    def calls(self, first: str = "") -> list[dict]:
        import json
        path = self.here / "calls.jsonl"
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        return [r for r in rows if not first or r["args"][0] == first]


@pytest.fixture
def claude(sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch) -> StandIn:
    import json

    from sijil import claudecli
    here = sandbox.root / "standin"
    here.mkdir()
    shutil.copy2(Path(__file__).with_name("standin.py"), here / "standin.py")
    (here / "where.json").write_text(json.dumps({"claude": str(sandbox.claude)}), encoding="utf-8")
    if sys.platform == "win32":
        program = here / "claude.cmd"
        program.write_text(f'@"{sys.executable}" "%~dp0standin.py" %*\r\n', encoding="utf-8")
    else:
        program = here / "claude"
        program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{here}/standin.py" "$@"\n', encoding="utf-8")
        program.chmod(0o755)
    monkeypatch.setattr(claudecli, "find_claude", lambda: str(program))
    return StandIn(here)
