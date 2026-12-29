# Contributing to Sijil

Thanks for looking. Sijil is a small Windows desktop app: a FastAPI server and
a Svelte 5 frontend over one SQLite file, shown in a WebView2 window by
pywebview. Bug reports, fixes and small features are welcome; for anything
large, open an issue first so we can agree on the shape before you build it.

## Set up

You need Windows 10 or 11, [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```bat
run.bat                              :: creates .venv, builds the frontend, starts Sijil
```

**Never try a change on your own notebook.** Point Sijil at a throwaway folder
first. It must be a real path: an empty `SIJIL_DATA_DIR` counts as unset and
falls through to your real notebook in `%APPDATA%\Sijil`.

```powershell
$env:SIJIL_DATA_DIR = "C:\Temp\sijil-dev"
$env:CLAUDE_CONFIG_DIR = "C:\Temp\sijil-dev-claude"   # when trying anything that writes Claude Code's files
.venv\Scripts\python.exe main.py --no-window --port 8781   # server only; open the printed URL
```

`uv run python tools/demo_notebook.py C:\Temp\sijil-demo` builds a made-up
notebook with projects, sessions, notes and pictures to try things on (it
prints the command that starts Sijil over it).

Frontend work:

```bat
cd frontend
npm ci
npm run build                        :: -> sijil\web\dist, which the server serves
npx vite --port 5180                 :: or a dev server with hot reload, /api proxied to :8781
                                     ::   open http://localhost:5180/app/
```

The window (and `run.bat`) serves the **build**: after changing `frontend/`,
run `npm run build` or you will not see it. A change to the server needs a
restart; F5 does not reload the window.

## Checks

These run on every pull request (`.github/workflows/ci.yml`), and should pass
before you open one:

```bat
uv run pytest                                         :: the tests, on throwaway folders
uvx ruff check sijil main.py tools tests --select F,E9
cd frontend && npx svelte-check --tsconfig ./tsconfig.app.json
```

The tests never touch your notebook or your `~/.claude`: `tests/conftest.py`
points every data folder at a temporary one and refuses to run otherwise. Keep
it that way in new tests. For a change on screen, also look at it in both the
light and the dark theme.

## How it fits together

| Where | What |
|---|---|
| `main.py`, `sijil/__main__.py` | the desktop shell: windows, taskbar identity, the tray, the server thread on a free port |
| `sijil/server.py` | the HTTP routes |
| `sijil/db.py` | the schema and **every** query |
| `sijil/legacy.py` | one-time upgrades of older notebooks, run when a notebook opens |
| `sijil/sessions.py` | reading Claude Code's session logs into turns; only ever reads |
| `sijil/memory.py` | a project's docs and Claude's memory, read from disk, stored nowhere |
| `sijil/claudeconf.py`, `jsonedit.py` | Claude Code's settings files: what Sijil may change, one value at a time |
| `sijil/cleanup.py` | what is still kept about a folder that is gone, deleted part by part |
| `sijil/tokens.py` | what each session used, each answer counted once, its price, and what loads at every start |
| `sijil/mcpserver.py`, `mcptools.py`, `mcpapi.py` | SijilMCP, the MCP server a Claude Code session starts, and the routes it calls |
| `sijil/changelog.py` | the release notes behind *What's new* |
| `frontend/src/lib/` | the core store (`app.svelte.ts`), the registry, rendering, the API client |
| `frontend/src/screens/<screen>/` | one folder per tab or sheet; each registers itself |

The notebook is split by **who wrote the text**. Sessions are Claude's and are
never edited (tag, move, delete; copy into a note to change one). Notes, todos
and commands are the user's. What a Claude Code session writes through SijilMCP
is marked as Claude's, and it can never change a note the user wrote. Keep that
line where it is.

### Backend rules

- Every route is a plain `def`, never `async def`: they all end in blocking
  SQLite calls, and a plain route runs in the threadpool.
- `db.py` owns every query. Other modules borrow its connection; two writers
  on one SQLite file is how you get `database is locked`.
- A new table or index goes in `_SCHEMA` as `CREATE ... IF NOT EXISTS`. A
  change to an existing table needs an idempotent step in `Database._open`
  (and a test in `tests/` that opens an older notebook twice).
- A new setting needs a default of the right type in `config.DEFAULTS`:
  settings are coerced to their default's type.
- Error messages are for the user, in plain words: the frontend shows
  `detail` as it is.
- Claude Code's own files are read, and changed only through `jsonedit`
  (one value replaced and checked, never load-and-dump), and only for a
  setting listed in `claudeconf.CATALOGUE`. Nothing secret from them may reach
  the notebook: everything passes through `claudeconf.clean()`.
- Anything Sijil starts (a terminal, Claude Code, a file) is started inside
  `children.plain()`, so it does not inherit the frozen exe's environment.
- SijilMCP uses the standard library only (it starts with every Claude Code
  session and must start fast). A new tool goes in both `mcptools.py` and
  `mcpapi.py`; `mcpapi.register` checks they match.

### Frontend rules

A screen never edits the shell. From its own `screens/<name>/index.ts` it
registers what it adds (`registerTab`, `registerKind`, `registerSheet`,
`registerView`, `registerTool`, `registerSlot` in `lib/registry.ts`), and it calls other screens
only through actions: `app.provide('name', fn)` in one, `app.act('name', ...)`
in another. `screens/index.ts` imports each screen once.

- Svelte 5 runes only. Stores are classes in a `*.svelte.ts` file, exported as
  one instance.
- **Never name a store after a component in its folder.** `notes.svelte.ts`
  imported as `./notes.svelte` *is* `Notes.svelte` on Windows. Call stores
  `store.svelte.ts`.
- A Set or Map in state is a `SvelteSet` / `SvelteMap`, or reassigned.
- Never put a CodeMirror view or another large foreign object in `$state`.
- Bind a boolean attribute to a real boolean: `disabled={!!x}`.
- `{@html}` only for HTML that is ours (`renderBody`, `icon`, `markHtml` escape
  their input).
- Read settings with `app.setting(key)` (a project's override, else the global
  value) and write with `app.setSetting` / `app.setHere`.
- Colours are roles (`bg-surface-0..4`, `text-ink-1..4`, `border-line`,
  `accent`), never fixed values. Floating surfaces (menus, sheets, the toast)
  are opaque; only a modal scrim is translucent.
- Icons come from `ICONS` in `lib/icons.ts`, drawn with `<Icon name="..." />`.

`node tools\v3shot.mjs <url> steps.js out.png` drives the frontend headless
and takes a screenshot (set `SIJIL_PLAYWRIGHT` to a `playwright-core` folder
and, if needed, `SIJIL_CHROME` to a Chromium); `tools\window_harness.py`
runs the real window off-screen with a DevTools port for `tools\cdp.py`.

## Style

- Comments say *why*, not what; keep to the density of the files around them.
- Stored text uses `\n` line endings.
- Plain words in anything the user reads, in both the UI and messages.
- Fewer buttons is a goal of its own: before adding a control or a setting,
  ask whether it can be the default, or an item in a menu that is already there.

## Releases

Bump the version in `sijil/__init__.py` and `pyproject.toml`, add an entry at
the top of `changelog.RELEASES` (it becomes *What's new* and the release notes),
run `uv run python tools/notices.py` if a dependency changed, then `build.bat`.
`tools/release.py` turns the entry into release notes and a zip.

## Licence

By contributing you agree that your contribution is under the MIT licence of
this project.
