"""The routes behind Tools › Claude projects and Tools › Health check (3.19).
`relocate` does the moving and copying, `checkup` the looking."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import Body, FastAPI, HTTPException

from . import checkup, children, cleanup, relocate
from .claudeconf import EditProblem, norm


def register(app: FastAPI, db: Any, folders: Callable[[], list[dict[str, Any]]],
             gone: Callable[[], list[dict[str, Any]]], look: Callable[..., None]) -> None:
    """`folders`, `gone` and `look` are `claudeapi`'s: the projects' folders,
    the ones that are not there, and the watch on Claude Code's files."""
    # What the last search found for a move: only those files are rewritten.
    found: dict[tuple[str, str], set[str]] = {}

    def asked(payload: dict[str, Any]) -> tuple[str, str, str]:
        action = str(payload.get("action") or "move")
        if action not in ("move", "copy"):
            raise HTTPException(400, "Move or copy?")
        return action, relocate.tidy(str(payload.get("old") or "")), relocate.tidy(str(payload.get("new") or ""))

    # ── move or copy ────────────────────────────────────────────────────────
    @app.get("/api/move/folders")
    def move_folders() -> dict[str, Any]:
        """What can be moved or copied: the projects' folders, and the ones
        that are gone - moved by hand, perhaps."""
        here = [{"path": f["folder"], "name": f["name"], "color": f["color"], "gone": False} for f in folders()]
        lost = [{"path": g["path"], "name": g["project"] or Path(g["path"]).name, "color": "", "gone": True}
                for g in gone() if not g["away"]]
        return {"items": [*here, *lost]}

    @app.post("/api/move/plan")
    def move_plan(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        action, old, new = asked(payload)
        return relocate.plan(db, action, old, new)

    @app.post("/api/move/mentions")
    def move_mentions(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """The files that name the folder: read from disk, so asked apart."""
        _, old, new = asked(payload)
        if relocate._refuse_paths(old, new):
            raise HTTPException(400, "Choose both folders.")
        answer = relocate.mentions(db, old, new)
        found.clear()
        found[norm(old), norm(new)] = {i["path"] for i in answer["items"]}
        return answer

    @app.post("/api/move/apply")
    def move_apply(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        action, old, new = asked(payload)
        files = [str(f) for f in payload.get("files") or []] if action == "move" else []
        if not set(files) <= found.get((norm(old), norm(new)), set()):
            raise HTTPException(409, "The list of files is an old one. Look again.")
        look()
        try:
            return relocate.apply(db, action, old, new, [str(p) for p in payload.get("parts") or []], files)
        except relocate.MoveProblem as exc:
            raise HTTPException(409, str(exc)) from exc
        finally:
            look(by_sijil=True)

    @app.get("/api/move/runs")
    def move_runs() -> dict[str, Any]:
        return {"items": relocate.runs()[:50]}

    @app.post("/api/move/runs/{run_id}/undo")
    def move_undo(run_id: str) -> dict[str, Any]:
        look()
        try:
            left = relocate.undo(run_id)
        except (relocate.MoveProblem, EditProblem) as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(409, f"Not all of it could be taken back: {exc.strerror or exc}.") from exc
        finally:
            look(by_sijil=True)
        return {"left": left, "items": relocate.runs()[:50]}

    # ── projects with no folder ─────────────────────────────────────────────
    def homeless() -> list[dict[str, Any]]:
        """The projects no folder that is still there feeds, the emptiest first."""
        links: dict[int, list[str]] = {}
        for cwd, row in db.session_links().items():
            if row["project_id"] and cwd:
                links.setdefault(int(row["project_id"]), []).append(cwd)
        lost = {norm(g["path"]) for g in gone()}
        out = []
        for p in db.projects(include_archived=True):
            mine = links.get(p["id"], [])
            if any(cleanup._there(cwd) for cwd in mine):
                continue
            counts = db.export_counts(p["id"])
            holds = {k: counts[k] for k in ("history", "notes", "todos", "commands", "media")}
            out.append({"id": p["id"], "name": p["name"], "color": p["color"], "holds": holds,
                        "total": sum(holds.values()), "last_activity": p.get("last_activity") or 0,
                        "gone": next((cwd for cwd in mine if norm(cwd) in lost), ""), "folders": mine})
        return sorted(out, key=lambda p: (p["total"], p["name"].lower()))

    @app.get("/api/projects-without-folder")
    def projects_without_folder() -> dict[str, Any]:
        return {"items": homeless()}

    # ── health check ────────────────────────────────────────────────────────
    def findings() -> list[dict[str, Any]]:
        return checkup.look(folders(), sum(1 for g in gone() if not g["away"]),
                            sum(1 for p in homeless() if not p["total"]))

    def one(path: Any, fix: Optional[str] = None) -> Path:
        """Only a file the check itself names, and a fix it offered."""
        for f in findings():
            if f["path"] and norm(f["path"]) == norm(str(path or "")) and (not fix or (f["fix"] or {}).get("key") == fix):
                return Path(f["path"])
        raise HTTPException(404, "That is not in the list any more. Look again.")

    @app.get("/api/checkup")
    def check_up() -> dict[str, Any]:
        return {"items": findings(), "projects": len(folders())}

    @app.post("/api/checkup/fix")
    def check_up_fix(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        if payload.get("fix") != "slashes":
            raise HTTPException(400, "Sijil has no fix for that.")
        file = one(payload.get("path"), "slashes")
        look()
        try:
            checkup.fix_slashes(file)
        except (EditProblem, OSError) as exc:
            raise HTTPException(409, f"That was not changed: {getattr(exc, 'strerror', None) or exc}.") from exc
        finally:
            look(by_sijil=True)
        return {"items": findings(), "projects": len(folders())}

    @app.post("/api/checkup/open")
    def check_up_open(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        file = one(payload.get("path"))
        try:
            with children.plain():
                if sys.platform == "win32":
                    os.startfile(file)  # noqa: S606 - a user-initiated action
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(file)])
        except OSError as exc:
            raise HTTPException(400, f"Could not open it: {exc.strerror or exc}") from exc
        return {"ok": True}
