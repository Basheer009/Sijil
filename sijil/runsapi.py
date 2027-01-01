"""The routes of a todo given to Claude (4.0), and the watch on those at work.
`runs` does the asking."""

from __future__ import annotations

import contextlib
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import Body, FastAPI, HTTPException

from . import claudecli, commands, gitstate, media, runs, sessions
from . import notify as notices

EVERY = 3.0
# Asked of Claude Code although nothing seems to have changed.
AT_LEAST = 30.0
# A run that ended is given this long for its last words to reach the log.
LAST_WORDS = 20.0


class Keeper:
    """Follows the open runs, and only while there are any. Each look reads
    Claude Code's small per-session files; `claude` itself is asked only when
    one of them changed, and now and then."""

    def __init__(self, db: Any, told: Optional[Callable[[dict[str, Any]], None]] = None,
                 notify: Optional[Callable[[notices.Notice], None]] = None) -> None:
        self.db, self.told, self.notify = db, told, notify
        self.lock = threading.RLock()
        self.thread: Optional[threading.Thread] = None
        self.seen: dict[int, tuple[Any, float]] = {}      # run id -> its file's state, when asked
        self.ended: dict[int, float] = {}                 # run id -> when it was first seen ended

    def wake(self) -> None:
        with self.lock:
            if (self.thread and self.thread.is_alive()) or not self.db.open_runs():
                return
            self.thread = threading.Thread(target=self._watch, name="sijil-runs", daemon=True)
            self.thread.start()

    def _watch(self) -> None:
        while True:
            try:
                with self.lock:
                    if not self.look():
                        self.thread = None
                        return
            except sqlite3.ProgrammingError:
                return                                     # the notebook was closed
            except Exception:  # noqa: BLE001 - the next look may do better
                pass
            time.sleep(EVERY)

    def look(self) -> bool:
        """One look at every open run. False when none is open any more."""
        with self.lock:
            open_runs = self.db.open_runs()
            if not open_runs:
                self.seen.clear()
                self.ended.clear()
                return False
            live = {s["session_id"]: (s["status"], s["waiting_for"], s["updated_at"]) for s in sessions.live_sessions()}
            now = time.time()
            news = []
            for run in open_runs:
                sign = (live.get(run["session_id"]), run["asked_at"])
                was, at = self.seen.get(run["id"], (None, 0.0))
                if sign != was or now - at > AT_LEAST or run["id"] in self.ended:
                    news.append((run, sign))
            if news:
                every = runs.agents()
                for run, sign in news:
                    self.seen[run["id"]] = (sign, now)
                    self.settle(run, every.get(run["job_id"]))
            return bool(self.db.open_runs())

    def settle(self, run: dict[str, Any], row: Optional[dict[str, Any]]) -> None:
        """Write down how a run is now, and say so when it is news."""
        state, waits = runs.state_of(row)
        session_id = str((row or {}).get("sessionId") or "") or run["session_id"]
        news: dict[str, Any] = {"session_id": session_id} if session_id != run["session_id"] else {}
        log = runs.log_of(session_id)
        since = run["asked_at"] - 2
        call = runs.wants(log, since) if log and state in ("asks", "question") else ""
        if state == "asks" or call:
            self.ended.pop(run["id"], None)
            news |= {"state": "asks", "waits": call or waits}
        elif state == "working":
            self.ended.pop(run["id"], None)
            news |= {"state": state, "waits": ""}
        else:
            # Right after a message it can still say how the last one ended;
            # the answer that counts is one given since.
            said, context, failed = runs.answer_in(log, since) if log else ("", 0, False)
            if state == "question" and not said and (run["state"], run["waits"]) == ("asks", ""):
                return                                     # told before, and no word since
            first = self.ended.setdefault(run["id"], time.time())
            if not said and state != "stopped" and time.time() - first < LAST_WORDS:
                return
            self.ended.pop(run["id"], None)
            if state == "question" and not said:
                # Blocked, and nobody can say by what: open it and see.
                self.tell(run, news | {"state": "asks", "waits": ""})
                return
            # An answer that ends by asking the user is an answer, to go on
            # from: it stood at *needs you* without its words, and kept one of
            # the three places (4.0.1).
            if state in ("gone", "question") and said:
                state = "answered"
            news |= {"state": "failed" if failed and state == "answered" else state, "waits": "", "said": said,
                     "context": context, "ended_at": time.time(),
                     "changes": runs.changed(run["worktree"], run["base"]) if run["worktree"] else []}
        self.tell(run, news)

    def tell(self, run: dict[str, Any], news: dict[str, Any]) -> None:
        told = news.get("state") != run["state"] or news.get("waits", "") != run["waits"]
        if told or len(news) > 2:
            self.db.update_run(run["id"], **news)
        if told:
            self.say({**run, **news})

    def say(self, run: dict[str, Any]) -> None:
        if self.told:
            self.told({"kind": "run", "id": run["todo_id"], "project_id": run["project_id"], "action": run["state"],
                       "title": runs.name_of(run["text"])})
        if self.notify and run["state"] != "working" and self.db.settings()["notify"]:
            self.notify(notices.run(run, run["state"], run["waits"]))

    def let_go(self, run: dict[str, Any]) -> None:
        """Off Claude Code's list, beside everything else. Nothing is lost:
        the conversation stays, and a copy with changes too."""
        if not run["job_id"]:
            return

        def work() -> None:
            with contextlib.suppress(Exception):
                runs.forget(run["folder"] if Path(run["folder"]).is_dir() else str(Path.home()), run["job_id"])
            with contextlib.suppress(Exception):
                self.db.update_run(run["id"], job_id="")
        threading.Thread(target=work, name="sijil-run-go", daemon=True).start()


def register(app: FastAPI, db: Any, keeper: Keeper, folder_of: Callable[[Optional[int]], str]) -> None:
    def todo_of(todo_id: int) -> dict[str, Any]:
        row = db.todo(todo_id)
        if not row:
            raise HTTPException(404, "That todo is gone.")
        return row

    def run_of(todo_id: int) -> dict[str, Any]:
        run = todo_of(todo_id)["run"]
        if not run:
            raise HTTPException(404, "That todo was not given to Claude.")
        return run

    def problem(exc: runs.RunProblem) -> HTTPException:
        # 409: the page offers to open Claude there, for the trust question.
        return HTTPException(409 if exc.untrusted else 400, str(exc))

    def place_of(todo: dict[str, Any], asked: Any) -> str:
        """The folder a todo is worked on in: its project's. One without - in
        General, or its project's folder is not here - is worked on in the
        project the user chose in the sheet, and stays where it is (4.0.1)."""
        try:
            return folder_of(todo["project_id"]) or (folder_of(int(asked)) if asked else "")
        except (TypeError, ValueError):
            return ""

    def pictures_of(todo: dict[str, Any]) -> list[dict[str, Any]]:
        out = []
        for link in todo["links"]:
            row = db.media_one(link["id"]) if link["kind"] == "media" else None
            file = media.file_for(row["sha"], row["ext"]) if row else None
            if file:
                out.append({"title": "" if link["title"] == "Image" else link["title"], "path": str(file)})
        return out

    def text_of(payload: dict[str, Any]) -> str:
        text = str(payload.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "Write what Claude should do first.")
        return text

    @app.get("/api/todos/{todo_id}/give")
    def give_plan(todo_id: int, project_id: Optional[int] = None) -> dict[str, Any]:
        """What the sheet shows before anything runs: the words for each way
        of working, the folder - or the projects to choose one from - and what
        is not possible here and why."""
        todo = todo_of(todo_id)
        folder = place_of(todo, project_id)
        places = [] if folder_of(todo["project_id"]) else [
            {"id": p["id"], "name": p["name"]} for p in db.projects() if folder_of(p["id"])]
        cannot = ("" if folder else "This todo is in no project, so there is no folder for Claude to work in."
                  if not todo["project_id"] else "This project has no folder on this computer for Claude to work in.")
        notes = [n for link in todo["links"] if link["kind"] == "note" and (n := db.note(link["id"]))]
        turns = [r for link in todo["links"] if link["kind"] == "response" and (r := db.response(link["id"]))]
        pictures = pictures_of(todo)
        return {"folder": folder, "cannot": cannot, "places": places,
                "cannot_change": "" if cannot else runs.can_change(folder),
                "uncommitted": gitstate.uncommitted(folder) or 0 if folder else 0,
                "words": {mode: runs.words(todo["text"], mode, notes, turns, pictures) for mode in runs.MODES}}

    @app.post("/api/todos/{todo_id}/give")
    def give(todo_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        todo = todo_of(todo_id)
        text, mode, model = text_of(payload), str(payload.get("mode") or "look"), str(payload.get("model") or "").strip()
        if mode not in runs.MODES:
            raise HTTPException(400, "Look only, or change files in a copy?")
        if model and not runs.MODEL.fullmatch(model):
            raise HTTPException(400, "That is not the name of a model.")
        folder = place_of(todo, payload.get("project_id"))
        if not folder:
            raise HTTPException(400, "There is no folder here for Claude to work in.")
        # A picture whose line the user took out of the words is not opened to it.
        pictures = [p["path"] for p in pictures_of(todo) if p["path"] in text]
        with keeper.lock:
            at_work = db.open_runs()
            if any(r["todo_id"] == todo_id for r in at_work):
                raise HTTPException(400, "Claude is working on this todo already.")
            if len(at_work) >= runs.AT_ONCE:
                raise HTTPException(400, f"Claude is working on {len(at_work)} todos already. Wait for one of them, "
                                         "or stop it.")
            try:
                worktree = ""
                if mode == "change":
                    why = runs.can_change(folder)
                    if why:
                        raise runs.RunProblem(why)
                    worktree = runs.worktree_name(folder, todo_id)
                at = time.time()
                job = runs.start(folder, text, name=runs.name_of(todo["text"]), mode=mode, model=model, worktree=worktree,
                                 pictures=pictures, todo_id=todo_id)
                row = {}
                with contextlib.suppress(runs.RunProblem):
                    row = runs.agents(folder).get(job) or {}
            except runs.RunProblem as exc:
                raise problem(exc) from exc
            old = todo["run"]
            tree = str(runs.worktree_path(folder, worktree)) if worktree else ""
            run = db.add_run(todo_id, job_id=job, session_id=str(row.get("sessionId") or ""), folder=folder, mode=mode,
                             model=model, sent=text, worktree=tree, at=at)
            if old:
                keeper.let_go(old)
            runs.tidy_settings(t for t, r in db.latest_runs().items() if r["job_id"])
        if tree:
            # What it changes is told from this commit, whatever is committed since.
            db.update_run(run["id"], base=runs.wait_for_worktree(Path(tree)))
        keeper.wake()
        return todo_of(todo_id)

    @app.post("/api/todos/{todo_id}/run/go-on")
    def go_on(todo_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """One more message in the same session, which may do what it might
        before and no more."""
        run, text = run_of(todo_id), text_of(payload)
        with keeper.lock:
            if run["state"] in runs.OPEN:
                raise HTTPException(400, "Claude is still at work on it. Wait for it, or stop it first.")
            if len(db.open_runs()) >= runs.AT_ONCE:
                raise HTTPException(400, "Claude is working on as many todos as it may at once. Wait for one of them.")
            if not run["job_id"]:
                raise HTTPException(400, "This one was put away. Open it in Claude to go on, or give the todo again.")
            at = time.time()
            try:
                job = runs.go_on(run["folder"], run["job_id"], run["session_id"], text)
            except runs.RunProblem as exc:
                raise problem(exc) from exc
            keeper.ended.pop(run["id"], None)
            db.update_run(run["id"], job_id=job, sent=text, state="working", waits="", said="", asked_at=at, ended_at=0)
        keeper.wake()
        return todo_of(todo_id)

    @app.post("/api/todos/{todo_id}/run/stop")
    def stop(todo_id: int) -> dict[str, Any]:
        # Under the watch's lock: it would tell of a run that ended by itself.
        with keeper.lock:
            run = run_of(todo_id)
            if run["state"] in runs.OPEN:
                try:
                    runs.stop(run["folder"], run["job_id"])
                except runs.RunProblem as exc:
                    raise problem(exc) from exc
                log = runs.log_of(run["session_id"])
                said, context, _ = runs.answer_in(log, run["asked_at"] - 2) if log else ("", 0, False)
                keeper.ended.pop(run["id"], None)
                db.update_run(run["id"], state="stopped", waits="", said=said, context=context, ended_at=time.time(),
                              changes=runs.changed(run["worktree"], run["base"]) if run["worktree"] else [])
        return todo_of(todo_id)

    @app.post("/api/todos/{todo_id}/run/drop")
    def drop(todo_id: int) -> dict[str, Any]:
        """Throw it away: the answer here, and its copy with what it changed.
        The page asked first. The conversation stays Claude Code's."""
        with keeper.lock:
            run = run_of(todo_id)
            try:
                if run["job_id"]:
                    runs.stop(run["folder"], run["job_id"])
                if run["worktree"]:
                    runs.drop_worktree(run["folder"], run["worktree"])
            except runs.RunProblem as exc:
                raise problem(exc) from exc
            db.delete_run(run["id"])
        keeper.let_go(run)
        return todo_of(todo_id)

    @app.post("/api/todos/{todo_id}/run/note")
    def keep_as_note(todo_id: int) -> dict[str, Any]:
        """The answer as a note of Claude's, beside the todo."""
        todo, run = todo_of(todo_id), run_of(todo_id)
        if not run["said"]:
            raise HTTPException(400, "There is no answer to keep.")
        note = db.create_note(todo["project_id"], run["said"], title=runs.name_of(todo["text"]))
        db.set_author("note", note["id"], "claude")
        return db.note(note["id"]) or note

    @app.post("/api/todos/{todo_id}/run/open")
    def open_in_claude(todo_id: int) -> dict[str, Any]:
        """The run in a terminal: to answer what it asks, or to talk on."""
        run = run_of(todo_id)
        tree = run["worktree"] if run["worktree"] and Path(run["worktree"]).is_dir() else ""
        claude = claudecli.in_powershell()
        line = f"{claude} attach {run['job_id']}" if run["job_id"] else f"{claude} --resume {run['session_id']}"
        if not run["job_id"] and not run["session_id"]:
            raise HTTPException(400, "Claude Code does not know this one any more.")
        item = {"kind": "command", "shell": "powershell", "body": line, "title": runs.name_of(todo_of(todo_id)["text"])}
        try:
            commands.start(commands.run_plan(item, tree or run["folder"], terminal=commands.find_terminal()))
        except commands.RunProblem as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(400, f"Could not open a terminal: {exc.strerror or exc}") from exc
        # What is said there from now on is the session's, in Sessions, and it
        # is told of like any other; the todo keeps the answer it got.
        return {"ok": True, "line": line}
