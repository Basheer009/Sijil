"""The guard rails themselves: a test that reaches the user's real notebook or
real Claude folder must not be possible by accident."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from conftest import REAL, assert_throwaway


def test_every_path_sijil_uses_is_the_tests_own(sandbox):
    from sijil import claudecli, claudeconf, claudemem, config, scratchpad, sessions
    from sijil.db import Database

    assert config.DATA_DIR == sandbox.data
    assert Database.__init__.__defaults__ == (sandbox.db_file,)
    assert Path.home() == sandbox.home
    assert sessions.claude_dir() == sandbox.claude == claudecli.claude_home()
    assert claudeconf.claude_json() == sandbox.claude / ".claude.json"
    assert claudemem.db_path().parent == sandbox.mem
    assert scratchpad.root() == sandbox.pad
    # Every path a sijil module holds that lives in a data folder is this test's.
    for name, module in list(sys.modules.items()):
        if module is None or not name.startswith("sijil"):
            continue
        for attr, value in vars(module).items():
            if isinstance(value, Path) and value.name and "sijiltests-" in str(value):
                pytest.fail(f"{name}.{attr} = {value} still points at the import-time folder")


def test_the_users_real_places_are_refused():
    for real in REAL:
        with pytest.raises(AssertionError):
            assert_throwaway(real)
        with pytest.raises(AssertionError):
            assert_throwaway(real / "sijil.db")
    with pytest.raises(AssertionError):
        assert_throwaway("")
