"""A `claude` for the tests: background sessions that answer like the real one
(2.1.358) without a model. Its world is the folder it lies in:

    runs.json    every background session, by its id
    says.json    what the next ones do: {"state", "waitingFor", "text", "read", "edit"}
    calls.jsonl  each call, with what came in through stdin
    untrusted    when it is there, no folder is trusted
"""

import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
args = sys.argv[1:]


def load(name, default):
    try:
        return json.loads((HERE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def value(flag):
    return args[args.index(flag) + 1] if flag in args else ""


def log(session, cwd, prompt, says):
    """The session's log, as Claude Code writes it."""
    home = Path(load("where.json", {})["claude"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)
    home.mkdir(parents=True, exist_ok=True)
    now = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".999Z"
    rows = [{"type": "user", "message": {"role": "user", "content": prompt}}]
    if says.get("call"):
        rows.append({"type": "assistant", "message": {"role": "assistant", "id": str(uuid.uuid4()), "content": [
            {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": says["call"]}}]}})
    if says.get("read"):
        # A call that got its result, and the copy Claude Code keeps of what it sent.
        use = {"type": "tool_use", "id": "toolu_0", "name": "Read", "input": {"file_path": says["read"]}}
        rows += [{"type": "assistant", "message": {"role": "assistant", "id": str(uuid.uuid4()), "content": [use]}},
                 {"type": "user", "message": {"role": "user", "content": [
                     {"type": "tool_result", "tool_use_id": "toolu_0", "content": "1"}]}},
                 {"type": "api-request-blob", "message": {"role": "assistant", "content": [use]}}]
    if says.get("text"):
        rows.append({"type": "assistant", "message": {"role": "assistant", "id": str(uuid.uuid4()),
                                                      "content": [{"type": "text", "text": says["text"]}]}})
    with open(home / f"{session}.jsonl", "a", encoding="utf-8") as out:
        for row in rows:
            out.write(json.dumps({**row, "cwd": cwd, "sessionId": session, "uuid": str(uuid.uuid4()),
                                  "timestamp": now}) + "\n")


def main():
    given = sys.stdin.buffer.read().decode("utf-8") if "--bg" in args else ""
    with open(HERE / "calls.jsonl", "a", encoding="utf-8") as out:
        out.write(json.dumps({"args": args, "stdin": given, "cwd": os.getcwd()}) + "\n")
    runs, says = load("runs.json", {}), load("says.json", {"state": "done", "text": "Pear."})
    code = 0
    if "--bg" in args:
        if (HERE / "untrusted").exists():
            print(f"Workspace not trusted. Run `claude` in {os.getcwd()} once and accept the trust prompt, then retry.")
            return 1
        session = value("--resume") or str(uuid.uuid4())
        job, cwd = session[:8], os.getcwd()
        if "--resume" in args:
            cwd = runs[job]["cwd"]
            print(f"note: woke session {job} with its saved options (--tools).")
        if value("--worktree"):
            import subprocess
            cwd = str(Path(cwd) / ".claude" / "worktrees" / value("--worktree"))
            subprocess.run(["git", "worktree", "add", "-q", "-b", f"worktree-{value('--worktree')}", cwd], check=True)
        if says.get("edit"):
            (Path(cwd) / says["edit"]).write_text("changed by a run\n", encoding="utf-8")
        runs[job] = {"id": job, "sessionId": session, "cwd": cwd, "kind": "background",
                     "name": value("--name") or runs.get(job, {}).get("name", ""),
                     "state": says["state"], "status": {"blocked": "waiting", "working": "busy"}.get(says["state"], "idle"),
                     **({"waitingFor": says["waitingFor"]} if says.get("waitingFor") else {})}
        log(session, cwd, given, says)
        print(f"backgrounded · {job} · {runs[job]['name']}\n  claude agents             list sessions")
    elif args[:1] == ["agents"]:
        print(json.dumps([{"pid": 1, "sessionId": "an-interactive-one", "kind": "interactive"}, *runs.values()], indent=2))
    elif args[:1] in (["stop"], ["rm"]):
        if args[1] not in runs:
            print(f"No session matching '{args[1]}'")
            code = 1
        elif args[0] == "rm":
            del runs[args[1]]
            print(f"removed {args[1]}")
        elif runs[args[1]]["state"] in ("working", "blocked"):
            runs[args[1]].update(state="stopped", status=None)
            print(f"stopped {args[1]}")
    (HERE / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
    return code


sys.stdout.reconfigure(encoding="utf-8")
sys.exit(main())
