"""The morning summary (4.0): what was worked on the last day there was any,
at the top of Home. Off until the user switches it on.

What was done is counted here and needs no model. Above it stand a few
sentences by the model the user chose in *Thinking with you*, only while
asking AI is on: once a day, the first time Home is on screen, through
`ai.Asker` - so what was sent is in the AI log like every other request.

A day begins at five: work past midnight belongs to the evening before.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any, Optional

from . import ai
from .db import first_line

BEGINS = 5                         # o'clock
BACK = 7                           # a Monday looks at Friday; a holiday at nothing
MAX_CHARS = 40_000
ANSWER_LINES, ANSWER_CHARS = 4, 400

INSTRUCTION = (
    "The user works with Claude Code on several projects. They send you what was asked and answered on one day, project "
    "by project, then what is waiting and what is open. Tell them, as a colleague would in the morning, what was done "
    "that day and where it stopped, and what to begin with. Three to five short sentences, plain text, no heading, no "
    "list, no greeting. Name the projects. Say only what the text says. Write in the language most of the user's own "
    "prompts are in.")


def begins(now: float) -> datetime:
    """When the day `now` is in began."""
    at = datetime.fromtimestamp(now)
    day = at.replace(hour=BEGINS, minute=0, second=0, microsecond=0)
    return day if at >= day else day - timedelta(days=1)


def last_day(db: Any, now: Optional[float] = None) -> dict[str, Any]:
    """The last day with work in it, before today: `{today, day, projects,
    turns, done, answered}` - {} when the week was quiet."""
    today = begins(now or time.time())
    for back in range(1, BACK + 1):
        start, end = (today - timedelta(days=n) for n in (back, back - 1))
        span = (start.timestamp(), end.timestamp())
        projects = db.day_projects(*span)
        todos = db.day_todos(*span)
        if projects or todos["done"] or todos["answered"]:
            return {"today": today.date().isoformat(), "day": start.date().isoformat(), "span": span,
                    "projects": projects, "turns": sum(p["turns"] for p in projects), **todos}
    return {}


def text_for(db: Any, day: dict[str, Any], waiting: list[str]) -> str:
    """What the model reads: each project's turns in order - what was asked
    and how the answer began - what waits, and the newest open todos. The
    longest day still fits: every project keeps its share."""
    todos = [f"- {first_line(t['text'], 160)}{' (' + t['project_name'] + ')' if t['project_name'] else ''}"
             for t in db.home_todos(8)["items"]]
    tail = "\n\n".join(x for x in (
        "FINISHED TODOS:\n" + "\n".join(f"- {first_line(t, 160)}" for t in day["done_words"]) if day["done_words"] else "",
        "WAITING FOR THE USER NOW:\n" + "\n".join(f"- {w}" for w in waiting) if waiting else "",
        "THE NEWEST OPEN TODOS:\n" + "\n".join(todos) if todos else "") if x)[:MAX_CHARS // 4]
    share = (MAX_CHARS - len(tail)) // max(1, len(day["projects"]))
    parts = []
    for project in day["projects"]:
        lines = []
        for turn in db.day_turns(project["id"], *day["span"]):
            began = [x.strip() for x in str(turn["head"] or "").splitlines() if x.strip()][:ANSWER_LINES]
            lines.append(f"Asked: {turn['asked'] or '(went on)'}\nAnswered: {' '.join(began)[:ANSWER_CHARS]}")
        # The end of a long day says where it stopped: what is cut is its middle.
        whole = "\n\n".join(lines)
        if len(whole) > share - 80:
            keep = max(0, (share - 120) // 2)
            whole = f"{whole[:keep]}\n\n[...]\n\n{whole[-keep:]}"
        parts.append(f"PROJECT {project['name']} ({project['turns']} turns):\n\n{whole}")
    return "\n\n".join([*parts, tail])[:MAX_CHARS]


def write(db: Any, day: dict[str, Any], waiting: list[str], ask: ai.Asker) -> str:
    return " ".join(ask(INSTRUCTION, text_for(db, day, waiting)).split())[:2000]
