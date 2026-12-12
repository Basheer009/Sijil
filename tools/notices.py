"""Write THIRD_PARTY_NOTICES.md: the licences of everything Sijil.exe bundles.

    uv run python tools/notices.py

Run it after a dependency changes (and before a release): the Python packages
come from `uv export --no-dev`, the JavaScript ones from the frontend's
lockfile (everything not marked dev, plus the Svelte runtime the build
compiles in), each with its licence text as the package ships it.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "THIRD_PARTY_NOTICES.md"
# Svelte is a dev dependency (the compiler), but its runtime is in the bundle.
JS_RUNTIME_EXTRA = ["svelte", "esm-env", "clsx"]
LICENCE_NAMES = re.compile(r"^(licen[cs]e|copying|notice)", re.IGNORECASE)

HEAD = """# Third-party notices

Sijil itself is under the MIT licence (`LICENSE`). `Sijil.exe` and
`SijilMCP.exe` also carry the software below, each under its own licence,
reproduced here as each package ships it. This file is made by
`tools/notices.py`.

**pystray** is under the GNU Lesser General Public License v3. Sijil uses it
unmodified, as a library. Its source is at https://github.com/moses-palmer/pystray,
and you may replace it with a version of your own: Sijil's whole source is in
this repository, and `build.bat` builds the executables from it (change the
version in `pyproject.toml`, or point `uv` at your copy, and build).

The executables are built with **PyInstaller**, whose bootloader is under the
GPL with an exception that allows distributing it with any program, and carry
**Python** itself, under the Python Software Foundation License
(https://docs.python.org/3/license.html). The window is Microsoft Edge
**WebView2**, which is part of Windows and not shipped with Sijil.

"""


def python_packages() -> list[str]:
    out = subprocess.run(
        ["uv", "export", "--no-dev", "--no-hashes", "--no-emit-project", "--format", "requirements-txt"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout
    names = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        names.append(re.split(r"[=<>;\s\[]", line, maxsplit=1)[0])
    return sorted(set(names), key=str.lower)


def licence_of(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or []
                   if c.startswith("License ::")]
    short = (meta.get("License") or "").strip()
    if short and "\n" not in short and len(short) < 80:
        return short
    return ", ".join(classifiers) or "see the text below"


def python_texts(dist: metadata.Distribution) -> list[str]:
    texts = []
    for f in dist.files or []:
        if LICENCE_NAMES.match(Path(str(f)).name) and "dist-info" in str(f).lower() or \
                (LICENCE_NAMES.match(Path(str(f)).name) and str(f).startswith(("licenses", "LICENSES"))):
            try:
                texts.append(Path(dist.locate_file(f)).read_text(encoding="utf-8", errors="replace").strip())
            except OSError:
                pass
    return texts


def js_packages() -> list[Path]:
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    found = []
    for key, info in lock.get("packages", {}).items():
        if not key.startswith("node_modules/") or "node_modules/" in key[len("node_modules/"):]:
            continue
        name = key[len("node_modules/"):]
        if not info.get("dev") or name in JS_RUNTIME_EXTRA:
            found.append(ROOT / "frontend" / key)
    return sorted(found, key=lambda p: str(p).lower())


def js_texts(folder: Path) -> list[str]:
    return [p.read_text(encoding="utf-8", errors="replace").strip()
            for p in sorted(folder.iterdir()) if p.is_file() and LICENCE_NAMES.match(p.name)]


def fence(text: str) -> str:
    return "```text\n" + text.replace("```", "'''") + "\n```\n"


def main() -> int:
    parts = [HEAD, "## Python packages\n\n"]
    for name in python_packages():
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # a package for another platform
        parts.append(f"### {dist.metadata['Name']} {dist.version} - {licence_of(dist)}\n\n")
        texts = python_texts(dist)
        parts.extend(fence(t) for t in texts) if texts else parts.append(
            f"Licence: {licence_of(dist)}. Source: {dist.metadata.get('Home-page') or dist.metadata.get('Project-URL', '')}\n")
        parts.append("\n")
    parts.append("## JavaScript packages (in the frontend bundle)\n\n")
    js = js_packages()
    if not js or not js[0].exists():
        print("frontend/node_modules is missing: run `npm ci` in frontend first", file=sys.stderr)
        return 1
    for folder in js:
        pkg = json.loads((folder / "package.json").read_text(encoding="utf-8"))
        parts.append(f"### {pkg['name']} {pkg.get('version', '')} - {pkg.get('license', 'see below')}\n\n")
        texts = js_texts(folder)
        parts.extend(fence(t) for t in texts) if texts else parts.append(f"Licence: {pkg.get('license')}.\n")
        parts.append("\n")
    OUT.write_text("".join(parts).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {len(js)} JavaScript packages, written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
