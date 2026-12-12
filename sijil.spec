# PyInstaller spec for a one-file Sijil.exe.
#
#     uv run --with pyinstaller pyinstaller sijil.spec --noconfirm
#
# or just run build.bat. The window icon is set at runtime by __main__.py; the
# `icon=` below is the one Explorer shows on the executable itself.

from pathlib import Path

block_cipher = None
ROOT = Path(SPECPATH)

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=[],
    # The frontend is loaded from disk at runtime, so it has to ride along.
    datas=[(str(ROOT / "sijil" / "web"), "sijil/web")],
    # uvicorn resolves its protocol implementations by name, so PyInstaller's
    # import graph never sees them.
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        # pystray picks its backend by platform at import time (3.10, the tray).
        "pystray._win32",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "numpy"],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Sijil",
    debug=False,
    strip=False,
    upx=False,
    # No console window: this is a desktop app, and a stray terminal behind the
    # window is the giveaway that it is a script in a costume.
    console=False,
    icon=str(ROOT / "sijil" / "web" / "icon.ico"),
)

# SijilMCP.exe (3.11): the MCP server Claude Code starts for a session. A
# console program - its whole conversation is stdin and stdout, which a
# windowed exe does not have - and the standard library only, so the bundle
# is small and starts in a moment: Claude Code starts one per session. It
# must sit beside Sijil.exe; Settings › Claude sessions › Connect points
# Claude Code at it.
mcp = Analysis(
    ["sijil_mcp.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "numpy", "fastapi", "starlette", "uvicorn",
              "pydantic", "webview", "PIL", "pystray", "clr", "pythonnet"],
    cipher=block_cipher,
)
mcp_pyz = PYZ(mcp.pure, mcp.zipped_data, cipher=block_cipher)

mcp_exe = EXE(
    mcp_pyz,
    mcp.scripts,
    mcp.binaries,
    mcp.datas,
    [],
    name="SijilMCP",
    debug=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(ROOT / "sijil" / "web" / "icon.ico"),
)
