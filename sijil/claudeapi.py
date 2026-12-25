"""The routes behind Claude's settings (3.15): what Claude Code is set to, here
or everywhere; the few things Sijil changes; what changed and when; and the
folders that are gone. `claudeconf` does the reading and the writing.

A request names a folder, and only one a project is linked to - or none, for
everywhere. Every change answers with the whole view again, read back from
disk: what the page shows is what the files say, not what was asked.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import Body, FastAPI, HTTPException

from . import children, claudeconf, cleanup, mcpapi, projectsapi
from .claudeconf import EditProblem, norm

# How often the files are looked at for changes nobody told Sijil about.
LOOK_EVERY = 60


def register(app: FastAPI, db: Any) -> None:
    looking = threading.Lock()
    # path -> (size, mtime) when last looked at: an unchanged file is not read.
    seen: dict[str, tuple[int, int]] = {}

    # ── the folders ─────────────────────────────────────────────────────────
    def folders() -> list[dict[str, Any]]:
        """The folders of the user's projects that are there, by name."""
        projects = {p["id"]: p for p in db.projects(include_archived=True)}
        out = []
        for row in db.session_links().values():
            project = projects.get(row["project_id"] or 0)
            if project and row["linked"] and row["cwd"] and Path(row["cwd"]).is_dir():
                out.append({"folder": row["cwd"], "project_id": project["id"], "name": project["name"],
                            "color": project["color"], "archived": bool(project.get("archived"))})
        names = [f["name"] for f in out]
        for f in out:
            if names.count(f["name"]) > 1:
                f["name"] += f" · {Path(f['folder']).name}"
        return sorted(out, key=lambda f: f["name"].lower())

    def folder_asked(value: Any) -> str:
        folder = str(value or "").strip()
        if folder and norm(folder) not in {norm(f["folder"]) for f in folders()}:
            raise HTTPException(404, "That folder is not one of your projects', or is not there any more.")
        return folder

    # ── what changed ────────────────────────────────────────────────────────
    def look(by_sijil: bool = False) -> None:
        """Compare every settings file with how it was last time, and keep
        the differences. The first sight of a file is where it starts from."""
        with looking:
            for f in claudeconf.watched([x["folder"] for x in folders()]):
                path = Path(f["path"])
                try:
                    stat = path.stat()
                    mark, at = (stat.st_size, stat.st_mtime_ns), stat.st_mtime
                except OSError:
                    # A folder unplugged with its drive has lost nothing.
                    if f["folder"] and not Path(f["folder"]).is_dir():
                        continue
                    mark, at = (-1, 0), time.time()
                if seen.get(f["path"]) == mark:
                    continue
                read = claudeconf.load(path)
                if not read["ok"]:
                    continue            # half written: the next look has it
                before = db.claude_picture(f["path"])
                after = claudeconf.picture(f["kind"], read["data"])
                seen[f["path"]] = mark
                if before is None:
                    db.claude_changed(f["path"], after, [])
                    continue
                if before == after:
                    continue
                changes = []
                for c in claudeconf.differences(before, after):
                    keys = json.loads(c["key"])
                    folder = keys[1] if f["kind"] == "claude" and keys[:1] == ["projects"] else f["folder"]
                    changes.append({**c, "at": at, "kind": f["kind"], "folder": os.path.normpath(folder) if folder else "",
                                    "by_sijil": by_sijil})
                db.claude_changed(f["path"], after, changes)

    def keep_looking() -> None:
        while True:
            try:
                look()
            except Exception:  # noqa: BLE001 - a file in the way must not end the watch
                pass
            time.sleep(LOOK_EVERY)

    threading.Thread(target=keep_looking, name="sijil-claude-settings", daemon=True).start()

    def change(act: Callable[[], Any]) -> None:
        """Make a change: what others changed until now is kept as theirs,
        then Sijil's own as Sijil's."""
        look()
        try:
            act()
        except EditProblem as exc:
            raise HTTPException(409, f"That was not changed: {exc}.") from exc
        except OSError as exc:
            raise HTTPException(409, f"That was not changed: {exc.strerror or exc}.") from exc
        finally:
            look(by_sijil=True)

    def models() -> list[str]:
        """The models that answered in the last 30 days, the most first."""
        rows = db.top_models(None, True, time.time() - 30 * 86400, limit=30)
        return [r["model"] for r in sorted(rows, key=lambda r: -r["recent"]) if r["recent"]]

    # ── the view ────────────────────────────────────────────────────────────
    def view(folder: str) -> dict[str, Any]:
        files = claudeconf.layers(folder)
        claude = claudeconf.load(claudeconf.claude_json())
        plugins = claudeconf.plugins_view(folder, files)
        known = folders()
        mcp = claudeconf.mcp_view(folder, files, plugins, claude, known)
        mine = claudeconf.target(folder)
        broken = [{"file": which, "path": f["path"], "error": f["error"]} for which, f in files if not f["ok"]]
        return {
            "folder": folder, "folders": known, "writes": mine,
            "files": [{"file": which, "path": f["path"], "exists": f["exists"]} for which, f in files],
            "broken": broken, "view_only": any(b["file"] == mine for b in broken),
            **claudeconf.settings_view(folder, files, models()), "mcp": mcp,
            "plugins": [{**p, "servers": sorted(p["servers"])} for p in plugins],
            "skills": claudeconf.skills_view(folder, files), "agents": claudeconf.agents_view(folder, files),
        }

    @app.get("/api/claude/config")
    def claude_config(folder: str = "") -> dict[str, Any]:
        return view(folder_asked(folder))

    @app.post("/api/claude/config/set")
    def claude_set(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """One setting; `value` null goes back to what applies without it."""
        folder = folder_asked(payload.get("folder"))
        change(lambda: claudeconf.set_setting(folder, str(payload.get("key") or ""), payload.get("value")))
        return view(folder)

    @app.post("/api/claude/config/mcp")
    def claude_mcp(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Switch a server on or off, in one folder or in several; `folder`
        is the one on screen."""
        name, on = str(payload.get("name") or ""), bool(payload.get("on"))
        where = [folder_asked(f) for f in payload.get("folders") or []]
        if not name or not where or not all(where):
            raise HTTPException(400, "Which server, and where?")

        change(lambda: claudeconf.set_mcp(where, name, on))
        return view(folder_asked(payload.get("folder")))

    @app.post("/api/claude/config/mcp/remove")
    def claude_mcp_remove(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Take a server out altogether, by Claude Code's own command - it
        forgets the sign-in as well."""
        folder = folder_asked(payload.get("folder"))
        name, scope = str(payload.get("name") or ""), str(payload.get("scope") or "")
        if scope not in ("user", "local", "project") or (scope != "user" and not folder):
            raise HTTPException(400, "That server is not one Sijil can take out.")
        known = {s["name"] for s in view(folder)["mcp"]["servers"] if s["source"] == scope}
        if name not in known:
            raise HTTPException(404, "That server is not there any more.")
        look()
        done = mcpapi._run_claude(["mcp", "remove", "-s", scope, "--", name], cwd=folder or str(Path.home()))
        if done.returncode:
            said = claudeconf.scrub((done.stderr or done.stdout or "").strip())[:300]
            raise HTTPException(409, f"Claude Code could not take it out: {said or 'it did not say why'}")
        look(by_sijil=True)
        return view(folder)

    @app.post("/api/claude/config/plugin")
    def claude_plugin(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        folder = folder_asked(payload.get("folder"))
        on = payload.get("on")
        change(lambda: claudeconf.set_plugin(folder, str(payload.get("id") or ""), None if on is None else bool(on)))
        return view(folder)

    @app.post("/api/claude/config/skill")
    def claude_skill(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        folder = folder_asked(payload.get("folder"))
        change(lambda: claudeconf.set_skill(folder, str(payload.get("name") or ""), payload.get("state")))
        return view(folder)

    @app.post("/api/claude/config/agent")
    def claude_agent(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        folder = folder_asked(payload.get("folder"))
        change(lambda: claudeconf.set_agent(folder, str(payload.get("name") or ""), bool(payload.get("on"))))
        return view(folder)

    @app.post("/api/claude/config/open")
    def claude_open_file(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """A settings file, in the app Windows opens it with."""
        folder, which = folder_asked(payload.get("folder")), str(payload.get("file") or "")
        paths = {w: f["path"] for w, f in claudeconf.layers(folder)}
        if which not in paths or not Path(paths[which]).is_file():
            raise HTTPException(404, "That file is not there.")
        try:
            with children.plain():
                if sys.platform == "win32":
                    os.startfile(paths[which])  # noqa: S606 - a user-initiated action
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", paths[which]])
        except OSError as exc:
            raise HTTPException(400, f"Could not open it: {exc.strerror or exc}") from exc
        return {"ok": True}

    # ── what changed, shown and put back ────────────────────────────────────
    @app.get("/api/claude/changes")
    def claude_changes(folder: str = "", limit: int = 200) -> dict[str, Any]:
        """Newest first; a folder's own, or all of them."""
        folder = folder_asked(folder)
        look()
        names = {norm(f["folder"]): f["name"] for f in folders()}
        out = []
        for row in db.claude_changes():
            if folder and norm(row["folder"]) != norm(folder):
                continue
            row["keys"] = json.loads(row.pop("key"))
            row["place"] = names.get(norm(row["folder"]), "") if row["folder"] else ""
            row["can_undo"] = (row["kind"] != "plugins" and bool(row["keys"])
                               and claudeconf.stored_value(row["old"])[0] and claudeconf.stored_value(row["new"])[0])
            out.append(row)
        return {"items": out[:max(1, min(limit, 1000))], "total": len(out)}

    @app.post("/api/claude/changes/{change_id}/undo")
    def claude_undo(change_id: int) -> dict[str, Any]:
        """Put one value back as it was - if it is still what it became."""
        row = db.claude_change(change_id)
        if not row:
            raise HTTPException(404, "That change is not kept any more.")
        keys = json.loads(row["key"])
        allowed = {norm(f["path"]): f["kind"] for f in claudeconf.watched([x["folder"] for x in folders()])}
        if allowed.get(norm(row["path"])) != row["kind"] or row["kind"] == "plugins" or not keys:
            raise HTTPException(400, "That one cannot be put back from here.")
        known, old = claudeconf.stored_value(row["old"])
        if not known or not claudeconf.stored_value(row["new"])[0]:
            raise HTTPException(400, "Part of that value is hidden - Sijil does not keep keys and passwords - so it cannot put it back.")
        path = Path(row["path"])
        now = claudeconf.picture(row["kind"], claudeconf.load(path)["data"]).get(row["key"])
        if now != row["new"]:
            raise HTTPException(409, "It has changed again since. Put back the newer change first.")
        change(lambda: claudeconf.save_file(path, keys, old))
        return {"ok": True}

    # ── folders that are gone ───────────────────────────────────────────────
    def gone() -> list[dict[str, Any]]:
        projects = {p["id"]: p for p in db.projects(include_archived=True)}
        out = claudeconf.gone(db.session_links(), db.settings().get("gone_folders") or [])
        noted = cleanup.noted([g["path"] for g in out], db)
        for g in out:
            project = projects.get(g["project_id"] or 0)
            mem = noted.get(norm(g["path"])) or {}
            g["project"] = project["name"] if project else ""
            g["noted"] = mem.get("observations", 0) + mem.get("summaries", 0)
        return out

    def one_gone(path: str) -> dict[str, Any]:
        found = next((g for g in gone() if norm(g["path"]) == norm(path)), None)
        if not found:
            raise HTTPException(404, "Nothing is kept about that folder any more, or it is back.")
        if found["away"]:
            raise HTTPException(409, "Its drive is not connected, so it may not be gone.")
        return found

    @app.get("/api/claude/gone")
    def claude_gone() -> dict[str, Any]:
        return {"items": gone()}

    @app.get("/api/claude/gone/parts")
    def claude_gone_parts(path: str) -> dict[str, Any]:
        """What is kept about one folder that is gone, to look at first."""
        return {"parts": cleanup.look(one_gone(path), db)}

    @app.post("/api/claude/gone/clean")
    def claude_clean(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Delete the chosen parts of what is kept about one folder."""
        path, parts = str(payload.get("path") or ""), [str(p) for p in payload.get("parts") or []]
        if not parts:
            raise HTTPException(400, "Nothing was chosen.")
        look()
        item = one_gone(path)
        problems = cleanup.clean(item, parts, db)
        look(by_sijil=True)
        # Looked at again: what is left, and whether the list must remember
        # the folder itself to name it next time.
        item = {**item, "linked": any(norm(c) == norm(path) and r["linked"] for c, r in db.session_links().items())}
        if item["project_id"] and not db.project(item["project_id"]):
            item["project_id"] = None
        left = cleanup.look(item, db)
        kept = cleanup.remember(item["path"], any(p["key"] not in cleanup.OWN for p in left),
                                db.settings().get("gone_folders") or [])
        if kept is not None:
            db.set_settings({"gone_folders": kept})
        return {"problems": problems, "items": gone(), "parts": left}

    # Claude projects and Health check (3.19) read the same folders.
    projectsapi.register(app, db, folders, gone, look)
