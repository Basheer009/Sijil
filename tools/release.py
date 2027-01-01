"""The GitHub release of a version: its notes, from `changelog.RELEASES`, and
for the newest one the download - a zip of dist\\Sijil.exe and SijilMCP.exe.

    uv run python tools\\release.py 3.11.1 notes.md           # notes only
    uv run python tools\\release.py 3.11.1 notes.md --zip     # and dist\\Sijil-3.11.1-windows.zip
    uv run python tools\\release.py 3.11.1 notes.md --zip --next    # of the exes in dist\\next, while yours runs

Then: git tag -a v3.11.1 -m "Sijil 3.11.1" && git push origin v3.11.1
      gh release create v3.11.1 dist\\Sijil-3.11.1-windows.zip --verify-tag
         --title "Sijil 3.11.1" --notes-file notes.md

Only the newest release carries a download: an older exe would have to be
rebuilt from its tag, and nobody needs one.
"""

from __future__ import annotations

import sys
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sijil.changelog import RELEASES  # noqa: E402

READ_ME = """Sijil {version} for Windows
=========================

Sijil.exe      the app. Run it from anywhere - nothing to install.
SijilMCP.exe   lets Claude Code sessions use Sijil (Settings > Sijil MCP > Connect).
               Keep it in the same folder as Sijil.exe.

Your notebook is kept in %APPDATA%\\Sijil. To keep it beside the exe instead
(a portable copy, on a USB stick say), put an empty file named sijil.db next
to Sijil.exe before the first launch.

Windows may warn that the app is unrecognised (it is not signed): More info >
Run anyway.
"""


def release(version: str) -> dict:
    for r in RELEASES:
        if r["version"] == version:
            return r
    raise SystemExit(f"{version} is not in changelog.RELEASES")


def title(r: dict) -> str:
    # The name is the version alone, as most projects do; what it is about is
    # the first line of the notes.
    return f"Sijil {r['version']}"


def notes(r: dict, download: bool) -> str:
    day = date.fromisoformat(r["date"])
    out = [f"## {r['title']}", "", f"*Released {day.day} {day:%b %Y}.*", ""]
    for s in r["sections"]:
        out += [f"### {s['heading']}", ""]
        out += [f"- {item}" for item in s["items"]]
        out.append("")
    if download:
        out += ["### Download", "",
                f"`Sijil-{r['version']}-windows.zip` holds `Sijil.exe` (the app, nothing to "
                "install) and `SijilMCP.exe` (for Claude Code; keep the two together). "
                "Windows 10 or 11.", ""]
    else:
        out += ["*No download for this version - the newest release has one.*", ""]
    return "\n".join(out)


def make_zip(version: str, built: str = "") -> Path:
    dist = ROOT / "dist"
    target = dist / f"Sijil-{version}-windows.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("Sijil.exe", "SijilMCP.exe"):
            z.write(dist / built / name, f"Sijil/{name}")
        z.writestr("Sijil/README.txt", READ_ME.format(version=version).replace("\n", "\r\n"))
        # The exes bundle other people's libraries: their licences ride along.
        for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            z.write(ROOT / name, f"Sijil/{name}.txt" if name == "LICENSE" else f"Sijil/{name}")
    return target


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        raise SystemExit(__doc__)
    version, out = args
    r = release(version)
    want_zip = "--zip" in sys.argv
    Path(out).write_text(notes(r, download=want_zip), encoding="utf-8")
    print(title(r))
    if want_zip:
        print(make_zip(version, "next" if "--next" in sys.argv else ""))


if __name__ == "__main__":
    main()
