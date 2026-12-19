"""Whether a newer Sijil is out (3.17). Asked of GitHub's public releases
page, and only when the user said yes or pressed *Check now*: Sijil makes no
request nobody asked for. GitHub sees an address asking for a file anyone can
read - nothing about the person, the notebook or the version they run."""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from typing import Any

LATEST = "https://api.github.com/repos/Basheer009/Sijil/releases/latest"
PAGE = "https://github.com/Basheer009/Sijil/releases"
TIMEOUT = 10


class UpdateProblem(Exception):
    """Why GitHub could not be asked, in words for the screen."""


def parts(version: str) -> tuple[int, ...]:
    """`v3.16.1` as numbers that compare. Not a version at all is ()."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+)*)", (version or "").strip())
    return tuple(int(n) for n in found.group(1).split(".")) if found else ()


def newer(version: str, than: str) -> bool:
    return parts(version) > parts(than)


def by_winget() -> bool:
    """Installed by winget, whose record of it an update by hand would break."""
    return bool(getattr(sys, "frozen", False)) and "\\winget\\packages\\" in sys.executable.lower()


def latest() -> dict[str, Any]:
    """The newest release: `{version, title, url}`."""
    ask = urllib.request.Request(LATEST, headers={"User-Agent": "Sijil", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(ask, timeout=TIMEOUT) as answer:
            data = json.loads(answer.read(2_000_000).decode("utf-8"))
    except (OSError, ValueError) as exc:
        # URLError and HTTPError are OSErrors.
        raise UpdateProblem("GitHub could not be reached, so Sijil cannot tell whether there is a newer "
                            "version. Try again later.") from exc
    version = str(data.get("tag_name") or "").removeprefix("v") if isinstance(data, dict) else ""
    if not parts(version):
        raise UpdateProblem("GitHub answered, but with no version in it. Try again later.")
    url = str(data.get("html_url") or "")
    # Shown as a link: only ever a page of this repository.
    return {"version": version, "title": str(data.get("name") or "")[:200],
            "url": url if url.startswith(PAGE) else PAGE}
