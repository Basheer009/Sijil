"""The local FastAPI backend the webview talks to.

Runs on 127.0.0.1 on an ephemeral port. Every route is a plain `def`, not
`async def`, on purpose: they all end in blocking SQLite calls, and FastAPI
runs a sync route in its worker threadpool, so a slow session sync cannot
freeze the event loop and with it the whole UI.
"""

from __future__ import annotations

import contextlib
import contextvars
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import ai, arabic, changelog, claudemem, clipboard, media, memory, scratchpad, sessions, textfile
from . import children, claudeapi, claudecli, commands, mcpapi
from .config import COLOR_ORDER, COLORS, COMMAND_HIDE_GROUPS, DIST_DIR, EXPORT_DIR, RANGES, ensure_dirs, range_cutoff
from .db import Database, clean_text, first_line, hide_entries, slugify, words_hidden

# The frontend must never be cached. `no-cache` is not enough here: WebView2
# keeps its own HTTP cache in a profile directory that outlives the process,
# and it served a stale `index.html` on a reload *and* on a restart - which
# looks exactly like a code change silently not working.
_NO_STORE = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
             "Pragma": "no-cache", "Expires": "0"}


class RevalidatingStatic(StaticFiles):
    """Serve the frontend with caching turned off entirely."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers.update(_NO_STORE)
        # An ETag or Last-Modified is enough for the webview to answer from its
        # own store without asking. MutableHeaders has no `pop`, and deleting a
        # header that is not there raises.
        for header in ("etag", "last-modified"):
            if header in response.headers:
                del response.headers[header]
        return response


# Which window sent the request being handled. Every window is the same page on
# the same server, so a file dialog has to be told whose it is - or it opens
# over the main window, or over nothing once the main window is closed.
CURRENT_WINDOW: contextvars.ContextVar[str] = contextvars.ContextVar("sijil_window", default="")


class _WindowTag:
    """Read the page's `X-Sijil-Window` header into `CURRENT_WINDOW`.

    Plain ASGI rather than `BaseHTTPMiddleware`, so the value is set in the
    context the route itself runs in - a sync route's threadpool copies it.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        key = next((v.decode("latin-1") for k, v in scope.get("headers", [])
                    if k == b"x-sijil-window"), "")
        token = CURRENT_WINDOW.set(key)
        try:
            await self.app(scope, receive, send)
        finally:
            CURRENT_WINDOW.reset(token)


def _owner(value: Any) -> Optional[int]:
    """A project id from a query or body; 0, '' and None all mean General."""
    try:
        return int(value) or None
    except (TypeError, ValueError):
        return None


# What the file dialogs offer when the user opens or saves text.
_TEXT_TYPES = ("Text files (*.txt;*.log;*.md;*.markdown)", "All files (*.*)")
_IMAGE_TYPES = ("Images (*.png;*.jpg;*.jpeg;*.gif;*.webp;*.bmp)", "All files (*.*)")
_RUN_TYPES = ("Scripts and programs (*.bat;*.cmd;*.ps1;*.sh;*.exe)", "All files (*.*)")
# Pictures are served by row id, and a restore can hand an id to a different
# picture - so the webview asks every time, and the file's ETag lets it keep
# its copy when nothing changed.
_REVALIDATE = {"Cache-Control": "no-cache"}


# Auto-keep copies what is new without asking; past this, it waits to be asked.
_AUTO_KEEP_MAX = 50 * 1024 * 1024


def create_app(
    open_folder_dialog: Optional[Callable[[], Optional[str]]] = None,
    save_file_dialog: Optional[Callable[..., Optional[str]]] = None,
    open_file_dialog: Optional[Callable[..., Optional[list[str]]]] = None,
    open_window: Optional[Callable[[Optional[int], str, dict[str, str]], bool]] = None,
    open_places: Optional[Callable[[], list[int]]] = None,
    close_place: Optional[Callable[[int], bool]] = None,
    paint_title_bars: Optional[Callable[[str], None]] = None,
    menu_pick: Optional[Callable[[Optional[int]], bool]] = None,
    wake: Optional[Callable[[str], Optional[bool]]] = None,
    on_settings: Optional[Callable[[dict[str, Any]], None]] = None,
    instance_token: Optional[Callable[[], str]] = None,
    told: Optional[Callable[[dict[str, Any]], None]] = None,
) -> FastAPI:
    ensure_dirs()
    db = Database()
    # The desktop shell follows a few settings itself (`keep_running`): it
    # hears them now and after every change.
    if on_settings:
        on_settings(db.settings())
    # Before anything can file a picture: a file written a moment ago by a sync
    # that has not inserted its row yet must never look unreferenced.
    try:
        media.prune(db.media_shas())
    except OSError:
        pass

    # How far the running session sync has got, for the launch screen. Written
    # by the sync's thread, read by another request's - plain assignments of
    # a fresh dict, so a reader never sees half an update.
    sync_state: dict[str, Any] = {"progress": {"running": False}}

    # Project id -> how many syncs have filed something there since the launch
    # (3.16). A window keeps the number it has on screen and loads its list
    # again when it moves - whichever window the sync ran in.
    filed: dict[int, int] = {}

    def note_filed(result: dict[str, Any]) -> None:
        places = {int(w["project_id"]) for w in result.get("workspaces") or []}
        for pid in places:
            filed[pid] = filed.get(pid, 0) + 1
        if places and told:
            told({"kind": "sync"})

    # The launch snapshot runs beside the first frame rather than before it.
    # A migration has just written its own `pre-v2` snapshot, so there is no
    # point taking a second copy of the same moment.
    fresh_migration = bool(db.migrated)

    def launch_backup() -> None:
        settings = db.settings()
        if settings["backup_on_launch"] and not fresh_migration:
            try:
                db.backup("launch")
                db.prune_backups(int(settings["backups_keep"]), "launch")
            except Exception:  # noqa: BLE001 - a failed snapshot must not stop the app
                pass
    threading.Thread(target=launch_backup, name="sijil-backup", daemon=True).start()

    app = FastAPI(title="Sijil", docs_url=None, redoc_url=None)
    app.add_middleware(_WindowTag)
    # The frontend: built by Vite (`frontend/`) into web/dist.
    app.mount("/app", RevalidatingStatic(directory=str(DIST_DIR), check_dir=False), name="app")

    def themed(page_path: Path) -> Response:
        """A page, already in the user's theme: the launch screen is drawn
        before any script runs, and would flash dark on a light notebook."""
        page = page_path.read_text(encoding="utf-8")
        if db.settings()["theme"] != "dark":
            page = page.replace('<html lang="en" class="dark">', '<html lang="en" class="light">', 1)
        return Response(page, media_type="text/html; charset=utf-8", headers=_NO_STORE)

    # ── shell ───────────────────────────────────────────────────────────────
    @app.get("/")
    def index() -> Response:
        built = DIST_DIR / "index.html"
        if not built.is_file():
            raise HTTPException(503, "The frontend is not built. Run `npm run build` in frontend\\.")
        return themed(built)

    @app.get("/api/bootstrap")
    def bootstrap() -> dict[str, Any]:
        """Everything the UI needs to draw its first frame, in one round trip."""
        settings = db.settings()
        # Handed out once: the welcome describes a conversion that happened,
        # and a reload must not announce it again.
        migrated, db.migrated = db.migrated, {}
        shelved, db.shelved = db.shelved, {}
        merged, db.merged = db.merged, {}
        stats = db.stats()
        # The setting arrived in 2.1, so a notebook without it that was not
        # converted just now has already been running 2.0 - its news is 2.1 on.
        news = changelog.unseen(settings["last_seen_version"] or ("" if migrated else "2.0.0"))
        if not settings["last_seen_version"] and not (stats["responses"] or stats["notes"]
                                                      or stats["library"]):
            # A brand-new notebook has nothing that changed. It starts on the
            # current version and hears about the next one.
            settings = db.set_settings({"last_seen_version": changelog.current()})
            news = []
        return {
            "version": changelog.current(),
            "releases": changelog.RELEASES,
            "news": [r["version"] for r in news],
            "shelved": shelved,
            # Set once, on the launch that folded scratch into notes (2.5).
            "merged": merged,
            "library": db.library(),
            "settings": settings,
            "projects": db.projects(order=settings["project_order"]),
            "project_groups": db.project_groups(),
            "general": db.summary(None),
            "tags": db.tags(),
            "stats": stats,
            "colors": COLORS,
            "color_order": COLOR_ORDER,
            "command_hide_groups": COMMAND_HIDE_GROUPS,
            "ranges": RANGES,
            "todos": db.todo_counts(),
            # Whether there is a claude-mem database: its tab needs one.
            "claude_mem": claudemem.available(),
            # Set once, on the launch that converted a v1 notebook, so the UI
            # can say what happened to the user's lists.
            "migrated": migrated,
        }

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        """For a window coming back into focus: another window may have
        changed the theme or a pane while this one was in the background."""
        return db.settings()

    @app.patch("/api/settings")
    def patch_settings(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        settings = db.set_settings(payload)
        if "theme" in payload and paint_title_bars:
            paint_title_bars(settings["theme"])
        if "mcp_tools_off" in payload:
            mcpapi.sync_off(db)
        if on_settings:
            on_settings(settings)
        return settings

    @app.post("/api/instance/show")
    def instance_show(request: Request) -> dict[str, Any]:
        """A second launch of Sijil asking this one to show its window
        (`instance.py`). `shown` false means "not yet": it asks again."""
        if wake is None:
            raise HTTPException(404, "This Sijil has no window to show.")
        shown = wake(request.headers.get("x-sijil-instance", ""))
        if shown is None:
            raise HTTPException(403, "That is not this Sijil's token.")
        return {"shown": bool(shown)}

    @app.post("/api/titlebar")
    def titlebar() -> dict[str, Any]:
        """A page that has just loaded asks for its title bar to match it -
        pywebview paints a new window from the Windows theme, not ours."""
        if paint_title_bars:
            paint_title_bars(db.settings()["theme"])
        return {"ok": True}

    @app.post("/api/menu/pick")
    def pick_menu_item(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """The page drew WebView2's right-click menu; this is the item the
        user chose (`id`), or `null` when it closed with nothing chosen."""
        command = payload.get("id")
        command = int(command) if isinstance(command, (int, float)) else None
        return {"ok": bool(menu_pick and menu_pick(command))}

    # ── windows ─────────────────────────────────────────────────────────────
    @app.get("/api/windows")
    def list_windows() -> dict[str, Any]:
        """The places (project ids, 0 for General) that have a window of
        their own. The main window sends clicks on them to that window."""
        return {"places": open_places() if open_places else []}

    @app.post("/api/windows/close")
    def close_window(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Close a place's own window - "bring it back to the main window"."""
        project_id = _owner(payload.get("project_id")) or 0
        return {"closed": bool(close_place and close_place(project_id))}

    @app.post("/api/windows")
    def new_window(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A place in a window of its own - a project, General (0), or the main
        window (`project_id: null`). The same server and database behind every
        window, so two projects can be open side by side.

        `open` ("note:12:3") and `q` ride along: the window opens on that item.
        `opened: false` means there is no window to make (a browser, or
        `--no-window`), and the page opens a tab instead.
        """
        if open_window is None:
            return {"opened": False}
        raw = payload.get("project_id")
        project_id = None if raw is None else (_owner(raw) or 0)
        name = window_title(project_id)
        if name is None:
            raise HTTPException(404, "No such project.")
        extra = {k: str(payload[k]) for k in ("open", "q", "tab") if payload.get(k)}
        return {"opened": bool(open_window(project_id, name, extra))}

    def window_title(project_id: Optional[int]) -> Optional[str]:
        """A window's title: the main window, General (0) or a project -
        None for a project that is not there any more."""
        if project_id is None:
            return "Sijil"
        if project_id == 0:
            return "General · Sijil"
        project = db.project(project_id)
        return f"{project['name']} · Sijil" if project else None

    # The desktop shell reopens last run's windows (3.12) and names them here.
    app.state.window_title = window_title

    @app.get("/api/stats")
    def stats() -> dict[str, Any]:
        return db.stats()

    # ── projects ────────────────────────────────────────────────────────────
    @app.get("/api/projects")
    def projects(archived: bool = False, order: str = "") -> list[dict[str, Any]]:
        return db.projects(include_archived=archived,
                           order=order or db.settings()["project_order"])

    @app.post("/api/projects")
    def create_project(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        name = (payload.get("name") or "").strip()
        if not name:
            raise HTTPException(400, "A project needs a name.")
        return db.create_project(name, color=payload.get("color", ""),
                                 description=payload.get("description", ""))

    @app.patch("/api/projects/{project_id}")
    def patch_project(project_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        project = db.update_project(project_id, **payload)
        if not project:
            raise HTTPException(404, "No such project.")
        return project

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: int) -> dict[str, Any]:
        db.delete_project(project_id)
        return {"ok": True}

    @app.post("/api/projects/reorder")
    def reorder_projects(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        db.reorder_projects([int(i) for i in payload.get("ids", [])])
        return {"ok": True}

    # Groups of projects in the rail (3.8).
    @app.get("/api/project-groups")
    def project_groups() -> list[dict[str, Any]]:
        return db.project_groups()

    @app.post("/api/project-groups")
    def create_project_group(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return db.create_project_group(str(payload.get("name") or ""),
                                           [int(i) for i in payload.get("project_ids") or []])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.patch("/api/project-groups/{group_id}")
    def rename_project_group(group_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            group = db.rename_project_group(group_id, str(payload.get("name") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not group:
            raise HTTPException(404, "That group is gone.")
        return group

    @app.delete("/api/project-groups/{group_id}")
    def delete_project_group(group_id: int) -> dict[str, Any]:
        return {"ok": True, "moved": db.delete_project_group(group_id)}

    @app.post("/api/project-groups/reorder")
    def reorder_project_groups(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        db.reorder_project_groups([int(i) for i in payload.get("ids", [])])
        return {"ok": True}

    @app.get("/api/overview")
    def overview(project_id: int = 0) -> dict[str, Any]:
        """A project's header: counts per tab, folders, and the Claude folders
        that feed it. `project_id=0` is General."""
        owner = _owner(project_id)
        project = db.project(owner) if owner else None
        if owner and not project:
            raise HTTPException(404, "No such project.")
        return {
            "project": project,
            "summary": db.summary(owner),
            "folders": db.folders(owner),
            "workspaces": [
                {"cwd": row["cwd"], "label": row["label"] or row["folder"],
                 "last_sync": row["last_sync"], "exists": Path(row["cwd"]).is_dir()}
                for row in db.session_links().values()
                if owner and row["project_id"] == owner and row["linked"]
            ],
            "filed": filed.get(owner or 0, 0),
        }

    def place_cwds(project_id: int) -> list[str]:
        return [row["cwd"] for row in db.session_links().values()
                if project_id and row["project_id"] == project_id and row["linked"] and row["cwd"]]

    @app.get("/api/places/{project_id}/files")
    def place_files(project_id: int, q: str = "") -> dict[str, Any]:
        """A project's own docs and Claude's memory of it, for its two tabs.
        `project_id=0` is General: the global CLAUDE.md and shared memory."""
        cwds = place_cwds(project_id)
        if project_id and not cwds:
            return {"docs": [], "memory": [], "workspaces": [], "linked": False}
        found = memory.place_files(cwds)
        if q.strip():
            found = {k: memory.grep_files(v, q) for k, v in found.items()}
        return {**found, "workspaces": cwds, "linked": True}

    # ── responses ───────────────────────────────────────────────────────────
    # Read-only on purpose. There is no route that changes a response's text.
    @app.get("/api/responses")
    def responses(project_id: int = 0, q: str = "", tag: str = "",
                  range: str = "all", sort: str = "newest",
                  limit: int = Query(40, le=300), offset: int = 0,
                  heads: bool = False, session: str = "", has: str = "") -> dict[str, Any]:
        # The window is named rather than passed as a timestamp, so "this week"
        # is resolved against the server's clock at the moment of the query and
        # cannot go stale in a page that has been open since yesterday.
        return db.responses(project_id=_owner(project_id), query=q, tag=tag,
                            since=range_cutoff(range), sort=sort, limit=limit, offset=offset,
                            heads=heads and not offset,
                            session=session, has=has)

    @app.get("/api/responses/counts")
    def response_counts(project_id: int = 0, q: str = "", tag: str = "",
                        range: str = "all", session: str = "", has: str = "") -> dict[str, Any]:
        if not q.strip():
            return {"mode": "", "here": 0, "all_time": 0, "untagged": 0, "everywhere": 0}
        return db.response_search_counts(q, project_id=_owner(project_id), tag=tag,
                                         since=range_cutoff(range),
                                         session=session, has=has)

    @app.get("/api/claude-sessions/{session_id}")
    def claude_session(session_id: str) -> dict[str, Any]:
        """One Claude session, as History heads its turns."""
        row = db.claude_session(session_id)
        if not row:
            raise HTTPException(404, "Nothing from that session is here.")
        return row

    @app.get("/api/responses/{response_id}")
    def response(response_id: int) -> dict[str, Any]:
        row = db.response(response_id)
        if not row:
            raise HTTPException(404, "That response is gone.")
        return row

    @app.get("/api/responses/{response_id}/steps")
    def response_steps(response_id: int) -> dict[str, Any]:
        """The commands Claude ran, the agents it launched and the messages
        it sent in one turn."""
        hide = hide_entries(db.settings()["hidden_commands"])
        items = db.response_steps(response_id)
        for step in items:
            step["hidden"] = step["kind"] == "command" and words_hidden(step.pop("cmd", None) or "", hide)
        return {"items": items}

    @app.get("/api/steps/commands")
    def command_steps(project_id: int = 0, q: str = "", range: str = "all", session: str = "",
                      limit: int = Query(60, le=300), offset: int = 0,
                      heads: bool = False) -> dict[str, Any]:
        """History's *Every command*: all Claude ran here, newest first - or
        one session's, in order."""
        return db.command_steps(_owner(project_id), since=0.0 if session else range_cutoff(range),
                                query=q, session=session, limit=limit, offset=offset, heads=heads)

    @app.get("/api/steps/reusable")
    def reusable_steps(project_id: int = 0, q: str = "", range: str = "all", session: str = "",
                       limit: int = Query(60, le=300), offset: int = 0, sort: str = "runs",
                       once: bool = False) -> dict[str, Any]:
        """History's *Commands*: what could be run again, each once."""
        return db.reusable_commands(_owner(project_id), since=0.0 if session else range_cutoff(range),
                                    query=q, session=session, limit=limit, offset=offset, sort=sort,
                                    once=once, hide=db.settings()["hidden_commands"])

    @app.get("/api/steps/stats")
    def steps_stats() -> dict[str, Any]:
        return db.steps_stats()

    @app.post("/api/steps/clear")
    def steps_clear(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Empty the steps file: the commands' output (`output_only`), or all
        of it. The notebook itself is not touched."""
        return db.clear_steps(bool(payload.get("output_only", True)))

    @app.patch("/api/responses/{response_id}")
    def patch_response(response_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        if "body" in payload or "prompt" in payload:
            raise HTTPException(400, "A response is what Claude wrote, so it cannot be edited."
                                     " Copy it into a note to change it.")
        row = db.update_response(response_id, **payload)
        if not row:
            raise HTTPException(404, "That response is gone.")
        return row

    @app.delete("/api/responses/{response_id}")
    def delete_response(response_id: int) -> dict[str, Any]:
        return {"deleted": db.delete_responses([response_id])}

    @app.post("/api/responses/bulk")
    def bulk_responses(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        ids = [int(i) for i in payload.get("ids", [])]
        if payload.get("action") == "delete":
            return {"changed": db.delete_responses(ids)}
        fields = {k: v for k, v in payload.items() if k not in ("ids", "action", "body")}
        for response_id in ids:
            db.update_response(response_id, **fields)
        return {"changed": len(ids)}

    # ── search everywhere ───────────────────────────────────────────────────
    @app.get("/api/search")
    def search_everywhere(q: str = "", kind: str = "",
                          limit: int = Query(8, ge=1, le=60)) -> dict[str, Any]:
        """Every response, note, todo, picture and Library file the query finds,
        grouped by kind. Project docs and Claude's memory are files on disk,
        searched by `/api/memory/search` beside this."""
        if len(q.strip()) < 2:
            return {"query": q, "groups": []}
        return {"query": q, "groups": db.search_all(q, [kind] if kind else None, limit)}

    # ── smart: related things, and a model through `claude -p` or Ollama ───
    @app.get("/api/related")
    def related(note_id: int = 0, response_id: int = 0) -> dict[str, Any]:
        """What else in the notebook is about the same thing as a note or a
        response - local, no AI: their telling words, ranked by the index."""
        if note_id:
            row = note_row((note_id))
            text = f"{row['title']}\n{row['body']}"
        elif response_id:
            r = db.response(response_id)
            if not r:
                raise HTTPException(404, "That response is gone.")
            text = f"{r.get('prompt') or ''}\n{r.get('body') or ''}"
        else:
            raise HTTPException(400, "Related to what?")
        return db.related(text[:20000], note_id=note_id, response_id=response_id)

    def asker(task: str, target: str = "") -> ai.Asker:
        """Who answers, by the settings - every request it makes is logged."""
        settings = db.settings()
        if not settings["ai_enabled"]:
            raise HTTPException(400, "Asking AI is off. Turn it on in Settings › Thinking with you.")
        provider = "ollama" if settings["ai_provider"] == "ollama" else "claude"
        if provider == "claude" and not ai.available():
            raise HTTPException(400, "Claude Code's `claude` command was not found on this machine.")
        model = str(settings["ollama_model"] if provider == "ollama" else settings["ai_model"] or "haiku")
        if provider == "ollama" and not model:
            raise HTTPException(400, "No Ollama model is chosen yet. Pick one in Settings › Thinking with you.")
        return ai.Asker(provider=provider, model=model, url=str(settings["ollama_url"] or ai.DEFAULT_OLLAMA_URL),
                        task=task, target=target[:200], record=db.ai_log_add)

    def ai_call(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ai.AIProblem as exc:
            raise HTTPException(502, str(exc)) from exc

    def ai_source(payload: dict[str, Any]) -> tuple[str, str, str]:
        """What a request is about: `(kind, label, text)` - a note (its text
        on screen when sent, `body`), a response, a doc file, or text."""
        if payload.get("note_id"):
            row = note_row((int(payload["note_id"])))
            body = payload["body"] if isinstance(payload.get("body"), str) else row["body"]
            label = row["title"] or first_line(body, 80) or "Untitled note"
            return "note", f"note: {label}", f"{row['title']}\n{body}".strip()
        if payload.get("response_id"):
            r = db.response(int(payload["response_id"]))
            if not r:
                raise HTTPException(404, "That response is gone.")
            label = first_line(r.get("prompt") or r.get("body") or "", 80)
            return ("response", f"response: {label}",
                    f"You asked: {r.get('prompt') or ''}\n\nClaude answered:\n{r.get('body') or ''}".strip())
        if payload.get("doc_path"):
            try:
                doc = memory.read(str(payload["doc_path"]), [d["cwd"] for d in known_dirs()])
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            name = Path(str(payload["doc_path"])).name
            return "doc", f"doc: {name}", f"{name}\n\n{doc.get('text') or ''}".strip()
        kind = str(payload.get("kind") or "text")
        text = str(payload.get("text") or "").strip()
        return (kind if kind in ai.KINDS else "text",
                f"{kind}: {str(payload.get('label') or first_line(text, 80))}", text)

    @app.get("/api/ai/status")
    def ai_status() -> dict[str, Any]:
        """What can answer here: Claude Code, and Ollama with its models."""
        settings = db.settings()
        models = ai.ollama_models(str(settings["ollama_url"] or ai.DEFAULT_OLLAMA_URL))
        provider = "ollama" if settings["ai_provider"] == "ollama" else "claude"
        return {"available": ai.available() or models is not None, "claude": ai.available(),
                "ollama": models is not None, "ollama_models": models or [],
                "enabled": bool(settings["ai_enabled"]), "provider": provider,
                "label": "Ollama" if provider == "ollama" else "Claude",
                "model": settings["ollama_model"] if provider == "ollama" else settings["ai_model"]}

    @app.post("/api/ai/title")
    def ai_title(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        _, label, text = ai_source(payload)
        if not text:
            raise HTTPException(400, "There is nothing to name yet.")
        ask = asker("title", label)
        return {"title": ai_call(lambda: ai.title_for(text, ask))}

    @app.post("/api/ai/command")
    def ai_command(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A title and description for a command - the form's Suggest."""
        _, label, text = ai_source({**payload, "kind": "command"})
        if not text:
            raise HTTPException(400, "Write the command first.")
        ask = asker("command", label)
        return ai_call(lambda: ai.describe_command(text, ask))

    @app.post("/api/ai/commands")
    def ai_commands(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """The suggested commands, read by AI for what the user asks: "only
        the ones about the build". Returns the picks and, when the request
        names one, a group to put them in - nothing is added here."""
        request = str(payload.get("request") or "").strip()
        if not request:
            raise HTTPException(400, "Say what to pick first.")
        items = [i for i in payload.get("items") or [] if isinstance(i, dict) and i.get("key")]
        if not items:
            raise HTTPException(400, "There are no suggestions to read.")
        ask = asker("commands", request[:80])
        return ai_call(lambda: ai.pick_commands(request, items, [str(g) for g in payload.get("groups") or []], ask))

    @app.post("/api/ai/todos")
    def ai_todos(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        _, label, text = ai_source(payload)
        if not text:
            raise HTTPException(400, "There is nothing to read.")
        ask = asker("todos", label)
        return {"items": ai_call(lambda: ai.todos_in(text, ask))}

    @app.post("/api/ai/ask")
    def ai_ask(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A question about a note, a response, a doc file, a command or a
        todo - with what was already asked about it (`earlier`: `{q, a}`)."""
        question = str(payload.get("question") or "").strip()
        if not question:
            raise HTTPException(400, "Ask something first.")
        kind, label, text = ai_source(payload)
        if not text:
            raise HTTPException(400, "There is nothing to read.")
        earlier = [t for t in payload.get("earlier") or [] if isinstance(t, dict)]
        ask = asker("ask", label)
        return {"answer": ai_call(lambda: ai.answer(question, text, kind, earlier, ask)),
                "by": f"{ask.label} · {ask.model}"}

    @app.post("/api/ai/related")
    def ai_related(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Related things picked by the model: the index offers what it ranks
        closest - without the shared-words cut - and the model keeps what is
        really about the same thing, saying why (`why`)."""
        _, label, text = ai_source(payload)
        if not text:
            raise HTTPException(400, "There is nothing to read.")
        pool = db.related_pool(text[:20000], note_id=int(payload.get("note_id") or 0),
                               response_id=int(payload.get("response_id") or 0))
        out: dict[str, Any] = {"notes": [], "responses": [], "todos": [], "considered": len(pool)}
        if not pool:
            return out
        keyed = {f"{row['kind'][0].upper()}{row['id']}": row for row in pool}
        ask = asker("related", label)
        picks = ai_call(lambda: ai.pick(text, [{"key": k, "line": r["line"]} for k, r in keyed.items()],
                                        "notes (N), Claude answers (R) and todos (T)", ask))
        for p in picks:
            row = keyed[p["key"]]
            out[{"note": "notes", "response": "responses", "todo": "todos"}[row["kind"]]].append({**row, "why": p["why"]})
        return out

    @app.post("/api/ai/link-todos")
    def ai_link_todos(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """The open todos a note or a response is about, for linking: the
        place's own and General's, newest first, judged by the model."""
        _, label, text = ai_source(payload)
        if not text:
            raise HTTPException(400, "There is nothing to read.")
        owner = _owner(payload.get("project_id")) if payload.get("project_id") else None
        rows = [t for t in db.todos(scope="all", include_done=False)
                if (t["project_id"] or None) in (owner, None)][:150]
        if not rows:
            return {"items": [], "considered": 0}
        keyed = {f"T{t['id']}": t for t in rows}
        ask = asker("link", label)
        picks = ai_call(lambda: ai.pick(text, [{"key": k, "line": " ".join(t["text"].split())[:200]}
                                               for k, t in keyed.items()], "open todos (T)", ask, most=10))
        return {"items": [{**keyed[p["key"]], "why": p["why"]} for p in picks], "considered": len(rows)}

    @app.get("/api/ai/log")
    def ai_log(limit: int = Query(100, ge=1, le=500), offset: int = 0) -> dict[str, Any]:
        return db.ai_log(limit, max(0, offset))

    @app.get("/api/ai/log/{entry_id}")
    def ai_log_entry(entry_id: int) -> dict[str, Any]:
        row = db.ai_log_entry(entry_id)
        if not row:
            raise HTTPException(404, "That entry is no longer in the log.")
        return row

    @app.delete("/api/ai/log")
    def ai_log_clear() -> dict[str, Any]:
        return {"cleared": db.ai_log_clear()}

    @app.post("/api/ai/digest")
    def ai_digest(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """What happened since local midnight (or `days` back), every project
        or one: prompts and the start of each answer, notes written, todos
        opened and done - handed to Claude for a short digest."""
        days = max(1, min(7, int(payload.get("days") or 1)))
        since = range_cutoff("today") - (days - 1) * 86400
        owner = _owner(payload.get("project_id")) if payload.get("project_id") else None
        ask = asker("digest", f"digest: {days} day{'s' if days > 1 else ''}, "
                              f"{db.project(owner)['name'] if owner and db.project(owner) else 'every project'}")
        material = db.day_material(since, owner)
        if not material.strip():
            return {"text": "", "empty": True}
        return {"text": ai_call(lambda: ai.digest(material, ask)), "empty": False}

    # ── capture: anything into a note or a todo ─────────────────────────────
    @app.post("/api/capture")
    def capture(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Make a new note or todo out of some text.

        The one route behind the paste target, the text-selection popup and
        "copy this response to…". A copy, never a move: the new item is fully
        the user's to edit, and when it came out of a response it keeps a
        pointer back so the response can say "copied to 1 note".
        """
        to = payload.get("to", "note")
        source_id = int(payload.get("response_id") or 0) or None
        source = db.response(source_id) if source_id else None
        text = str(payload.get("text") or "")
        if not text.strip() and source:
            text = source["body"]
        if not text.strip():
            raise HTTPException(400, "There is nothing to save - the text is empty.")
        project = _owner(payload.get("project_id", source["project_id"] if source else 0))
        if payload.get("fix_arabic") and arabic.has_arabic(text):
            text, _ = arabic.fix(text)

        if to == "todo":
            links = [{"kind": "response", "id": source_id}] if source_id else []
            if payload.get("note_id"):
                links.append({"kind": "note", "id": int(payload["note_id"])})
            return {"kind": "todo", "item": db.create_todo(text, project, links=links)}
        if to in ("note", "scratch"):            # "scratch" from before 2.5
            # What Claude wrote is markdown and reads rendered; a paste is
            # whatever a new note starts as.
            return {"kind": "note", "item": db.create_note(
                project, text, title=payload.get("title", ""),
                folder_id=int(payload.get("folder_id") or 0) or None,
                source_response_id=source_id,
                plain=False if source_id else new_note_plain(payload))}
        raise HTTPException(400, "Save it as a note or a todo.")

    # ── notes ───────────────────────────────────────────────────────────────
    def note_row(note_id: int) -> dict[str, Any]:
        row = db.note(note_id)
        if not row:
            raise HTTPException(404, "That note is gone.")
        return row

    @app.get("/api/notes")
    def notes(project_id: int = 0, folder_id: int = 0, archived: bool = False,
              q: str = "", tag: str = "", everywhere: bool = False) -> dict[str, Any]:
        return db.notes(project_id=_owner(project_id), folder_id=folder_id, archived=archived,
                        query=q, tag=tag, everywhere=everywhere)

    @app.get("/api/notes/{note_id}")
    def note(note_id: int) -> dict[str, Any]:
        return note_row(note_id)

    def new_note_plain(payload: dict[str, Any]) -> bool:
        """Whether a new note is text (`plain`) or Markdown: as asked - `plain`,
        or `format` "text" / "markdown" - else the `note_format` setting."""
        if "plain" in payload:
            return bool(payload["plain"])
        fmt = str(payload.get("format") or db.settings()["note_format"])
        return fmt != "markdown"

    @app.post("/api/notes")
    def create_note(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        owner = _owner(payload.get("project_id"))
        return db.create_note(
            owner, str(payload.get("body") or ""),
            title=str(payload.get("title") or ""),
            folder_id=int(payload.get("folder_id") or 0) or None, plain=new_note_plain(payload),
            tags=payload.get("tags") or None)

    @app.patch("/api/notes/{note_id}")
    def patch_note(note_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        row = note_row(note_id)
        return db.update_note(note_id, **payload) or row

    @app.delete("/api/notes/{note_id}")
    def delete_note(note_id: int) -> dict[str, Any]:
        db.delete_note(note_id)
        return {"ok": True}

    @app.post("/api/notes/merge")
    def merge_notes(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Join notes into the first one, in the order given; the others are
        archived, not deleted, so a merge can be taken apart again by hand.
        Each joined note keeps its title as the line above its text."""
        ids = [int(x) for x in payload.get("ids") or []]
        if len(ids) < 2:
            raise HTTPException(400, "Choose two notes or more to merge.")
        rows = [note_row(i) for i in ids]
        first = rows[0]
        parts = [first["body"].rstrip()]
        for row in rows[1:]:
            title = row["title"].strip()
            heading = (f"## {title}" if not first["plain"] else title) if title else ""
            parts.append("\n".join(x for x in (heading, row["body"].strip()) if x))
        db.update_note(ids[0], body="\n\n".join(p for p in parts if p))
        for note_id in ids[1:]:
            db.update_note(note_id, archived=1)
        return {"item": note_row(ids[0]), "archived": ids[1:]}

    # ── export: a copy out, the note stays ─────────────────────────────────
    # The note stays where it is and a copy is written. A Markdown note is `# title` + body as
    # .md with its pictures copied beside it (`<name> files/`); a text note
    # is the title on the first line and the text as typed, as .txt.
    def _export_note(row: dict[str, Any], body: Optional[str], folder: Path, name: str = "") -> Path:
        text = row["body"] if body is None else body
        title = row["title"]
        name = name or _filename(title or first_line(text, 60), f"note-{row['id']}")
        if row["plain"]:
            path = folder / f"{name}.txt"
            out = f"{title}\n\n{text}" if title else text
        else:
            path = folder / f"{name}.md"
            pictures = folder / f"{name} files"

            def copy(match: re.Match[str]) -> str:
                pic = db.media_one(int(match.group(2)))
                found = media.file_for(pic["sha"], pic["ext"]) if pic else None
                if not found:
                    return match.group(0)
                pictures.mkdir(parents=True, exist_ok=True)
                shutil.copy2(found, pictures / f"{match.group(2)}{pic['ext']}")
                return f"![{match.group(1)}](<{pictures.name}/{match.group(2)}{pic['ext']}>)"

            text = re.sub(r"!\[([^\]]*)\]\(media:(\d+)\)", copy, text)
            out = f"# {title}\n\n{text}" if title else text
        textfile.write(path, clean_text(out))
        return path

    @app.post("/api/notes/{note_id}/export")
    def note_export(note_id: int, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """One note, copied to a file the user chooses."""
        row = note_row(note_id)
        body = str(payload["body"]) if "body" in payload else None
        stem = _filename(row["title"] or first_line(body if body is not None else row["body"], 60), "note")
        ext = ".txt" if row["plain"] else ".md"
        picked = save_file_dialog(f"{stem}{ext}", _TEXT_TYPES) if save_file_dialog else ""
        if picked is None:
            return {"cancelled": True}
        if not picked:
            raise HTTPException(400, "There is no window to choose a location from.")
        target = Path(picked)
        try:
            path = _export_note(row, body, target.parent, target.stem)
        except (textfile.FileProblem, OSError) as exc:
            raise HTTPException(400, f"Could not write it: {exc}") from exc
        return {"cancelled": False, "path": str(path)}

    @app.post("/api/notes/export")
    def notes_export(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Several notes - a selection (`ids`) or a folder (`folder_id`) -
        each copied to its own file, in a new folder inside the one chosen."""
        if payload.get("folder_id"):
            folder = db.note_folder(int(payload["folder_id"]))
            if not folder:
                raise HTTPException(404, "That folder is gone.")
            rows = [r for r in db.notes(project_id=folder["project_id"], folder_id=int(payload["folder_id"]),
                                        limit=100000, full=True)["items"]]
            label = folder["name"]
        else:
            rows = [note_row(int(i)) for i in payload.get("ids") or []]
            label = f"sijil-notes-{time.strftime('%Y-%m-%d')}"
        if not rows:
            raise HTTPException(400, "There are no notes to export.")
        picked = open_folder_dialog() if open_folder_dialog else ""
        if picked is None:
            return {"cancelled": True}
        base = (Path(picked) if picked else EXPORT_DIR) / _filename(label, "notes")
        used: set[str] = set()
        written, problems = 0, []
        for row in rows:
            title = row["title"] or first_line(row["body"], 60)
            name = _filename(title, f"note-{row['id']}")
            while name.lower() in used:
                name += f" ({row['id']})"
            used.add(name.lower())
            try:
                _export_note(row, None, base, name)
                written += 1
            except (textfile.FileProblem, OSError) as exc:
                problems.append(f"{name}: {exc}")
        return {"cancelled": False, "path": str(base), "notes": written, "problems": problems}

    @app.get("/api/folders")
    def folders(project_id: int = 0) -> list[dict[str, Any]]:
        return db.folders(_owner(project_id))

    @app.post("/api/folders")
    def create_folder(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        name = (payload.get("name") or "").strip()
        if not name:
            raise HTTPException(400, "A folder needs a name.")
        return db.create_folder(_owner(payload.get("project_id")), name)

    @app.patch("/api/folders/{folder_id}")
    def rename_folder(folder_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        row = db.rename_folder(folder_id, str(payload.get("name") or ""))
        if not row:
            raise HTTPException(404, "That folder is gone.")
        return row

    @app.delete("/api/folders/{folder_id}")
    def delete_folder(folder_id: int) -> dict[str, Any]:
        try:
            db.delete_folder(folder_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True}

    # ── todos ───────────────────────────────────────────────────────────────
    @app.get("/api/todos")
    def todos(project_id: int = 0, scope: str = "project",
              include_done: bool = True) -> dict[str, Any]:
        return {"items": db.todos(_owner(project_id), scope=scope, include_done=include_done),
                "counts": db.todo_counts()}

    @app.post("/api/todos")
    def create_todo(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        text = str(payload.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "A todo needs some words.")
        return db.create_todo(text, _owner(payload.get("project_id")),
                              links=payload.get("links") or [])

    @app.patch("/api/todos/{todo_id}")
    def patch_todo(todo_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        row = db.update_todo(todo_id, **payload)
        if not row:
            raise HTTPException(404, "That todo is gone.")
        return row

    @app.delete("/api/todos/{todo_id}")
    def delete_todo(todo_id: int) -> dict[str, Any]:
        db.delete_todo(todo_id)
        return {"ok": True}

    @app.post("/api/todos/{todo_id}/links")
    def link_todo(todo_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            db.link_todo(todo_id, str(payload.get("kind")), int(payload.get("id") or 0))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return db.todo(todo_id) or {}

    @app.delete("/api/todos/{todo_id}/links/{kind}/{target_id}")
    def unlink_todo(todo_id: int, kind: str, target_id: int) -> dict[str, Any]:
        db.unlink_todo(todo_id, kind, target_id)
        return db.todo(todo_id) or {}

    @app.post("/api/todos/clear-done")
    def clear_done(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        return {"cleared": db.clear_done_todos(_owner(payload.get("project_id")),
                                               scope=payload.get("scope", "project"))}

    # ── commands ────────────────────────────────────────────────────────────
    # Command lines and files the user runs for a place, each with the folder
    # it has to run in. Run opens a terminal window of its own and leaves it
    # to the user; Sijil never reads what it prints.
    def command_folder(project_id: Optional[int]) -> str:
        """Where a command with no Run in runs: the project's folder - the
        linked Claude folder seen most recently that is still there - or the
        user's home, in General and for a project with no folder."""
        if project_id:
            rows = sorted((r for r in db.session_links().values()
                           if r["project_id"] == project_id and r["linked"] and r["cwd"]),
                          key=lambda r: r["last_seen"] or 0, reverse=True)
            for row in rows:
                if Path(row["cwd"]).is_dir():
                    return row["cwd"]
            if rows:
                return rows[0]["cwd"]
        return str(Path.home())

    def command_out(row: dict[str, Any], default: str) -> dict[str, Any]:
        """A saved command as the tab draws it: where it runs, the lines Copy
        and Copy with folder give, and what would stop it running."""
        run_in = row["cwd"] or default
        path = commands.resolve_file(row["body"], run_in) if row["kind"] == "file" else ""
        problem = ""
        if not Path(run_in).is_dir():
            problem = "The folder it runs in is not there."
        elif row["kind"] == "file" and row["body"] and not Path(path).is_file():
            problem = "The file is not there."
        return {**row, "run_in": run_in, "path": path, "line": commands.copy_line(row),
                "line_in": commands.copy_line_in(row, run_in), "problem": problem}

    def command_row(command_id: int) -> dict[str, Any]:
        row = db.command(command_id)
        if not row:
            raise HTTPException(404, "That command is gone.")
        return row

    @app.get("/api/commands")
    def command_list(project_id: int = 0) -> dict[str, Any]:
        owner = _owner(project_id)
        default = command_folder(owner)
        return {"items": [command_out(r, default) for r in db.commands(owner)],
                "groups": db.command_groups(owner),
                "tabs": db.command_tabs(owner),
                "default_cwd": default,
                # The default is home only because the project has no folder.
                "has_folder": bool(owner and place_cwds(owner))}

    @app.post("/api/commands")
    def create_command(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        if not str(payload.get("body") or "").strip():
            raise HTTPException(400, "Choose the file to run first." if payload.get("kind") == "file"
                                else "A command needs something to run.")
        owner = _owner(payload.get("project_id"))
        try:
            row = db.create_command(owner, **{k: v for k, v in payload.items() if k != "project_id"})
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return command_out(row, command_folder(owner))

    @app.patch("/api/commands/{command_id}")
    def patch_command(command_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        command_row(command_id)
        if "body" in payload and not str(payload["body"] or "").strip():
            raise HTTPException(400, "A command needs something to run.")
        try:
            row = db.update_command(command_id, **payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return command_out(row or {}, command_folder(row["project_id"] if row else None))

    @app.delete("/api/commands/{command_id}")
    def delete_command(command_id: int) -> dict[str, Any]:
        db.delete_command(command_id)
        return {"ok": True}

    @app.post("/api/commands/reorder")
    def reorder_commands(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        db.reorder_commands([int(i) for i in payload.get("ids", [])])
        return {"ok": True}

    # A place's groups of commands (3.5). A command in none sits at the top.
    @app.post("/api/command-groups")
    def create_command_group(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return db.create_command_group(_owner(payload.get("project_id")), str(payload.get("name") or ""),
                                           payload.get("tab_id"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.patch("/api/command-groups/{group_id}")
    def patch_command_group(group_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Rename (`name`), or move to a tab with everything in it
        (`tab_id`, null for Main)."""
        try:
            row = db.update_command_group(
                group_id, str(payload["name"] or "") if "name" in payload else None,
                payload.get("tab_id") if "tab_id" in payload else ...)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not row:
            raise HTTPException(404, "That group is gone.")
        return row

    @app.delete("/api/command-groups/{group_id}")
    def delete_command_group(group_id: int, with_commands: bool = False) -> dict[str, Any]:
        return {"deleted": db.delete_command_group(group_id, with_commands)}

    # A place's tabs of commands (3.6). Main - no tab - is every place's own.
    @app.post("/api/command-tabs")
    def create_command_tab(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            return db.create_command_tab(_owner(payload.get("project_id")), str(payload.get("name") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.patch("/api/command-tabs/{tab_id}")
    def patch_command_tab(tab_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            row = db.rename_command_tab(tab_id, str(payload.get("name") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not row:
            raise HTTPException(404, "That tab is gone.")
        return row

    @app.delete("/api/command-tabs/{tab_id}")
    def delete_command_tab(tab_id: int) -> dict[str, Any]:
        db.delete_command_tab(tab_id)
        return {"ok": True}

    @app.post("/api/command-tabs/reorder")
    def reorder_command_tabs(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        db.reorder_command_tabs([int(i) for i in payload.get("ids", [])])
        return {"ok": True}

    @app.post("/api/command-groups/reorder")
    def reorder_command_groups(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        db.reorder_command_groups([int(i) for i in payload.get("ids", [])])
        return {"ok": True}

    @app.post("/api/commands/{command_id}/run")
    def run_command(command_id: int) -> dict[str, Any]:
        """Open a terminal window in the command's folder, running it, and
        leave it open - the output is the user's to read there."""
        row = command_row(command_id)
        run_in = row["cwd"] or command_folder(row["project_id"])
        try:
            plan = commands.run_plan(row, run_in, terminal=commands.find_terminal(),
                                     bash=commands.find_bash())
            commands.start(plan)
        except commands.RunProblem as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(400, f"Could not start it: {exc.strerror or exc}") from exc
        db.command_ran(command_id)
        return {"ok": True, "how": plan["how"],
                "item": command_out(command_row(command_id), command_folder(row["project_id"]))}

    # ── Claude Code itself (3.8) ────────────────────────────────────────────
    # A project's ⋯ opens Claude in its folder, the way Run opens a command:
    # a terminal of its own, left to the user.
    def launchers_for(owner: Optional[int]) -> list[str]:
        settings = db.settings()
        own = (settings["place_overrides"] or {}).get(str(owner or 0), {})
        lines = own.get("claude_launchers", settings["claude_launchers"])
        return [str(x).strip() for x in lines or [] if str(x).strip()]

    @app.get("/api/claude/launch")
    def claude_launch_options(project_id: int = 0) -> dict[str, Any]:
        """What a project's ⋯ offers: plain `claude` (and the model it will
        use there, from Claude Code's own settings), the last session again,
        the other models this project's turns came from in the last 60
        days, and the user's own lines."""
        owner = _owner(project_id)
        folder = command_folder(owner)
        setup = claudecli.configured(folder)
        here = {setup["resolved"].lower(), setup["model"].lower()} - {""}
        since = time.time() - 60 * 86400
        seen = [m for m in db.top_models(owner, False, since, limit=12)
                if m["recent"] and m["model"].lower() not in here]
        # Plain `claude` on an alias (`opus`) runs that family's newest: the
        # newest of it seen here is the same model, not another choice.
        family = setup["resolved"].split("[")[0].lower()
        if family in ("opus", "sonnet", "haiku", "fable") and not setup["custom"]:
            mine = [m for m in seen if claudecli.model_label(m["model"]).lower().startswith(family)]
            if mine:
                newest = max(mine, key=lambda m: claudecli.model_version(m["model"]))
                seen = [m for m in seen if m is not newest]
        models = [{"model": m["model"], "label": claudecli.model_label(m["model"]), "turns": m["recent"]}
                  for m in seen][:4]
        return {"installed": bool(claudecli.find_claude()), "folder": folder,
                "has_folder": bool(owner and place_cwds(owner)), "configured": setup,
                "models": models, "launchers": launchers_for(owner)}

    @app.post("/api/claude/open")
    def claude_open(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Start Claude Code in a terminal: in the project's folder, or - to
        resume a session - in the folder that session ran in."""
        program = claudecli.find_claude()
        if not program:
            raise HTTPException(400, "Claude Code was not found on this computer. Install it"
                                     " (https://code.claude.com/docs), then try again.")
        owner = _owner(payload.get("project_id"))
        resume = str(payload.get("resume") or "").strip()
        args = str(payload.get("args") or "").strip()
        if args and args not in launchers_for(owner):
            raise HTTPException(400, "That way of opening Claude is not in Settings any more.")
        folder = command_folder(owner)
        if resume:
            if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", resume):
                raise HTTPException(400, "That is not a Claude session.")
            session = db.claude_session(resume) or {}
            if session.get("cwd") and Path(session["cwd"]).is_dir():
                folder = session["cwd"]
        line = claudecli.launch_line(
            model=str(payload.get("model") or "").strip(), resume=resume,
            cont=bool(payload.get("continue")), args=args,
            program="" if shutil.which("claude") else program)
        name = db.project(owner)["name"] if owner and db.project(owner) else "General"
        item = {"kind": "command", "shell": "powershell", "body": line, "title": f"Claude - {name}"}
        try:
            plan = commands.run_plan(item, folder, terminal=commands.find_terminal())
            commands.start(plan)
        except commands.RunProblem as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(400, f"Could not start Claude: {exc.strerror or exc}") from exc
        return {"ok": True, "how": plan["how"], "folder": folder, "line": line}

    @app.get("/api/claude/info")
    def claude_info() -> dict[str, Any]:
        """What Settings says about Claude Code's own housekeeping: how long
        it keeps a session log (`cleanupPeriodDays`, 30 unless set) - after
        that only Sijil's copy is left, and the scratchpad goes with it."""
        data = claudecli._read_json(claudecli.claude_home() / "settings.json")
        days = data.get("cleanupPeriodDays")
        return {"installed": bool(claudecli.find_claude()),
                "cleanup_days": int(days) if isinstance(days, (int, float)) and days > 0 else 30,
                "cleanup_set": isinstance(days, (int, float))}

    @app.get("/api/commands/suggest")
    def suggest_commands(project_id: int = 0) -> dict[str, Any]:
        """Commands a project's own files offer: package scripts, make
        targets, the scripts at the top of its folders, and the commands in
        its README, CLAUDE.md and docs - minus what is saved or ignored."""
        owner = _owner(project_id)
        if not owner:
            return {"items": [], "linked": False}
        folders = [c for c in place_cwds(owner) if Path(c).is_dir()]
        default = command_folder(owner)
        have: set[str] = set(db.command_ignores(owner))
        for row in db.commands(owner):
            have.add(commands.suggestion_key(row["kind"], row["body"]))
            if row["kind"] == "file":
                path = commands.resolve_file(row["body"], row["cwd"] or default)
                have.add(commands.suggestion_key("file", path))
        found = commands.scan(folders, default)
        return {"items": [s for s in found if s["key"] not in have], "linked": bool(folders)}

    @app.post("/api/commands/ignore")
    def ignore_command(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        owner, key = _owner(payload.get("project_id")), str(payload.get("key") or "")
        if not owner or not key:
            raise HTTPException(400, "Which suggestion?")
        db.ignore_command(owner, key)
        return {"ok": True}

    @app.post("/api/commands/unignore")
    def unignore_command(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """One ignored suggestion back (Undo), or every one (no key)."""
        owner = _owner(payload.get("project_id"))
        if not owner:
            return {"restored": 0}
        return {"restored": db.unignore_command(owner, str(payload.get("key") or ""))}

    @app.post("/api/commands/pick-file")
    def pick_command_file() -> dict[str, Any]:
        """A file to run, chosen in the asking window's dialog."""
        picked = open_file_dialog(_RUN_TYPES, False) if open_file_dialog else None
        return {"path": str(picked[0]) if picked else ""}

    # ── Claude's scratchpad ─────────────────────────────────────────────────
    # The files Claude left at the top of each session's scratchpad, in a tab
    # of their own: they are files - code, output, screenshots - not notes.
    # Keeping one copies it, as it is, into the data folder, so it is still
    # there once Windows clears %TEMP%. The folders below the top are browsed
    # one at a time (`/api/pad/dir`); any file there reads and keeps the same
    # way, but only the top is offered as new.
    def pad_folders() -> dict[str, Optional[int]]:
        return {row["folder"]: row["project_id"] for row in db.session_links().values()
                if row["folder"] and row["linked"] and row["project_id"]}

    def pad_filed() -> dict[str, str]:
        """Session id -> the Claude folder it was filed from, read off its log's
        path - the log itself may be gone by now."""
        return {sid: Path(path).parent.name for sid, path in db.claude_session_paths().items() if path}

    def pad_session_titles(ids: set[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for sid in ids:
            # `source_key != ''` lets SQLite use the partial index (3.4): without
            # it every session here read every response - 3.5 s for the list.
            title = db.scalar("SELECT session FROM responses WHERE source_key != '' AND source_key >= ? AND source_key < ?"
                              " AND session != '' LIMIT 1",
                              (f"claude:{sid}:", f"claude:{sid};"), "")
            out[sid] = str(title or "")
        return out

    def pad_items(project_id: int = -1) -> list[dict[str, Any]]:
        """Every scratchpad file of a project (-1: all of them) with what the
        user decided - and the kept ones whose original Windows has cleared."""
        rows = db.pad_rows()
        out, seen = [], set()
        for f in scratchpad.files(pad_folders(), pad_filed()):
            row = rows.get(f["path"].lower())
            f.update(state=row["state"] if row else "", copy=row["copy"] if row else "", gone=False)
            out.append(f)
            seen.add(f["path"].lower())
        for key, row in rows.items():
            if key in seen or row["state"] != "kept" or not row["copy"]:
                continue
            copy = scratchpad.copy_path(row["copy"])
            if not copy.exists():
                continue
            # A file or folder kept from below the top: the Kept view lists
            # it, and the list shows it at the top once its folder is gone.
            where = scratchpad.split(row["path"])
            rel = where[2] if where else row["name"]
            out.append({k: row[k] for k in ("path", "name", "kind", "bytes", "mtime", "session",
                                            "folder", "project_id", "state", "copy")}
                       | {"rel": rel, "deep": "/" in rel,
                          "entries": scratchpad._count(str(copy)) if row["kind"] == "dir" else 0,
                          "gone": "/" not in rel or not Path(row["path"]).exists()})
        if project_id >= 0:
            out = [f for f in out if (f["project_id"] or 0) == project_id]
        out.sort(key=lambda f: f["mtime"], reverse=True)
        return out

    def kept_copy(path: str, rows: Optional[dict[str, dict[str, Any]]] = None) -> Optional[Path]:
        """Sijil's copy of a scratchpad path: its own, when it was kept, or
        its place inside a kept folder above it. None when there is none."""
        rows = db.pad_rows() if rows is None else rows
        here = Path(os.path.normpath(path)) if path else None
        rest: list[str] = []
        while here is not None and scratchpad.split(str(here)):
            row = rows.get(str(here).lower())
            if row and row["state"] == "kept" and row["copy"] and (not rest or row["kind"] == "dir"):
                found = scratchpad.copy_path(row["copy"]).joinpath(*reversed(rest))
                return found if found.exists() else None
            rest.append(here.name)
            here = here.parent
        return None

    def pad_source(path: str) -> Path:
        """The file to read for a scratchpad path: the kept copy when there is
        one (its own, or inside a kept folder), else the original - held to
        the scratchpad either way."""
        kept = kept_copy(path)
        if kept is not None:
            return kept
        if scratchpad.inside(path):
            return Path(path)
        raise HTTPException(404, "That file is not in a scratchpad any more.")

    def pad_keep(path: str) -> dict[str, Any]:
        f = scratchpad.describe(path, pad_folders(), pad_filed())
        if f is None:
            raise HTTPException(404, "That file is not in a scratchpad any more.")
        if f["kind"] == "dir":
            # A folder is kept whole, every level, as one row: the files in it
            # are kept through it (`kept_copy`). Keeping it again brings over
            # only what changed.
            done = scratchpad.keep_tree(f)
            if not done["copied"] and not done["same"] and done["failed"]:
                raise HTTPException(400, f"{f['name']} could not be copied: {done['failed'][0]}")
            db.pad_set(f, "kept", done["copy"])
            return {**f, "state": "kept", "copy": done["copy"], "gone": False, "tree": done}
        try:
            copy = scratchpad.keep(f)
        except OSError as exc:
            raise HTTPException(400, f"{f['name']} could not be copied: {exc.strerror or exc}") from exc
        db.pad_set(f, "kept", copy)
        return {**f, "state": "kept", "copy": copy, "gone": False}

    def pad_auto_keep() -> int:
        if not db.settings()["pad_auto_keep"]:
            return 0
        rows = db.pad_rows()
        kept = 0
        for f in scratchpad.files(pad_folders(), pad_filed()):
            # Folders are never copied; nor, unasked, is anything this big.
            if f["path"].lower() in rows or f["kind"] == "dir" or f["bytes"] > _AUTO_KEEP_MAX:
                continue
            try:
                pad_keep(f["path"])
                kept += 1
            except HTTPException:
                continue
        return kept

    @app.get("/api/pad")
    def pad_list(project_id: int = -1) -> dict[str, Any]:
        items = pad_items(project_id)
        titles = pad_session_titles({f["session"] for f in items})
        for f in items:
            f["session_title"] = titles.get(f["session"], "")
        return {"items": items, "root": str(scratchpad.root()),
                "new": sum(1 for f in items if not f["state"] and f["kind"] != "dir")}

    @app.get("/api/pad/dir")
    def pad_dir(path: str, offset: int = 0, limit: int = scratchpad.PAGE) -> dict[str, Any]:
        """One folder of a scratchpad, opened in the list - read now, one
        level, never walked ahead. Its files carry what the user decided."""
        rows = db.pad_rows()
        # The original while it is there; Sijil's copy of a kept folder once
        # Windows has cleared it - listed under the original's paths, so
        # every other route finds the copy the same way (`kept_copy`).
        here: Optional[Path] = Path(path) if scratchpad.inside(path) and Path(path).is_dir() else None
        gone = here is None
        if gone:
            here = kept_copy(path, rows)
            if here is None or not here.is_dir():
                raise HTTPException(404, "Sijil cannot open that folder - it is gone, "
                                         "or it leads out of the scratchpad.")
        try:
            data = scratchpad.children(str(here), max(0, offset), max(1, min(limit, 20_000)))
        except OSError as exc:
            raise HTTPException(400, f"That folder could not be read: {exc.strerror or exc}") from exc
        rel = (scratchpad.split(path) or ("", "", ""))[2]
        under = kept_copy(path, rows)
        for f in data["items"]:
            if gone:
                f["path"] = str(Path(path) / f["name"])
            row = rows.get(f["path"].lower())
            state, copy = (row["state"], row["copy"]) if row else ("", "")
            if state != "kept" and under is not None and (under / f["name"]).exists():
                # Kept with the folder it is in.
                state, copy = "kept", str((under / f["name"]).relative_to(scratchpad.copy_path("")))
            f.update(rel=f"{rel}/{f['name']}", deep=True, state=state, copy=copy, gone=gone)
        return data

    @app.get("/api/pad/stats")
    def pad_stats(project_id: int = -1, path: str = "") -> dict[str, Any]:
        """How much is in each session's scratchpad, all the way down - or,
        with `path`, in one folder of one. Asked after the list is drawn, and
        capped (`capped`: "10,000+"), so a folder of node_modules costs a
        moment, not the tab."""
        if path:
            if scratchpad.inside(path) and Path(path).is_dir():
                return scratchpad.tally(path)
            kept = kept_copy(path)
            if kept is None or not kept.is_dir():
                raise HTTPException(404, "That folder is not in a scratchpad any more.")
            return scratchpad.tally(str(kept))
        sessions: dict[str, Any] = {}
        for pad in scratchpad.pads(pad_folders(), pad_filed()):
            if project_id < 0 or (pad["project_id"] or 0) == project_id:
                sessions[pad["session"]] = scratchpad.tally(pad["path"])
        total = {key: sum(s[key] for s in sessions.values()) for key in ("files", "dirs", "bytes")}
        return {"sessions": sessions, "total": total | {"capped": any(s["capped"] for s in sessions.values())}}

    @app.get("/api/pad/text")
    def pad_text(path: str) -> dict[str, Any]:
        source = pad_source(path)
        if scratchpad.kind_of(source, source.stat().st_size) != "text":
            raise HTTPException(400, "That is not a text file Sijil can show - open it instead.")
        try:
            info = textfile.read(source)
        except textfile.FileProblem as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"text": info["text"], "bytes": info["size"], "from": str(source)}

    @app.get("/api/pad/image")
    def pad_image(path: str) -> FileResponse:
        source = pad_source(path)
        if scratchpad.kind_of(source) != "image":
            raise HTTPException(404, "That is not a picture.")
        return FileResponse(source, headers=_REVALIDATE)

    @app.post("/api/pad/open")
    def pad_open(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A scratchpad file in the app Windows uses for it (a spreadsheet in
        Excel), or a folder in Explorer - Sijil's copy once kept."""
        source = pad_source(str(payload.get("path") or ""))
        try:
            with children.plain():
                if sys.platform == "win32":
                    os.startfile(str(source))  # noqa: S606 - a user-initiated action
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(source)])
        except OSError as exc:
            raise HTTPException(400, f"Could not open it: {exc.strerror or exc}") from exc
        return {"ok": True}

    @app.post("/api/pad/keep")
    def pad_keep_route(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Keep one file or folder, or - `paths` - everything at the top of
        a session: its files and, whole, its folders."""
        if payload.get("paths"):
            kept, problems = [], []
            for path in [str(x) for x in payload["paths"] if x]:
                try:
                    kept.append(pad_keep(path))
                except HTTPException as exc:
                    problems.append(str(exc.detail))
            return {"items": kept, "problems": problems}
        return pad_keep(str(payload.get("path") or ""))

    @app.post("/api/pad/skip")
    def pad_skip(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Stop offering a file. The file itself is left alone."""
        paths = [str(x) for x in payload.get("paths") or [payload.get("path")] if x]
        folders, filed = pad_folders(), pad_filed()
        with db.batch():
            for path in paths:
                f = scratchpad.describe(path, folders, filed) or {"path": path}
                db.pad_set(f, "skipped")
        return {"skipped": len(paths)}

    @app.post("/api/pad/undo")
    def pad_undo(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Take a decision back: a skipped file is offered again; a kept one
        loses its copy (the original, if Windows has not cleared it, stays)."""
        path = str(payload.get("path") or "")
        row = db.pad_row(path)
        if row and row["copy"]:
            copy = scratchpad.copy_path(row["copy"])
            with contextlib.suppress(OSError):
                if row["kind"] == "dir":
                    # Its files went with it: so do the rows of any kept
                    # inside it on their own, whose copies sat in the same place.
                    shutil.rmtree(copy)
                    db.pad_forget_under(path)
                else:
                    copy.unlink()
        db.pad_forget(path)
        return {"ok": True, "gone": not scratchpad.inside(path)}

    @app.post("/api/pad/to-note")
    def pad_to_note(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A text file's text into a new note of the project, titled with its
        name. A copy: the file stays what it is here."""
        path = str(payload.get("path") or "")
        source = pad_source(path)
        try:
            text = textfile.read(source)["text"]
        except textfile.FileProblem as exc:
            raise HTTPException(400, str(exc)) from exc
        markdown = source.suffix.lower() in (".md", ".markdown")
        return db.create_note(_owner(payload.get("project_id")), text, title=source.name,
                              plain=not markdown)

    @app.post("/api/pad/to-media")
    def pad_to_media(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        path = str(payload.get("path") or "")
        source = pad_source(path)
        try:
            stored = media.store_file(str(source))
        except (media.MediaProblem, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc
        return file_media(_owner(payload.get("project_id")), stored, "file", title=source.stem,
                          source_path=path, at=source.stat().st_mtime)

    # ── dashboard ───────────────────────────────────────────────────────────
    @app.get("/api/dashboard")
    def dashboard(place: str = "all") -> dict[str, Any]:
        """Every project at once (`all`), General (`0`) or one project."""
        hide = db.settings()["hidden_commands"]
        if place == "all":
            data = db.dashboard(everywhere=True, hide=hide)
        else:
            owner = _owner(place)
            if owner and not db.project(owner):
                raise HTTPException(404, "No such project.")
            data = db.dashboard(owner, everywhere=False, hide=hide)
        pad = [f for f in pad_items(-1 if place == "all" else (_owner(place) or 0))
               if not f["state"]]
        # No session runs in General: it has no folder.
        live = live_sessions() if place == "all" or _owner(place) else []
        if place != "all":
            live = [s for s in live if s["project_id"] == _owner(place)]
        return {**data, "pad": len(pad), "live": live}

    def live_sessions() -> list[dict[str, Any]]:
        """The Claude sessions open now, each with the project its folder
        feeds and what this notebook knows of it (title, turns, model)."""
        links = {sessions._folder_key(c): l for c, l in db.session_links().items()}
        colors = {p["id"]: p for p in db.projects(include_archived=True)}
        out = []
        for s in sessions.live_sessions():
            link = links.get(sessions._folder_key(s["cwd"])) or {}
            pid = link.get("project_id") if link.get("linked") else None
            known = db.claude_session(s["session_id"]) or {}
            project = colors.get(pid) if pid else None
            out.append({**s, "project_id": pid if project else None,
                        "project_name": (project or {}).get("name", ""),
                        "project_color": (project or {}).get("color", ""),
                        "title": known.get("title", ""), "turns": known.get("turns", 0),
                        "model": known.get("model", ""), "label": Path(s["cwd"]).name or s["cwd"]})
        return out

    @app.get("/api/sessions/live")
    def sessions_live() -> dict[str, Any]:
        return {"items": live_sessions(), "filed": filed}

    # ── library ─────────────────────────────────────────────────────────────
    # Imported files and folders. Not a project: nothing syncs into it, and
    # nothing here ever writes to the files it came from.
    @app.get("/api/library")
    def library() -> dict[str, Any]:
        return db.library()

    @app.get("/api/library/docs/{doc_id}")
    def library_doc(doc_id: int) -> dict[str, Any]:
        row = db.library_doc(doc_id)
        if not row:
            raise HTTPException(404, "That file is no longer in the Library.")
        row["source_exists"] = bool(row["source_path"]) and Path(row["source_path"]).is_file()
        return row

    @app.patch("/api/library/docs/{doc_id}")
    def patch_library_doc(doc_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        fields = {k: v for k, v in payload.items() if k in ("name", "separator", "folder_id")}
        row = db.update_library_doc(doc_id, **fields)
        if not row:
            raise HTTPException(404, "That file is no longer in the Library.")
        return row

    @app.delete("/api/library/docs/{doc_id}")
    def delete_library_doc(doc_id: int) -> dict[str, Any]:
        db.delete_library_doc(doc_id)
        return {"ok": True}

    @app.post("/api/library/docs/{doc_id}/reload")
    def reload_library_doc(doc_id: int) -> dict[str, Any]:
        """Read the original file again, if it is still where it was."""
        row = db.library_doc(doc_id)
        if not row:
            raise HTTPException(404, "That file is no longer in the Library.")
        if not row["source_path"] or not Path(row["source_path"]).is_file():
            raise HTTPException(400, "The original file is no longer where it was imported from.")
        try:
            info = textfile.read(row["source_path"])
        except textfile.FileProblem as exc:
            raise HTTPException(400, str(exc)) from exc
        return db.update_library_doc(doc_id, body=info["text"], written_at=info["mtime"]) or row

    @app.post("/api/library/folders")
    def create_library_folder(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        folder_id = db.create_library_folder(str(payload.get("name") or "New folder"),
                                             int(payload.get("parent_id") or 0) or None,
                                             collapsed=False)
        return {"id": folder_id, **db.library()}

    @app.patch("/api/library/folders/{folder_id}")
    def patch_library_folder(folder_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            db.update_library_folder(folder_id, **payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True}

    @app.delete("/api/library/folders/{folder_id}")
    def delete_library_folder(folder_id: int) -> dict[str, Any]:
        db.delete_library_folder(folder_id)
        return db.library()

    @app.post("/api/library/import")
    def library_import(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Files, or a whole folder, into the Library.

        A folder comes in as a folder of the same name holding its text files,
        its subfolders nested inside it as they were on disk. The text is
        copied in; the path is kept so the file can be found and re-read.
        """
        kind = payload.get("kind", "files")
        parent = int(payload.get("folder_id") or 0) or None
        paths = [str(x) for x in payload.get("paths") or [] if x]
        if kind == "folder":
            root = str(payload.get("path") or "")
            if not root:
                picked = open_folder_dialog() if open_folder_dialog else None
                if not picked:
                    return {"cancelled": True}
                root = picked
            base = Path(root)
            if not base.is_dir():
                raise HTTPException(400, "That folder is not there.")
            files = textfile.walk(base)
            if not files:
                raise HTTPException(400, f"{base.name} has no text files in it.")
            top = db.create_library_folder(base.name, parent, str(base), collapsed=False)
            folders = {Path("."): top}
            added, problems = 0, []
            for path in files:
                rel_dir = path.parent.relative_to(base)
                chain = Path(".")
                for part in rel_dir.parts:
                    nxt = chain / part
                    if nxt not in folders:
                        folders[nxt] = db.create_library_folder(part, folders[chain],
                                                                str(base / nxt))
                    chain = nxt
                try:
                    info = textfile.read(path)
                except textfile.FileProblem as exc:
                    problems.append(str(exc))
                    continue
                db.add_library_doc(folders[chain], path.name, info["text"], str(path), info["mtime"])
                added += 1
            return {"cancelled": False, "folder_id": top, "added": added, "problems": problems,
                    **db.library()}
        if not paths:
            picked = open_file_dialog(_TEXT_TYPES, True) if open_file_dialog else None
            if not picked:
                return {"cancelled": True}
            paths = picked
        added_ids, problems = [], []
        for path in paths:
            try:
                info = textfile.read(path)
            except textfile.FileProblem as exc:
                problems.append(str(exc))
                continue
            added_ids.append(db.add_library_doc(parent, Path(path).name, info["text"], str(path),
                                                info["mtime"]))
        return {"cancelled": False, "doc_ids": added_ids, "added": len(added_ids),
                "problems": problems, **db.library()}

    # ── media ───────────────────────────────────────────────────────────────
    def media_problem(exc: Exception) -> HTTPException:
        return HTTPException(400, str(exc))

    def file_media(project_id: Optional[int], stored: dict[str, Any], origin: str,
                   title: str = "", source_path: str = "", at: float = 0.0) -> dict[str, Any]:
        media_id, created = db.add_media(project_id, stored, origin=origin, title=title,
                                         source_path=source_path, occurred_at=at)
        return {**(db.media_one(int(media_id or 0)) or {}), "created": created}

    @app.get("/api/media")
    def media_list(project_id: int = 0, view: str = "", q: str = "") -> dict[str, Any]:
        return db.media_items(_owner(project_id), view=view, query=q)

    @app.get("/api/media/inbox")
    def media_inbox() -> dict[str, Any]:
        """Recent screenshots in the Windows screenshot folder, for the Media
        tab to offer. The rule: an image file in that folder, from the last 14
        days (or since the inbox was cleared), not skipped. Each says where it
        is already filed - by its path, or by its bytes - and the tab hides
        the ones filed anywhere unless asked."""
        settings = db.settings()
        folder = media.screenshots_dir(settings["screenshots_dir"])
        if folder is None:
            return {"folder": "", "items": []}
        since = max(float(settings["screenshots_cleared_at"] or 0), time.time() - 14 * 86400)
        skipped = {p.lower() for p in settings["screenshots_skipped"]}
        by_path, by_sha = db.media_places()
        items = []
        for f in media.recent_screenshots(folder, since):
            if f["path"].lower() in skipped:
                continue
            places = by_path.get(f["path"].lower()) or by_sha.get(media.file_sha(f)) or []
            seen: set[int] = set()
            f["filed"] = [p for p in places if not (p["project_id"] in seen or seen.add(p["project_id"]))]
            items.append(f)
        return {"folder": str(folder), "items": items}

    @app.get("/api/media/inbox/file")
    def media_inbox_file(path: str) -> FileResponse:
        """A screenshot waiting in the inbox, held to the screenshot folder."""
        folder = media.screenshots_dir(db.settings()["screenshots_dir"])
        target = Path(path)
        if folder is None or target.parent.resolve() != folder.resolve() or not target.is_file():
            raise HTTPException(404, "That screenshot is not there any more.")
        return FileResponse(target)

    @app.post("/api/media/inbox/skip")
    def media_inbox_skip(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Leave one screenshot out of the inbox for good."""
        path = str(payload.get("path") or "")
        if not path:
            raise HTTPException(400, "Which screenshot?")
        kept = [p for p in db.settings()["screenshots_skipped"] if p.lower() != path.lower()]
        # The inbox only reaches back two weeks; a few hundred is plenty.
        db.set_settings({"screenshots_skipped": [path, *kept][:300]})
        return {"ok": True}

    @app.post("/api/media/inbox/clear")
    def media_inbox_clear() -> dict[str, Any]:
        db.set_settings({"screenshots_cleared_at": int(time.time())})
        return {"ok": True}

    @app.get("/api/media/{media_id}")
    def media_item(media_id: int) -> dict[str, Any]:
        row = db.media_one(media_id)
        if not row:
            raise HTTPException(404, "That image is gone.")
        found = media.file_for(row["sha"], row["ext"])
        return {**row, "path": str(found) if found else "", "missing": found is None}

    def _media_file(media_id: int, thumb: bool) -> FileResponse:
        row = db.media_one(media_id)
        if not row:
            raise HTTPException(404, "That image is gone.")
        found = (media.thumb_for if thumb else media.file_for)(row["sha"], row["ext"])
        if found is None:
            raise HTTPException(404, "The file for this image is missing.")
        return FileResponse(found, headers=_REVALIDATE)

    @app.get("/api/media/{media_id}/file")
    def media_file(media_id: int) -> FileResponse:
        return _media_file(media_id, thumb=False)

    @app.get("/api/media/{media_id}/thumb")
    def media_thumb(media_id: int) -> FileResponse:
        return _media_file(media_id, thumb=True)

    @app.post("/api/media/upload")
    def media_upload(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A picture from the page: pasted, or dropped from Explorer. Sent as
        base64 - small enough, and it keeps every route a plain `def`."""
        try:
            stored = media.store_base64(str(payload.get("data") or ""))
        except media.MediaProblem as exc:
            raise media_problem(exc) from exc
        name = str(payload.get("name") or "")
        origin = "file" if name else "paste"
        at = float(payload.get("modified") or 0) / 1000     # a File's lastModified, in ms
        return file_media(_owner(payload.get("project_id")), stored, origin,
                          title=Path(name).stem if name else "", at=at)

    @app.post("/api/media/clipboard")
    def media_clipboard(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        data = media.grab_clipboard()
        if not data:
            raise HTTPException(400, "There is no image on the clipboard.")
        try:
            stored = media.store(data)
        except media.MediaProblem as exc:
            raise media_problem(exc) from exc
        return file_media(_owner(payload.get("project_id")), stored, "paste")

    @app.post("/api/media/import")
    def media_import(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Image files into a place: picked in a dialog, or named (the inbox).
        A file from the screenshot folder is a screenshot, with its own date."""
        owner = _owner(payload.get("project_id"))
        paths = [str(x) for x in payload.get("paths") or [] if x]
        if not paths:
            picked = open_file_dialog(_IMAGE_TYPES, True) if open_file_dialog else None
            if not picked:
                return {"cancelled": True}
            paths = picked
        shots = media.screenshots_dir(db.settings()["screenshots_dir"])
        added, problems, last = 0, [], None
        for raw in paths:
            path = Path(raw)
            try:
                stored = media.store_file(raw)
            except (media.MediaProblem, OSError) as exc:
                problems.append(str(exc))
                continue
            is_shot = shots is not None and path.parent.resolve() == shots.resolve()
            media_id, created = db.add_media(
                owner, stored, origin="screenshot" if is_shot else "file",
                title="" if is_shot else path.stem, source_path=str(path),
                occurred_at=path.stat().st_mtime)
            added += 1 if created else 0
            last = media_id
        return {"cancelled": False, "added": added, "problems": problems, "last_id": last}

    @app.patch("/api/media/{media_id}")
    def patch_media(media_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        if "project_id" in payload:
            payload = {**payload, "project_id": _owner(payload["project_id"])}
        row = db.update_media(media_id, **payload)
        if not row:
            raise HTTPException(404, "That image is gone.")
        return row

    @app.delete("/api/media/{media_id}")
    def delete_media(media_id: int) -> dict[str, Any]:
        return {"deleted": db.delete_media([media_id])}

    @app.post("/api/pick-folder")
    def pick_folder() -> dict[str, Any]:
        """A folder, chosen in the asking window's dialog - for a setting."""
        picked = open_folder_dialog() if open_folder_dialog else None
        return {"path": str(picked or "")}

    @app.post("/api/media/copy-path")
    def media_copy_path(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """The path of a picture's file, put on the clipboard - to hand to
        Claude Code, or anything else that takes a path. `src` is an image's
        address in the page (the window's right-click menu knows only that):
        a stored picture's file, or a screenshot still in the inbox."""
        src = str(payload.get("src") or "")
        media_id = int(payload.get("id") or 0)
        found: Optional[Path] = None
        if payload.get("pad"):
            found = pad_source(str(payload["pad"]))
        elif not media_id and "/api/media/inbox/file" in src:
            from urllib.parse import parse_qs, urlparse
            raw = (parse_qs(urlparse(src).query).get("path") or [""])[0]
            found = Path(raw) if raw and Path(raw).is_file() else None
        elif not media_id and "/api/pad/" in src:
            from urllib.parse import parse_qs, urlparse
            raw = (parse_qs(urlparse(src).query).get("path") or [""])[0]
            found = pad_source(raw) if raw else None
        else:
            hit = re.search(r"/api/media/(\d+)/", src)
            media_id = media_id or (int(hit.group(1)) if hit else 0)
            row = db.media_one(media_id) if media_id else None
            found = media.file_for(row["sha"], row["ext"]) if row else None
        if found is None:
            raise HTTPException(404, "That image has no file to point at.")
        path = str(found)
        # `dry`: only say where it is - Show in Explorer asks the same question.
        return {"path": path, "copied": False if payload.get("dry") else clipboard.write_text(path)}

    @app.post("/api/media/{media_id}/open")
    def open_media(media_id: int) -> dict[str, Any]:
        """Open the picture in the app Windows uses for images."""
        row = db.media_one(media_id)
        found = media.file_for(row["sha"], row["ext"]) if row else None
        if found is None:
            raise HTTPException(404, "The file for this image is missing.")
        try:
            with children.plain():
                if sys.platform == "win32":
                    os.startfile(str(found))  # noqa: S606 - a user-initiated action
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(found)])
        except OSError as exc:
            raise HTTPException(400, f"Could not open the image: {exc}") from exc
        return {"ok": True}

    # ── tags ────────────────────────────────────────────────────────────────
    @app.get("/api/tags")
    def tags(project_id: int = 0) -> list[dict[str, Any]]:
        """Every tag - or with `project_id`, the ones on its responses."""
        return db.response_tags(project_id) if project_id else db.tags()

    # ── clipboard & Arabic ──────────────────────────────────────────────────
    @app.get("/api/clipboard")
    def read_clipboard() -> dict[str, Any]:
        """The clipboard, read in Python rather than in the page.

        `navigator.clipboard.readText()` needs a permission WebView2 stores
        against the page's origin, and the origin carries an ephemeral port -
        so the grant never applies to the next launch and the prompt comes back
        forever. The server has no permission model; nothing prompts.
        """
        text = (clipboard.read_text() or "").replace("\r\n", "\n").replace("\r", "\n")
        return {"text": text, "available": clipboard.available()}

    @app.post("/api/arabic/fix")
    def fix_arabic(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Repair Arabic that a terminal reversed - only when asked.

        Text Claude wrote, or anything not pasted out of a terminal, is already
        correct; repairing it unasked reports "4 runs repaired" on Arabic that
        was fine. So this is a button, never a reflex.
        """
        text = payload.get("text") or ""
        if not arabic.has_arabic(text):
            return {"text": text, "flips": 0, "changed": False}
        fixed, flips = arabic.fix(text)
        return {"text": fixed, "flips": flips, "changed": fixed != text}

    # ── Claude Code sessions ────────────────────────────────────────────────
    @app.get("/api/sessions/survey")
    def sessions_survey(rescan: bool = False) -> dict[str, Any]:
        return sessions.survey(db, rescan_all=rescan)

    @app.post("/api/sessions/sync")
    def sessions_sync(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """File what is new. `launch: true` is the launch sync - which, the
        first time 2.4 runs, reads every log once more for the pictures the
        user showed Claude before Sijil kept them."""
        only = payload.get("only")
        rescan = bool(payload.get("rescan", False))
        settings = db.settings()
        backfill = bool(payload.get("launch")) and not (settings["media_backfilled"]
                                                        and settings["prompts_full"]
                                                        and settings["steps_read"]
                                                        and settings["messages_read"])
        started = time.time()

        def progress(phase: str, done: int, total: int, label: str) -> None:
            sync_state["progress"] = {"running": phase != "done", "phase": phase, "done": done,
                                      "total": total, "label": label, "started": started,
                                      "backfill": backfill}

        progress("start", 0, 0, "")
        try:
            result = sessions.sync(db, only=[str(c) for c in only] if only else None,
                                   create_missing=bool(payload.get("create_missing", True)),
                                   rescan_all=rescan or backfill, progress=progress)
        finally:
            sync_state["progress"] = {**sync_state["progress"], "running": False}
        note_filed(result)
        if backfill and not result.get("error"):
            db.set_settings({"media_backfilled": True, "prompts_full": True, "steps_read": True,
                             "messages_read": True})
        try:
            kept = pad_auto_keep()
        except Exception:  # noqa: BLE001 - keeping files must never fail a sync
            kept = 0
        return {**result, "backfill": backfill, "pad_kept": kept}

    @app.get("/api/sessions/progress")
    def sessions_progress() -> dict[str, Any]:
        return sync_state["progress"]

    @app.post("/api/projects/{project_id}/sync")
    def sync_project(project_id: int, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Re-read just the Claude folders that feed one project - cheap enough
        to be a button in its header."""
        cwds = [row["cwd"] for row in db.session_links().values()
                if row["project_id"] == project_id and row["linked"]]
        if not cwds:
            return {"created": 0, "updated": 0, "linked": False, "workspaces": []}
        result = sessions.sync(db, only=cwds, create_missing=False,
                               rescan_all=bool(payload.get("rescan", False)))
        note_filed(result)
        return {**result, "linked": True}

    @app.post("/api/sessions/forget-deletions")
    def sessions_forget(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Let deleted responses be filed again. Only ever a button press."""
        return {"forgotten": db.forget_tombstones(str(payload.get("prefix") or ""))}

    @app.patch("/api/sessions/link")
    def sessions_link(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        cwd = (payload.get("cwd") or "").strip()
        if not cwd:
            raise HTTPException(400, "Which workspace?")
        project_id = payload.get("project_id")
        return sessions.set_link(
            db, cwd, project_id=int(project_id) if project_id not in (None, "") else None,
            linked=bool(payload.get("linked", True)), label=payload.get("label", ""))

    # ── claude-mem ──────────────────────────────────────────────────────────
    @app.get("/api/claude-mem")
    def claude_mem(project_id: int, kind: str = "summaries", q: str = "",
                   before: int = 0) -> dict[str, Any]:
        """What claude-mem noted about a project. It names a project after the
        folder Claude ran in, so the project's linked Claude folders give its
        names there - its own name too, for one never linked."""
        project = db.project(project_id)
        if not project:
            raise HTTPException(404, "That project is gone.")
        links = db.session_links().values()

        def names_of(pid: int, name: str) -> set[str]:
            return {Path(r["cwd"]).name for r in links if r["project_id"] == pid and r["cwd"]} | {name}

        names = names_of(project_id, project["name"])
        others: dict[str, list[str]] = {"sessions": [], "cwds": [], "mine": []}
        for other in db.projects(include_archived=True):
            if other["id"] == project_id or not names & names_of(other["id"], other["name"]):
                continue
            others["cwds"] += [r["cwd"] for r in links if r["project_id"] == other["id"] and r["cwd"]]
            others["sessions"] += db.claude_sessions(other["id"])
        if others["cwds"]:
            others["mine"] = db.claude_sessions(project_id)
        own = [r["cwd"] for r in links if r["project_id"] == project_id and r["cwd"]]
        return claudemem.read(sorted(n for n in names if n), kind=kind, q=q, before=before,
                              own=own, others=others)

    # ── Docs & memory ───────────────────────────────────────────────────────
    def known_dirs() -> list[dict[str, Any]]:
        names = {p["id"]: p["name"] for p in db.projects(include_archived=True)}
        return [{"cwd": row["cwd"], "project_id": row["project_id"] or 0,
                 "project_name": names.get(row["project_id"] or 0, "")}
                for row in db.session_links().values() if row["cwd"]]

    @app.get("/api/memory")
    def memory_survey() -> dict[str, Any]:
        """Claude's memory and each project's markdown, as they are on disk now.
        None of it is stored: the files change underneath us, and a copy here
        would be a stale second truth."""
        return memory.survey(known_dirs())

    @app.get("/api/memory/search")
    def memory_search(q: str = "") -> dict[str, Any]:
        return memory.search(q, known_dirs())

    @app.get("/api/memory/file")
    def memory_file(path: str = Query(...)) -> dict[str, Any]:
        try:
            return memory.read(path, [d["cwd"] for d in known_dirs()])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ── backup & restore ────────────────────────────────────────────────────
    @app.get("/api/backups")
    def backups() -> dict[str, Any]:
        return {"items": db.backups(), "folder": str(db.path.parent / "backups"),
                "db_path": str(db.path), "db_bytes": db.stats()["db_bytes"]}

    @app.post("/api/backups")
    def backup_now(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """A snapshot into the backups folder, or - `choose` - wherever the
        user says, through the window's own save dialog."""
        if payload.get("choose"):
            suggested = f"sijil_{time.strftime('%Y-%m-%d')}.db"
            picked = save_file_dialog(suggested, ("Sijil database (*.db)",)) if save_file_dialog else ""
            if picked is None:
                return {"cancelled": True}
            if picked:
                return {"cancelled": False, "path": str(db.backup("manual", Path(picked)))}
        return {"cancelled": False, "path": str(db.backup("manual"))}

    @app.post("/api/backups/restore")
    def restore(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        path = str(payload.get("path") or "").strip()
        if not path:
            picked = open_file_dialog() if open_file_dialog else None
            if not picked:
                return {"cancelled": True}
            path = picked[0]
        try:
            restored = db.restore(Path(path))
            mcpapi.sync_off(db)
            return {"cancelled": False, **restored}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ── export ──────────────────────────────────────────────────────────────
    def _filename(text: str, fallback: str) -> str:
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text).strip(" .")[:80]
        return name or fallback

    # What a place's export can hold (3.9). 3.8 and before wrote the notes and
    # one responses.md, and the menu item read as "export the notes".
    _EXPORT_PARTS = ("notes", "history", "todos", "commands", "media")

    def _export_rows(owner: Optional[int]) -> dict[str, Any]:
        """Everything an export of `owner` would write, read once - for the
        sheet's counts and for the export itself."""
        turns = (db.responses(project_id=owner, sort="oldest", limit=100000)["items"]
                 if owner else [])
        return {"notes": db.notes(project_id=owner, limit=100000, full=True)["items"],
                "archived": db.notes(project_id=owner, archived=True, limit=100000, full=True)["items"],
                "turns": turns, "todos": db.todos(project_id=owner), "commands": db.commands(owner),
                "groups": db.command_groups(owner), "media": db.media_items(project_id=owner)["items"]}

    @app.get("/api/export/plan")
    def export_plan(project_id: int = 0) -> dict[str, Any]:
        """How much each part of an export holds, for the sheet."""
        return db.export_counts(_owner(project_id))

    def _unique(name: str, used: set[str]) -> str:
        base, n = name, 2
        while name.lower() in used:
            name = f"{base} ({n})"
            n += 1
        used.add(name.lower())
        return name

    def _stamp(at: float, fmt: str = "%Y-%m-%d %H:%M") -> str:
        return time.strftime(fmt, time.localtime(at)) if at else ""

    def _turn_marks(row: dict[str, Any]) -> str:
        return " · ".join(f"#{t}" for t in row.get("tags") or [])

    def _export_history(turns: list[dict[str, Any]], project_name: str, folder: Path) -> int:
        """One Markdown file per Claude session, its turns in order: what was
        asked, quoted, and what Claude answered. A file per session reads
        like the conversation it was; one file of every turn did not."""
        by_session: dict[str, list[dict[str, Any]]] = {}
        for row in turns:
            by_session.setdefault(row.get("session_id") or "", []).append(row)
        used: set[str] = set()
        folder.mkdir(parents=True, exist_ok=True)
        for sid, rows in by_session.items():
            info = (db.claude_session(sid) if sid else None) or {}
            title = (info.get("title") or rows[0].get("session") or "Untitled session") if sid \
                else "Not from a Claude session"
            first, last = rows[0]["occurred_at"], rows[-1]["occurred_at"]
            models = sorted({r.get("model") or "" for r in rows} - {""})
            about = [project_name, _stamp(first) + (f" → {_stamp(last)}" if last - first > 600 else ""),
                     f"{len(rows)} turn{'' if len(rows) == 1 else 's'}", ", ".join(models),
                     info.get("branch") or ""]
            lines = [f"# {title}", "", " · ".join(x for x in about if x), ""]
            if sid:
                lines += [f"Claude session `{sid}`", ""]
            for row in rows:
                lines += ["---", "", f"## {_stamp(row['occurred_at'])}", ""]
                marks = _turn_marks(row)
                if marks:
                    lines += [f"*{marks}*", ""]
                if row["prompt"]:
                    lines += ["> " + row["prompt"].strip().replace("\n", "\n> "), ""]
                lines += [row["body"].strip(), ""]
            name = _unique(_filename(f"{_stamp(first, '%Y-%m-%d %H%M')} {title}"[:90], "session"), used)
            textfile.write(folder / f"{name}.md", clean_text("\n".join(lines)))
        return len(turns)

    def _export_todos(todos: list[dict[str, Any]], heading: str, path: Path) -> int:
        """A checklist, open first: a todo's first line is the item, the rest
        its details, indented under it."""
        lines = [f"# {heading} - todos", ""]
        for label, done in (("Open", False), ("Done", True)):
            rows = [t for t in todos if bool(t["done"]) == done]
            if not rows:
                continue
            lines += [f"## {label}", ""]
            for t in rows:
                head, _, rest = (t["text"] or "").strip().partition("\n")
                when = f" *(done {_stamp(t['done_at'], '%Y-%m-%d')})*" if done and t.get("done_at") else ""
                lines.append(f"- [{'x' if done else ' '}] {head.strip()}{when}")
                if rest.strip():
                    lines += [f"      {more}" if more.strip() else "" for more in rest.strip("\n").split("\n")]
            lines.append("")
        textfile.write(path, clean_text("\n".join(lines)))
        return len(todos)

    def _export_commands(rows: list[dict[str, Any]], groups: list[dict[str, Any]],
                         heading: str, path: Path) -> int:
        """The saved commands by group, each in a block that can be copied
        whole, with the folder it runs in."""
        names = {g["id"]: g["name"] for g in groups}
        lines = [f"# {heading} - commands", ""]
        for gid in (None, *names):
            mine = [c for c in rows if (c.get("group_id") if c.get("group_id") in names else None) == gid]
            if not mine:
                continue
            if gid is not None:
                lines += [f"## {names[gid]}", ""]
            for c in mine:
                title = c["title"] or first_line(c["body"], 80) or "Command"
                lines += [f"### {title}", ""]
                if (c.get("description") or "").strip().lower() not in ("", title.strip().lower()):
                    lines += [c["description"].strip(), ""]
                if c.get("cwd"):
                    lines += [f"In `{c['cwd']}`", ""]
                fence = "" if c.get("kind") == "file" else \
                    {"powershell": "powershell", "cmd": "bat"}.get(c.get("shell") or "", "bash")
                lines += [f"```{fence}", c["body"].rstrip(), "```", ""]
        textfile.write(path, clean_text("\n".join(lines)))
        return len(rows)

    def _export_media(rows: list[dict[str, Any]], heading: str, folder: Path) -> int:
        """The pictures as files, and pictures.md showing each with its title
        and caption."""
        folder.mkdir(parents=True, exist_ok=True)
        used: set[str] = set()
        lines = [f"# {heading} - pictures", ""]
        written = 0
        for m in rows:
            found = media.file_for(m["sha"], m["ext"])
            if not found:
                continue
            stem = _stamp(m["occurred_at"], "%Y-%m-%d %H%M") or f"picture-{m['id']}"
            name = _unique(_filename(f"{stem} {m['title']}".strip(), f"picture-{m['id']}"), used)
            shutil.copy2(found, folder / f"{name}{m['ext']}")
            lines += [f"## {m['title'] or stem}", "", f"![{m['title']}](<{folder.name}/{name}{m['ext']}>)", ""]
            if m.get("caption"):
                lines += [m["caption"].strip(), ""]
            written += 1
        textfile.write(folder.parent / "pictures.md", clean_text("\n".join(lines)))
        return written

    @app.post("/api/export")
    def export(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """A project - or General - as a folder of files to open anywhere.

        `parts` picks what goes in (all of them when absent): every note as
        its own file, in a folder per note folder, with its pictures beside
        it; History as a file per Claude session; the todos as a checklist;
        the saved commands; the Media tab's pictures. The server writes the
        files because the webview has no download manager - an `<a download>`
        does nothing. Nothing in the notebook changes.
        """
        owner = _owner(payload.get("project_id"))
        project = db.project(owner) if owner else None
        heading = project["name"] if project else "General"
        parts = [x for x in (payload.get("parts") or _EXPORT_PARTS) if x in _EXPORT_PARTS]
        if not owner and "history" in parts:
            parts.remove("history")
        if not parts:
            raise HTTPException(400, "Choose at least one thing to export.")
        stem = slugify(project["name"]) if project else "general"
        picked = open_folder_dialog() if open_folder_dialog else ""
        if picked is None and open_folder_dialog:
            return {"cancelled": True}
        base = Path(picked) if picked else EXPORT_DIR
        day = time.strftime("%Y-%m-%d")
        target = base / f"sijil-{stem}-{day}"
        n = 2
        while target.exists():
            target = base / f"sijil-{stem}-{day} ({n})"
            n += 1
        rows = _export_rows(owner)
        out: dict[str, int] = {}
        try:
            target.mkdir(parents=True)
            if "notes" in parts:
                written = 0
                # Archived notes too, apart: "done with it" is not "do not
                # want it back".
                for group, under in ((rows["notes"], target / "notes"),
                                     (rows["archived"], target / "notes" / "Archived")):
                    used: dict[str, set[str]] = {}
                    for row in group:
                        folder = under / _filename(row.get("folder_name") or "", "Notes")
                        folder.mkdir(parents=True, exist_ok=True)
                        title = row["title"] or first_line(row["body"], 60)
                        name = _unique(_filename(title, f"note-{row['id']}"), used.setdefault(str(folder), set()))
                        try:
                            _export_note(row, None, folder, name)
                        except textfile.FileProblem:
                            continue
                        written += 1
                out["notes"] = written
            if "history" in parts:
                out["history"] = _export_history(rows["turns"], heading, target / "sessions")
            if "todos" in parts and rows["todos"]:
                out["todos"] = _export_todos(rows["todos"], heading, target / "todos.md")
            if "commands" in parts and rows["commands"]:
                out["commands"] = _export_commands(rows["commands"], rows["groups"], heading, target / "commands.md")
            if "media" in parts and rows["media"]:
                out["media"] = _export_media(rows["media"], heading, target / "pictures")
        except (textfile.FileProblem, OSError) as exc:
            raise HTTPException(400, f"Could not write the export: {exc}") from exc
        # `notes` and `responses` are 3.8's answer, for a page still open.
        return {"cancelled": False, "path": str(target), "written": out,
                "notes": out.get("notes", 0), "responses": out.get("history", 0)}

    # ── desktop integration ─────────────────────────────────────────────────
    @app.post("/api/reveal")
    def reveal(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Open a path in the file manager - a folder opened, a file selected
        inside its folder. Never raises into the UI."""
        target = Path(payload.get("path") or db.path).expanduser()
        folder = target if target.is_dir() else target.parent
        if not folder.exists():
            return {"ok": False, "error": f"{folder} is no longer there."}
        try:
            with children.plain():
                if sys.platform == "win32" and target.is_file():
                    # One string, not a list: Explorer parses its own command
                    # line, and the quotes have to sit exactly here.
                    subprocess.Popen(f'explorer /select,"{target}"')  # noqa: S602
                elif sys.platform == "win32":
                    os.startfile(str(folder))  # noqa: S606 - a user-initiated action
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", str(folder)])
                else:
                    subprocess.Popen(["xdg-open", str(folder)])
            return {"ok": True, "path": str(folder)}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    @app.post("/api/files/open")
    def open_file(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Open a project doc or memory file in the app Windows uses for it.
        Held to the same paths the Docs and Memory tabs may read."""
        try:
            target = memory.read(str(payload.get("path") or ""),
                                 [d["cwd"] for d in known_dirs()], read_text=False)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            with children.plain():
                if sys.platform == "win32":
                    os.startfile(target["path"])  # noqa: S606 - a user-initiated action
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", target["path"]])
        except OSError as exc:
            raise HTTPException(400, f"Could not open {target['name']}: {exc}") from exc
        return {"ok": True}

    @app.exception_handler(Exception)
    def unhandled(_request, exc: Exception) -> JSONResponse:  # noqa: ANN001
        # The frontend shows `detail` verbatim, so it has to read like a
        # sentence rather than like a stack trace.
        return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})

    # Claude Code sessions, through SijilMCP (3.11): `instance_token` is the
    # token instance.json carries, and `told` tells the windows what changed.
    mcpapi.register(app, db, instance_token or (lambda: ""), told)
    # Claude Code's own settings, read and changed (3.15).
    claudeapi.register(app, db)

    return app
