# Sijil

**Claude Code deletes your sessions after 30 days. Sijil keeps them, searchable,
and manages your Claude projects.**

![Sijil: a project's sessions, a search across everything, a note](assets/sijil.gif)

*Sijil* (سِجِلّ, say "si-JILL") is Arabic for a register: the book where things
are written down so they can be looked up later.

A desktop notebook for Claude Code on Windows. Sijil reads the logs Claude Code
writes to `~/.claude` and files every turn (your prompt, the answer, the
commands it ran, the agents it launched) under its project, so the record
fills itself and outlives the cleanup. Next to it you keep what is yours:
notes, todos, commands worth running again, pictures.

It looks after the projects too: move one, or clean it up, together with its
Claude data; see its token use and what every session loads before the first
word; change Claude Code's settings and check its setup for faults. And over
MCP, Claude can search the notebook itself.

It runs on your machine: one SQLite file you own, no account, no cloud.
Windows 10 and 11.

## Install

1. Download `Sijil-<version>-windows.zip` from [Releases](../../releases).
2. Unpack it anywhere and run `Sijil.exe`. Keep `SijilMCP.exe` beside it.
3. The exe is not signed yet, so Windows SmartScreen may ask the first time:
   *More info* › *Run anyway*.
4. Sijil's window talks to a small server it runs on `127.0.0.1`. If a
   firewall, antivirus or VPN blocks that, Sijil says it could not start:
   allow `Sijil.exe` there and start it again.

Sijil updates itself: when a newer version is out, *Tools › New version of Sijil*
has an *Update now* button. It checks the download, copies your notebook, and
opens again as the new version; if that one does not start, the old one comes
back with your notebook as it was.

The first launch finds the projects you have used Claude Code in and files
their sessions. Claude Code does not need to be running, and Sijil only reads
its files.

**From source** (needs [uv](https://docs.astral.sh/uv/) and Node.js):

```bat
run.bat                              :: creates .venv, builds the frontend, starts Sijil
build.bat                            :: dist\Sijil.exe, and dist\SijilMCP.exe beside it
```

## What it does

The notebook is split by **who wrote it**.

| Tab | Written by | What it holds |
|---|---|---|
| **Sessions** | Claude | every turn, newest first, by session: prompt, answer, commands with their output, agents with their reports. Never edited; copy any of it into a note or a todo |
| **Docs** | the project | its own markdown as a tree and, behind a switch, the memory Claude keeps about it. Read off disk, stored nowhere |
| **Notes** | you | text or Markdown in folders, in a real editor: find and replace, line numbers, word completion |
| **Todos** | you | several lines each, linked to the notes and answers that explain them |
| **Commands** | you | a command line or a file, with the folder it runs in; *Run* opens a terminal |
| **Media** | you | screenshots and pictures: pasted, dropped, or shown to Claude in a prompt |
| **Scratchpad** | Claude, as files | what each session left in its scratchpad, to read and keep before Windows clears it |
| **claude-mem** | the claude-mem plugin | its summaries and observations, if you use it |

Each project has these tabs, and any of them can be hidden, everywhere or for
one project. **General** holds what belongs to no project. A project can have
a window of its own.

Around them:

- **One search box** (`Ctrl`+`K`): any project or command, and the sessions,
  notes, todos, pictures, docs and memory of every project at once, in English
  and Arabic, with `"phrases"` and `-exclusions`.
- **Home** (`D`): what needs you across every project - a Claude session
  waiting on a question, the sessions running, where you left off in each
  project (its last question, open todos, files not committed, and *Resume*),
  and your todos, with reminders. If you want it, it opens with what you did the
  day before. *Activity* beside it has the charts; each project has its own
  numbers in its first tab.
- **Give it to Claude**: a todo's *Give to Claude* starts a Claude Code session in
  the background, and its answer comes back under the todo ([below](#give-a-todo-to-claude)).
- **Token use** (*Tokens*, beside *Activity*): how many tokens Claude used, by
  day, model, project and session, and what the same work would cost on
  Anthropic's API; what every session loads before the first word - each
  `CLAUDE.md`, memory, skills, agents, MCP servers, hooks - and what would make
  it lighter, in plain words. Each answer counts once, also in a conversation
  that was copied or forked.
- **Live**: new turns arrive every 30 seconds without moving what you read,
  and a notification says when a session waits for you, a long turn finishes,
  or a reminder is due.
- **Claude Code's settings** (Settings › Claude Code): model, context size,
  MCP servers, plugins, skills and agents, for every project or for one, each
  explained in plain words. They follow the files, so what `/mcp` changes in a
  session shows here too.
- **Claude projects** (Tools): move a project's folder and its conversations,
  memory and settings go with it, or point them at a folder you moved yourself;
  copy what Claude knows to another folder; and clean up after the folders that
  are gone, one at a time, seeing what is kept before you choose what to delete.
- **Health check** (Tools): what is wrong in Claude Code's setup - settings it
  cannot read, MCP servers that cannot start, memory it does not read.
- **Claude can use it too.** Over MCP a session can search and read your
  notes, todos and past sessions, and add its own ([below](#claude-using-sijil-mcp)).
- **AI on request**, off until you switch it on: titles, todos from a
  text, questions about an answer, a few sentences over your last day. Asked of your own Claude Code or of a
  local model through Ollama.

## Give a todo to Claude

![A todo with Claude's answer under it](assets/screenshots/todos-light.png)

*Give to Claude* on a todo shows the words that will be sent, with the notes,
answers and pictures it links to, and two choices. A todo in General asks which
project to work in.

- **Look only**: Claude reads the project and answers. It has no tool that
  could change a file.
- **Change files in a copy**: in a git project, Claude works in a worktree of its
  own, from your last commit. The todo lists what it changed there; your files stay as they are, and
  Sijil never merges, commits or pushes. A command that needs your leave waits
  for it, and the todo says so.

It runs as a background session of your own Claude Code (`claude --bg`), on your
subscription, and goes on while Sijil is closed. Then tick the todo, write one
more message, open the same session in a terminal, keep the answer as a note, or
throw it away.

## Screenshots

| | |
|---|---|
| ![Sessions](assets/screenshots/sessions-light.png) | ![Search](assets/screenshots/search-light.png) |
| **Sessions**: every turn of a project, with the commands Claude ran | **Search**: a project, a command, or words from anything |
| ![Notes](assets/screenshots/notes-light.png) | ![Home](assets/screenshots/home-light.png) |
| **Notes**: text or Markdown, in a real editor | **Home**: what needs you, what runs, where you left off |
| ![Token use](assets/screenshots/tokens-light.png) | ![What a project's sessions load](assets/screenshots/tokens-project-light.png) |
| **Token use**: how much, on what, and what would make it lighter | **One project**: what every session loads before the first word |
| ![Claude Code's settings](assets/screenshots/claude-settings-light.png) | ![Clean up](assets/screenshots/cleanup-light.png) |
| **Claude Code's settings**, each in plain words | **Clean up** folders that are gone, one part at a time |

In the dark theme: [Sessions](assets/screenshots/sessions-dark.png) ·
[Search](assets/screenshots/search-dark.png) · [Todos](assets/screenshots/todos-dark.png) · [Notes](assets/screenshots/notes-dark.png) ·
[Home](assets/screenshots/home-dark.png) ·
[Token use](assets/screenshots/tokens-dark.png) ·
[One project](assets/screenshots/tokens-project-dark.png) ·
[Claude Code's settings](assets/screenshots/claude-settings-dark.png) ·
[Clean up](assets/screenshots/cleanup-dark.png). The pictures come from a made-up
notebook (`tools/demo_notebook.py`).

## Your data

Everything is in **`%APPDATA%\Sijil`**:

| | |
|---|---|
| `sijil.db` | the notebook, and the token counts, which outlive the logs they come from |
| `sijil-steps.db` | the commands Claude ran and their output; Settings › Backups can empty it |
| `media\`, `scratchpad\` | pictures, and the scratchpad files you kept |
| `backups\` | a snapshot of the notebook at every launch, ten kept |

Put a `sijil.db` beside `Sijil.exe` and it keeps everything in that folder
instead (portable). *Export* writes a project out as plain files.

**What leaves your machine:** nothing, unless you switch AI on or give a todo to
Claude. Then the text you ask about, or the words the sheet shows you, go to your
own Claude Code, or to the Ollama you point it at; a given todo's session reads
the project as any Claude Code session does.
There is no telemetry. If you say yes when it asks, Sijil looks once a day on
GitHub for the number of its newest version, and *Update now* downloads it from
there; GitHub sees your IP address, and nothing about you or your notebook.

**What Sijil writes outside its folder:** the session logs are only read.
Claude Code's settings change when you change one in Settings, one value at a
time with a copy of the file kept first. A todo that may change files gets its
copy of the project in `.claude\worktrees`, and *Throw away* removes it. Clean up deletes what you tick, after
asking. Move or copy shows what it will do first, does it when you confirm, and
keeps every file as it was beside the notebook.

## Claude using Sijil (MCP)

**SijilMCP** is an MCP server Claude Code starts with each session. Through it
a session can:

- **search** the project's notes, todos and past sessions, and **read** any of
  them in full;
- list the **latest sessions**, the **notes** and the **todos**;
- read **any project's docs** and its **Claude memory** ("look at how we did
  this in the other project");
- **write a note** and edit the ones it wrote, **add a todo**, **finish a todo**.

The project is the folder the session runs in. What Claude writes is marked as
Claude's, and it can never change a note of yours. Each tool has a switch, and
every call is in a log you can read.

**To set it up:** Settings › Sijil MCP › *Connect*, then start a new
Claude Code session; `/mcp` lists it as `sijil`. Connect runs this, which you
can also run yourself:

```bat
claude mcp add --scope user sijil -- "<folder of Sijil.exe>\SijilMCP.exe" --data "%APPDATA%\Sijil"
```

Sijil has to be open, or in the tray (*Keep Sijil running*, Settings ›
General): SijilMCP never opens the notebook itself, it asks the running Sijil.

## Keyboard

| Key | |
|---|---|
| `Ctrl` `K` | a project, a command, or words from anything in Sijil |
| `Ctrl` `Shift` `F` | the same box, for what is written only |
| `/` or `Ctrl` `F` | search this tab; `Enter` and `F3` step through the matches |
| `1` – `9`, `Ctrl` `Tab` | the tabs, as they stand in the bar |
| `Ctrl` `V` | capture what you copied, from anywhere |
| `N` | a new note (on Todos, a todo) |
| `E` | edit the open note; `Esc` to read it again |
| `↑` `↓` `←` `→` | walk the list on Notes, Docs and Scratchpad |
| `R` | read this project's new sessions now |
| `D` | Home; in a project, its own numbers |
| `Ctrl` `Shift` `N` | this project in a window of its own |
| `Ctrl` `B` | fold the sidebar |

## Built with

Python (FastAPI, pywebview) over SQLite, and a Svelte 5 + TypeScript frontend,
in a native WebView2 window.

```bat
uv run python main.py --no-window    :: server only: open the printed URL in a browser
uv run python main.py --debug        :: the window, with devtools
cd frontend && npm run build         :: after a change to the frontend
```

Set `SIJIL_DATA_DIR` to a throwaway folder before trying a change, so your own
notebook is never the test. [CONTRIBUTING.md](CONTRIBUTING.md) has the rest:
how the code fits together, the tests, and what a change should check.

## Licence

MIT - see [LICENSE](LICENSE). The libraries Sijil bundles keep their own
licences: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Sijil is an independent project, not made or endorsed by Anthropic. Claude and
Claude Code are Anthropic's.
