"""Whether a newer Sijil is out (3.17), and its download (3.21). Asked of
GitHub's public releases page, and only after a yes, or on *Check now*: Sijil
makes no request nobody asked for. GitHub sees an address asking for a file
anyone can read - nothing about the person, the notebook or the version they
run. What is done with the download is `selfupdate.py`."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable

LATEST = "https://api.github.com/repos/Basheer009/Sijil/releases/latest"
PAGE = "https://github.com/Basheer009/Sijil/releases"
DOWNLOADS = PAGE + "/download/"
TIMEOUT = 10
# The zip is 36 MB. Ten times that is not a Sijil.
TOO_BIG = 400_000_000


def _source() -> tuple[str, str]:
    """Where the newest release is asked for, and what its download's address
    starts with. A test makes its own release and serves it from this
    computer (`SIJIL_UPDATE_FROM`) - only ever 127.0.0.1, and only beside a
    test's own notebook."""
    own = os.environ.get("SIJIL_UPDATE_FROM", "").rstrip("/")
    if os.environ.get("SIJIL_DATA_DIR") and re.fullmatch(r"http://127\.0\.0\.1:\d+", own):
        return own + "/latest", own + "/"
    return LATEST, DOWNLOADS


class UpdateProblem(Exception):
    """Why GitHub could not be asked, in words for the screen."""


def parts(version: str) -> tuple[int, ...]:
    """`v3.16.1` as numbers that compare. Not a version at all is ()."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+)*)", (version or "").strip())
    return tuple(int(n) for n in found.group(1).split(".")) if found else ()


def newer(version: str, than: str) -> bool:
    return parts(version) > parts(than)


def by_winget() -> bool:
    """Installed by winget, whose record of it an update by hand would break.
    It starts a portable app through a link in its Links folder, so the path
    Windows gives may be the link's."""
    if not getattr(sys, "frozen", False):
        return False
    paths = {sys.executable.lower(), os.path.realpath(sys.executable).lower()}
    return any(f"\\winget\\{place}\\" in path for path in paths for place in ("packages", "links"))


def latest() -> dict[str, Any]:
    """The newest release: `{version, title, url, file}`. `file` is its
    download, `{url, sha256, bytes}`, or {} when it has none Sijil can check."""
    where, downloads = _source()
    ask = urllib.request.Request(where, headers={"User-Agent": "Sijil", "Accept": "application/vnd.github+json"})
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
            "url": url if url.startswith(PAGE) else PAGE,
            "file": _file(data.get("assets"), version, downloads)}


def _file(assets: Any, version: str, downloads: str) -> dict[str, Any]:
    """The release's zip, from this repository and with GitHub's own digest
    of it - or {}: nothing is downloaded that cannot be checked."""
    for asset in assets if isinstance(assets, list) else []:
        if not isinstance(asset, dict) or asset.get("name") != f"Sijil-{version}-windows.zip":
            continue
        url = str(asset.get("browser_download_url") or "")
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest") or "").lower())
        if url.startswith(downloads) and digest:
            return {"url": url, "sha256": digest.group(1), "bytes": int(asset.get("size") or 0)}
    return {}


def download(file: dict[str, Any], target: Path, step: Callable[[int, int], None]) -> None:
    """Fetch a release's zip into `target` and prove it is the one GitHub
    lists. `step(done, total)` is told how far it is."""
    url, want, total = str(file.get("url") or ""), str(file.get("sha256") or ""), int(file.get("bytes") or 0)
    if not want or not url.startswith(_source()[1]):
        raise UpdateProblem("That version has no download Sijil can check. Open its page to get it by hand.")
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    seen, digest = 0, hashlib.sha256()
    try:
        ask = urllib.request.Request(url, headers={"User-Agent": "Sijil"})
        with urllib.request.urlopen(ask, timeout=30) as answer, open(part, "wb") as out:
            while chunk := answer.read(256 * 1024):
                seen += len(chunk)
                if seen > TOO_BIG:
                    raise UpdateProblem("The download is far bigger than Sijil is, so it was stopped.")
                digest.update(chunk)
                out.write(chunk)
                step(seen, max(total, seen))
        if digest.hexdigest() != want:
            raise UpdateProblem("The download is not the file GitHub lists: it arrived damaged, or something on the "
                                "way changed it. Nothing was replaced. Try again.")
        os.replace(part, target)
    except OSError as exc:
        raise UpdateProblem("The download stopped before its end. Nothing was replaced. Check the connection, "
                            "then try again.") from exc
    finally:
        part.unlink(missing_ok=True)
