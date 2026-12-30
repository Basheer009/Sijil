"""How much of Claude each session used, and what every session loads before
the first word (3.20). Read from the same logs as the turns; no HTTP and no
database here.

Count a message once
--------------------
Claude Code writes one log line per block of an answer and repeats the whole
message's `usage` on each, so adding up lines counts most tokens two or three
times. A message is its `message.id`: the last word on each is kept. The same
message can also stand in several logs - a conversation copied to another
folder, one forked, an agent started from its parent's last message - and
`db.set_token_use` gives each id to the one session that filed it first.

Cost
----
What the same work would cost on Anthropic's API, at list prices. An estimate,
and said so wherever it shows: a subscription is not billed by the token.
A model that is not in `RATES` has no price and is counted apart, never
guessed at.

The start
---------
Before the first answer Claude Code logs what it put in front of Claude: the
instruction files, the skills, the agents, what each MCP server and hook had
to say. Their sizes are kept, never their text. The first answer's `usage` is
the true total; what no part explains is Claude Code's own.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Optional

from . import logtail

# Dollars per million tokens: input, output, and what reading from the cache
# costs. Writing to it is 1.25 x input for five minutes, 2 x for an hour.
# https://platform.claude.com/docs/en/about-claude/pricing
PRICED_ON = "2026-12-29"
RATES: dict[str, tuple[float, float, float]] = {
    "claude-fable-5-2": (8, 40, 0.20), "claude-mythos-5-2": (8, 40, 0.20),
    "claude-fable-5-1": (10, 50, 0.25), "claude-mythos-5-1": (10, 50, 0.25),
    "claude-fable-5": (10, 50, 1.00), "claude-mythos-5": (10, 50, 1.00),
    "claude-opus-5-6": (4, 20, 0.20), "claude-opus-5-5": (4, 20, 0.20),
    "claude-opus-5": (5, 25, 0.50), "claude-opus-4-8": (5, 25, 0.50), "claude-opus-4-7": (5, 25, 0.50),
    "claude-opus-4-6": (5, 25, 0.50), "claude-opus-4-5": (5, 25, 0.50),
    "claude-opus-4-1": (15, 75, 1.50), "claude-opus-4": (15, 75, 1.50),
    "claude-sonnet-5-6": (2, 10, 0.10), "claude-sonnet-5-5": (2, 10, 0.10), "claude-sonnet-5": (2, 10, 0.20),
    "claude-sonnet-4-6": (3, 15, 0.30), "claude-sonnet-4-5": (3, 15, 0.30), "claude-sonnet-4": (3, 15, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-haiku-4-5": (1, 5, 0.10),
}
# One request over 100,000 tokens costs five times as much on this one.
_LONG_PROMPT = {"claude-haiku-5-5": 100_000}
_TIER = {"": 1, "fast": 2, "long": 5}

# Characters to a token. Measured on 180 real session starts (29 Dec 2026):
# 2.7 for instruction files on Opus 5.6, 2.3 on 5.5; the tokenizer before Opus
# 4.7 made about a third fewer. The old rule of four is a third too low.
CHARS_PER_TOKEN = 2.7


def about(chars: float) -> int:
    """About how many tokens a text of this many characters is."""
    return round(chars / CHARS_PER_TOKEN)


def model_id(model: str) -> str:
    """The model without a date or `[1m]` behind its name."""
    return re.sub(r"(-\d{8})?(\[1m\])?$", "", (model or "").strip().lower())


def cost(row: dict[str, Any]) -> Optional[float]:
    """What a row of `token_use` would cost on the API; None with no price."""
    rate = RATES.get(row["model"])
    if rate is None:
        return None
    into, out, read = rate
    return _TIER.get(row["tier"], 1) / 1e6 * (
        into * (row["input"] + 1.25 * row["write5"] + 2 * row["write1"]) + read * row["read"] + out * row["output"])


# ── reading ─────────────────────────────────────────────────────────────────


def _n(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def of_message(record: dict[str, Any], at: float, agent: bool) -> Optional[tuple[str, dict[str, Any]]]:
    """`(message id, what it used)` of an assistant record, or None."""
    message = record.get("message")
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict) or not message.get("id"):
        return None
    model = model_id(str(message.get("model") or ""))
    if not model or model.startswith("<"):
        return None                       # `<synthetic>`: Claude Code itself speaking
    made = usage.get("cache_creation")
    hour = _n(made.get("ephemeral_1h_input_tokens")) if isinstance(made, dict) else 0
    written = max(_n(usage.get("cache_creation_input_tokens")), hour)
    row = {"at": at, "model": model, "agent": agent, "input": _n(usage.get("input_tokens")),
           "write5": written - hour, "write1": hour, "read": _n(usage.get("cache_read_input_tokens")),
           "output": _n(usage.get("output_tokens"))}
    context = row["input"] + written + row["read"]
    row["tier"] = "fast" if usage.get("speed") == "fast" else \
        "long" if context > _LONG_PROMPT.get(model, context) else ""
    return (str(message["id"]), {**row, "context": context}) if context or row["output"] else None


def keep(messages: dict[str, dict[str, Any]], found: Optional[tuple[str, dict[str, Any]]]) -> None:
    """One more line of a message: the last says how long the answer became."""
    if found and (found[0] not in messages or found[1]["output"] >= messages[found[0]]["output"]):
        messages[found[0]] = found[1]


# An agent's log is finished long before its session is: read once, not at
# every sync of the session that is still being written to - and one still at
# work is read on from where it was (3.20.1).
_agent_logs: dict[str, tuple[tuple[int, int], logtail.Tail, dict[str, dict[str, Any]]]] = {}


def of_agents(log: Path, epoch: Callable[[Any], float]) -> dict[str, dict[str, Any]]:
    """What the agents of a session used, from their own logs beside its
    (`<session>/subagents/`), by message id. `epoch` reads a timestamp."""
    out: dict[str, dict[str, Any]] = {}
    folder = log.with_suffix("") / "subagents"
    if not folder.is_dir():
        return out
    for path in sorted(folder.rglob("*.jsonl")):
        try:
            stat = path.stat()
            stamp = (stat.st_size, stat.st_mtime_ns)
            known = _agent_logs.get(str(path))
            if known is None or known[0] != stamp:
                known = _agent_logs[str(path)] = (stamp, *_read_agent(path, known, epoch))
        except OSError:
            _agent_logs.pop(str(path), None)
            continue
        for mid, row in known[2].items():
            keep(out, (mid, row))
    if len(_agent_logs) > 2000:
        _agent_logs.clear()
    return out


def _read_agent(path: Path, known: Optional[tuple[Any, logtail.Tail, dict[str, dict[str, Any]]]],
                epoch: Callable[[Any], float]) -> tuple[logtail.Tail, dict[str, dict[str, Any]]]:
    """An agent's log, or what was added to it since `known`."""
    with path.open("rb", buffering=logtail.BUFFER) as handle:
        tail, found = known[1:] if known and known[1].follows(handle) else (logtail.Tail(), {})
        for line in tail.lines(handle):
            if b'"usage"' not in line or b'"assistant"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and record.get("type") == "assistant":
                keep(found, of_message(record, epoch(record.get("timestamp")), True))
    return tail, found


class Start:
    """What a session's log says was loaded before the first answer."""

    def __init__(self) -> None:
        self.parts: dict[tuple[str, str], dict[str, Any]] = {}
        self.total = 0
        self.first = ""                    # the first answer's message id
        self.at, self.model = 0.0, ""

    @property
    def open(self) -> bool:
        return not self.first

    def _add(self, kind: str, name: str, chars: int, n: int = 0) -> None:
        if chars > 0:
            part = self.parts.setdefault((kind, name), {"kind": kind, "name": name, "chars": 0, "n": 0})
            part["chars"] += chars
            part["n"] += n

    def attachment(self, a: Any) -> None:
        kind = a.get("type") if isinstance(a, dict) else ""
        if kind == "instructions":
            for f in _list(a.get("files")):
                if isinstance(f, dict):
                    self._add("file", str(f.get("path") or ""), len(str(f.get("content") or "")))
        elif kind == "skill_listing":
            self._add("skills", "", len(str(a.get("content") or "")), _n(a.get("skillCount")) or len(_list(a.get("names"))))
        elif kind == "agent_listing_delta":
            self._add("agents", "", _size(a.get("addedLines")), len(_list(a.get("addedTypes"))))
        elif kind == "deferred_tools_delta":
            self._add("tools", "", _size(a.get("addedLines")), len(_list(a.get("addedNames"))))
        elif kind == "mcp_instructions_delta":
            blocks, names = _list(a.get("addedBlocks")), _list(a.get("addedNames"))
            for i, block in enumerate(blocks):
                self._add("mcp", str(names[i]) if len(names) == len(blocks) else "", _size([block]))
        elif kind == "hook_additional_context":
            self._add("hooks", str(a.get("hookName") or ""), _size(a.get("content")))

    def prompt(self, chars: int) -> None:
        self._add("prompt", "", chars)

    def answered(self, mid: str, row: dict[str, Any]) -> None:
        if self.open and row["context"]:
            self.first, self.total, self.at, self.model = mid, row["context"], row["at"], row["model"]

    def found(self) -> Optional[dict[str, Any]]:
        """What to keep of it - nothing for a session with no answer."""
        if self.open:
            return None
        return {"first": self.first, "at": self.at, "model": self.model, "total": self.total,
                "parts": list(self.parts.values())}


class Count:
    """What one session's log says about tokens, a record at a time: what
    each message used, by its id, and how the session started. Fed by
    `sessions.read_session` as it reads, or by `count_log`."""

    def __init__(self, epoch: Callable[[Any], float]) -> None:
        self.epoch = epoch
        self.usage: dict[str, dict[str, Any]] = {}
        self.start = Start()

    def record(self, record: dict[str, Any]) -> None:
        kind = record.get("type")
        if kind == "assistant":
            # An older Claude Code wrote its agents into the same log.
            side = bool(record.get("isSidechain"))
            used = of_message(record, self.epoch(record.get("timestamp")), side)
            keep(self.usage, used)
            if used and not side:
                self.start.answered(*used)
        elif self.start.open and kind == "attachment":
            self.start.attachment(record.get("attachment"))
        elif self.start.open and kind == "user" and not record.get("isSidechain"):
            said = (record.get("message") or {}).get("content")
            self.start.prompt(len(said) if isinstance(said, str) else
                              sum(len(str(b.get("text") or "")) for b in _list(said) if isinstance(b, dict)))


def count_log(path: Path, epoch: Callable[[Any], float]) -> Count:
    """A log read for its tokens alone, skipping all that is not about them:
    for the sessions filed before Sijil counted (3.20)."""
    out = Count(epoch)
    with path.open("rb", buffering=logtail.BUFFER) as handle:
        for line in handle:
            if b'"usage"' in line and b'"assistant"' in line or out.start.open and (
                    b'"attachment"' in line or b'"user"' in line and b'"toolUseResult"' not in line):
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    out.record(record)
    return out


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _size(value: Any) -> int:
    """The characters of a text, or of a list of them, a line each."""
    if isinstance(value, list):
        return sum(len(str(v)) + 1 for v in value)
    return len(str(value or ""))


# ── the page ────────────────────────────────────────────────────────────────

_SUMS = ("calls", "input", "write5", "write1", "read", "output")


def _total(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Several rows of `token_use` as one: the tokens, what they would cost,
    and - from the conversation itself, not its agents - how much Claude had
    in front of it at each step."""
    sums = {k: sum(r[k] for r in rows) for k in _SUMS}
    costs = [(r, cost(r)) for r in rows]
    own = [r for r in rows if not r["agent"]]
    steps = sum(r["calls"] for r in own)
    into = sums["input"] + sums["write5"] + sums["write1"] + sums["read"]
    return {
        "calls": sums["calls"], "tokens": into + sums["output"], "into": into, "output": sums["output"],
        "read": sums["read"], "cost": sum(c for _, c in costs if c is not None),
        "unpriced": sum(r["calls"] for r, c in costs if c is None),
        "agents_cost": sum(c for r, c in costs if r["agent"] and c is not None),
        "steps": steps, "context": round(sum(_into(r) for r in own) / steps) if steps else 0,
        "peak": max((r["peak"] for r in own), default=0),
    }


def _into(row: dict[str, Any]) -> int:
    return row["input"] + row["write5"] + row["write1"] + row["read"]


def of_session(rows: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """One session's use, for its heading in Sessions."""
    return {k: v for k, v in _total(rows).items() if k in ("tokens", "cost", "unpriced", "context", "peak")} if rows else None


def _by(rows: list[dict[str, Any]], key: str) -> dict[Any, list[dict[str, Any]]]:
    out: dict[Any, list[dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(row[key], []).append(row)
    return out


def start_view(start: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """A session's start in tokens: the parts, the largest first, and what is
    left as Claude Code's own. The total is measured; the parts are sizes
    turned into tokens, scaled down when they would come to more than it."""
    if not start:
        return None
    parts = [{**p, "tokens": about(p["chars"])} for p in start["parts"]]
    known = sum(p["tokens"] for p in parts)
    if known > start["total"]:
        for p in parts:
            p["tokens"] = int(p["tokens"] * start["total"] / known)
        known = sum(p["tokens"] for p in parts)
    parts.append({"kind": "own", "name": "", "chars": 0, "n": 0, "tokens": start["total"] - known})
    return {**{k: start[k] for k in ("session_id", "at", "model", "total")},
            "parts": sorted((p for p in parts if p["tokens"] > 0), key=lambda p: -p["tokens"])}


# What is worth a word, in tokens - and what a long instructions file could be.
_LONG_FILE, _FILE_GOAL = 15_000, 5_000
_LONG_LIST = {"skills": 6_000, "agents": 4_000, "mcp": 4_000, "hooks": 3_000}
_LONG_CONTEXT, _CONTEXT_GOAL = 200_000, 120_000
_WORTH = 0.005


def advice(total: dict[str, Any], start: Optional[dict[str, Any]], read_rate: float,
           worth: float = _WORTH) -> list[dict[str, Any]]:
    """What would make sessions here lighter, the most useful first.

    What loads at the start stays in front of Claude and is read again at
    every step, so its weight is its size times the steps. `save` is that in
    dollars, at `read_rate` for a million tokens read from the cache: only
    good for putting one line above another, and for a share of the whole.
    """
    out: list[dict[str, Any]] = []
    steps = total["steps"]

    def add(key: str, tokens: int, over: int, **more: Any) -> None:
        save = over * steps * read_rate / 1e6
        out.append({"key": key, "tokens": tokens, "save": save,
                    "share": min(1.0, save / total["cost"]) if total["cost"] else 0, **more})

    for p in (start or {}).get("parts", []):
        if p["kind"] == "file" and p["tokens"] > _LONG_FILE:
            add("file", p["tokens"], p["tokens"] - _FILE_GOAL, name=p["name"], chars=p["chars"])
    for kind, limit in _LONG_LIST.items():
        found = [p for p in (start or {}).get("parts", []) if p["kind"] == kind]
        size = sum(p["tokens"] for p in found)
        if size > limit:
            top = max(found, key=lambda p: p["tokens"])
            add(kind, size, size // 2, name=top["name"], top=top["tokens"], n=sum(p["n"] for p in found) or len(found))
    if total["context"] > _LONG_CONTEXT:
        add("context", total["context"], total["context"] - _CONTEXT_GOAL, peak=total["peak"])
    # Below `worth` of the whole it would hardly show.
    return sorted((a for a in out if a["share"] >= worth), key=lambda a: -a["save"])


def _read_rate(rows: list[dict[str, Any]]) -> float:
    """What a million tokens from the cache cost here, by the models used."""
    own = [(r["read"], RATES[r["model"]][2]) for r in rows if not r["agent"] and r["model"] in RATES]
    tokens = sum(n for n, _ in own)
    return sum(n * rate for n, rate in own) / tokens if tokens else 0.0


def report(rows: list[dict[str, Any]], before: list[dict[str, Any]], starts: dict[int, dict[str, Any]],
           projects: dict[int, dict[str, Any]], days: int, one: Optional[int]) -> dict[str, Any]:
    """The page: `rows` of the time asked for, `before` of as long before it,
    the last start of each project, and `one` project or None for them all."""
    total = _total(rows)
    models = [{"model": m, **_total(r)} for m, r in _by(rows, "model").items()]
    per_day = {day: _total(r) for day, r in _by(rows, "day").items()}
    out: dict[str, Any] = {
        "total": total, "before": _total(before) if before else None, "priced_on": PRICED_ON,
        "models": sorted(models, key=lambda m: (-m["cost"], -m["tokens"])),
        "days": [{"day": d, **{k: per_day[d][k] for k in ("tokens", "output", "cost", "calls")}}
                 if d in per_day else {"day": d, "tokens": 0, "output": 0, "cost": 0, "calls": 0}
                 for d in _days(days, min(per_day, default=""))],
        "since": min(per_day, default=""),
    }
    sessions = []
    for sid, r in _by(rows, "session_id").items():
        sessions.append({"session_id": sid, "project_id": r[0]["project_id"], "title": r[0]["title"],
                         "last": max(x["day"] for x in r), "ended_at": r[0]["ended_at"],
                         "model": max(_by(r, "model").items(), key=lambda m: sum(x["calls"] for x in m[1]))[0], **_total(r)})
    sessions.sort(key=lambda s: (-s["cost"], -s["tokens"]))
    out["sessions"], out["sessions_total"] = sessions[:20], len(sessions)
    if one is not None:
        out["start"] = start_view(starts.get(one))
        out["advice"] = advice(total, out["start"], _read_rate(rows))
        return out
    out["projects"], lines = [], []
    for pid, r in _by(rows, "project_id").items():
        mine, start = _total(r), start_view(starts.get(pid))
        project = projects.get(pid) or {}
        out["projects"].append({"id": pid, "name": project.get("name", ""), "color": project.get("color", "tan"),
                                "sessions": len({x["session_id"] for x in r}), "start": (start or {}).get("total", 0), **mine})
        lines += [{**a, "project_id": pid, "project": project.get("name", "")} for a in advice(mine, start, _read_rate(r), 0)]
    out["projects"].sort(key=lambda p: (-p["cost"], -p["tokens"]))
    out["advice"] = _together(lines, total["cost"])
    return out


def _together(lines: list[dict[str, Any]], whole: float) -> list[dict[str, Any]]:
    """Every project's advice as one short list: a line for each kind, by the
    project it would help most, and in how many it is so."""
    out: list[dict[str, Any]] = []
    for found in _by(lines, "key").values():
        save = sum(a["save"] for a in found)
        out.append({**max(found, key=lambda a: a["save"]), "save": save, "share": min(1.0, save / whole) if whole else 0,
                    "projects": len({a["project_id"] for a in found})})
    return sorted((a for a in out if a["share"] >= _WORTH), key=lambda a: -a["save"])


def _days(days: int, first: str) -> list[str]:
    """The calendar days of the chart, oldest first: the ones asked for, or
    for all of it the last sixty at most."""
    noon = time.mktime((*time.localtime()[:3], 12, 0, 0, 0, 0, -1))
    count = days or 60
    out = [time.strftime("%Y-%m-%d", time.localtime(noon - i * 86400)) for i in range(count - 1, -1, -1)]
    return out if days else [d for d in out if d >= first] or out[-1:]


def since(days: int, back: int = 0) -> str:
    """The first day of the last `days`; `back` that many days earlier."""
    noon = time.mktime((*time.localtime()[:3], 12, 0, 0, 0, 0, -1))
    return time.strftime("%Y-%m-%d", time.localtime(noon - (days - 1 + back) * 86400))
