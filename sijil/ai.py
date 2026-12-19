"""Thinking with the user: Claude through their own Claude Code, or a local
model through Ollama.

Sijil has no API key and wants none. Two ways to ask, the user's choice
(`ai_provider`):

- `claude`: the `claude` command the user already runs answers in print
  mode, on their own subscription. `--tools ""` - it reads the text it is
  given and nothing else: no files, no shell, no web.
  `--no-session-persistence` - no session log, so Sijil's own sync never
  files these answers as responses. It runs in an empty folder under the
  data folder, never a project's.
- `ollama`: a model on this machine, through Ollama's own HTTP server
  (`ollama_url`, localhost by default). Nothing leaves the machine.

Nothing runs unless the user asks, and only while `ai_enabled` is on. Every
request - what was sent, what came back, how long it took - is handed to the
`Asker`'s `record` callback, which the server writes to the `ai_log` table:
the user asked to see exactly what went through.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Optional

from . import children
from .config import DATA_DIR

TIMEOUT = 120
# A local model on a laptop CPU is slow, and its first answer loads it.
OLLAMA_TIMEOUT = 300
# The most a single request sends: enough for a long response, never a
# megabyte of pasted log.
MAX_CHARS = 60_000
# Ollama reads 2,048 tokens unless told; past that it drops the start of the
# text without a word. Asked for 16k, and sent no more than fits in it.
OLLAMA_CTX = 16_384
OLLAMA_CHARS = 40_000
DEFAULT_OLLAMA_URL = "http://localhost:11434"


class AIProblem(Exception):
    """Something the user can read: not installed, timed out, refused."""


def claude_path() -> Optional[str]:
    return shutil.which("claude") or shutil.which("claude.cmd") or shutil.which("claude.exe")


def available() -> bool:
    return claude_path() is not None


def _base(url: str) -> str:
    """Ollama's address to connect to. `localhost` is tried over IPv6 first
    on Windows, and Ollama listens on IPv4 only: two seconds lost on every
    request before the fall-back."""
    return re.sub(r"//localhost(?=[:/]|$)", "//127.0.0.1", (url or DEFAULT_OLLAMA_URL).rstrip("/"))


def ollama_models(url: str = DEFAULT_OLLAMA_URL, timeout: float = 2.0) -> Optional[list[str]]:
    """The models Ollama has, or None when it is not running."""
    try:
        with urllib.request.urlopen(f"{_base(url)}/api/tags", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError):
        return None
    return sorted(str(m.get("name") or "") for m in data.get("models") or [] if m.get("name"))


@dataclass
class Asker:
    """Who answers, and what each request is called in the log."""
    provider: str = "claude"
    model: str = "haiku"
    url: str = DEFAULT_OLLAMA_URL
    task: str = ""
    target: str = ""
    record: Optional[Callable[[dict[str, Any]], None]] = None

    @property
    def label(self) -> str:
        return "Ollama" if self.provider == "ollama" else "Claude"

    def __call__(self, instruction: str, text: str, json_out: bool = False) -> str:
        cap = OLLAMA_CHARS if self.provider == "ollama" else MAX_CHARS
        sent = text[:cap]
        started = time.monotonic()
        answer, error = "", ""
        try:
            if self.provider == "ollama":
                answer = _ollama(instruction, sent, self.model, self.url, json_out)
            else:
                answer = _claude(instruction, sent, self.model)
            return answer
        except AIProblem as exc:
            error = str(exc)
            raise
        finally:
            if self.record:
                self.record({"task": self.task, "target": self.target, "provider": self.provider,
                             "model": self.model, "instruction": instruction, "input": sent,
                             "cut": len(text) - len(sent), "answer": answer, "error": error,
                             "ms": int((time.monotonic() - started) * 1000)})


def _claude(instruction: str, text: str, model: str) -> str:
    exe = claude_path()
    if not exe:
        raise AIProblem("Claude Code's `claude` command was not found. Install Claude Code, or turn this off in Settings.")
    workdir = DATA_DIR / ".ai"
    workdir.mkdir(parents=True, exist_ok=True)
    args = [exe, "-p", instruction, "--model", model or "haiku", "--tools", "",
            "--no-session-persistence", "--output-format", "json"]
    try:
        # Made without the bundle's DLL path (children.py), waited on after.
        with children.plain():
            proc = subprocess.Popen(
                args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", cwd=str(workdir),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            stdout, stderr = proc.communicate(text, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
    except subprocess.TimeoutExpired as exc:
        raise AIProblem("Claude took too long to answer. Try again in a moment.") from exc
    except OSError as exc:
        raise AIProblem(f"Could not start Claude Code: {exc}") from exc
    out = (stdout or "").strip()
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        detail = (stderr or out or "no answer").strip().splitlines()[-1:] or ["no answer"]
        raise AIProblem(f"Claude Code did not answer: {detail[0][:200]}") from exc
    if data.get("is_error") or data.get("subtype", "success") != "success":
        raise AIProblem(f"Claude Code said: {str(data.get('result') or 'it could not answer')[:300]}")
    return str(data.get("result") or "").strip()


def _ollama(instruction: str, text: str, model: str, url: str, json_out: bool) -> str:
    if not model:
        raise AIProblem("No Ollama model is chosen. Pick one in Settings › Thinking with you.")
    body: dict[str, Any] = {
        "model": model, "stream": False, "options": {"num_ctx": OLLAMA_CTX},
        "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": text}]}
    if json_out:
        body["format"] = "json"
    request = urllib.request.Request(
        f"{_base(url)}/api/chat", data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=OLLAMA_TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        with_error = re.search(r'"error"\s*:\s*"([^"]+)"', detail)
        raise AIProblem(f"Ollama said: {with_error.group(1) if with_error else detail or exc.reason}") from exc
    except TimeoutError as exc:
        raise AIProblem("The local model took too long to answer. A smaller model answers faster.") from exc
    except (OSError, ValueError) as exc:
        raise AIProblem("Ollama is not answering. Start the Ollama app, or switch to Claude in Settings.") from exc
    return str((data.get("message") or {}).get("content") or "").strip()


def _json(answer: str) -> Any:
    """The first JSON object or array in an answer - a model wraps it in a
    sentence, or in a ```json fence, now and then."""
    for open_, close in (("{", "}"), ("[", "]")):
        start, end = answer.find(open_), answer.rfind(close)
        if start >= 0 and end > start:
            try:
                return json.loads(answer[start:end + 1])
            except json.JSONDecodeError:
                continue
    return None


def _strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        value = next((v for v in value.values() if isinstance(v, list)), [])
    if not isinstance(value, list):
        return []
    out = []
    for x in value:
        if isinstance(x, dict):
            x = x.get("text") or x.get("todo") or x.get("task") or next(iter(x.values()), "")
        if str(x).strip():
            out.append(str(x).strip())
    return out


def title_for(text: str, ask: Asker) -> str:
    answer = ask(
        "Give the text the user sends a short, specific title of at most eight words, in the "
        "language the text is mostly written in. Answer with the title only - no quotes, "
        "no full stop, nothing else.", text)
    return answer.splitlines()[0].strip().strip('"\'“”*#').rstrip(".").strip() if answer else ""


def describe_command(text: str, ask: Asker) -> dict[str, str]:
    """A title and a one-sentence description for a saved command. The
    command is code: the words are English unless its old title is not."""
    answer = ask(
        "The user sends a command line (or a file to run) they keep in a list, the shell it "
        "runs in, the folder it runs in, and maybe its current title. Name it: a title of at "
        "most six words saying what running it does (an imperative, like 'Restart the dev "
        "server'), and a description of one short sentence saying what it does and when to "
        "run it. Use the language of the current title if there is one, else English. Answer "
        'with JSON only, in this shape: {"title": "...", "description": "..."}', text,
        json_out=True)
    data = _json(answer)
    if not isinstance(data, dict):
        return {"title": "", "description": ""}
    title = str(data.get("title") or "").strip().strip('"\'“”*#').rstrip(".").strip()
    return {"title": title, "description": str(data.get("description") or "").strip()}


def todos_in(text: str, ask: Asker) -> list[str]:
    answer = ask(
        "List the concrete things still to do that the text the user sends asks for, promises, "
        "or leaves open - each one a short imperative line a person could tick off. At most "
        'ten. Answer with JSON only, in this shape: {"todos": ["...", "..."]} - an empty list '
        "if there is nothing to do.", text, json_out=True)
    return _strings(_json(answer))[:10]


# What each kind of text is, said to the model before the question.
KINDS = {
    "note": "a note the user wrote",
    "response": "one turn of a Claude Code session: the user's prompt and Claude's answer",
    "doc": "a documentation file from the user's project",
    "command": "a command line, with the folder it runs in",
    "todo": "a todo the user wrote",
    "text": "some text",
}


def answer(question: str, text: str, kind: str, earlier: list[dict[str, str]], ask: Asker) -> str:
    """A question about one text, with the conversation so far."""
    what = KINDS.get(kind, KINDS["text"])
    material = f"THE TEXT ({what}):\n\n{text}"
    if earlier:
        turns = "\n\n".join(f"Q: {t.get('q', '')}\nA: {t.get('a', '')}" for t in earlier[-6:])
        material = f"{material}\n\n---\nWHAT WAS ALREADY ASKED ABOUT IT:\n\n{turns}"
    return ask(
        f"You help a person with {what}, which they send you. Answer their question about it, "
        "from the text alone - say so plainly when the text does not tell. Write in the "
        "language the question asks for (else the question's own), in plain markdown, "
        "without preamble.\n\nTHE QUESTION: " + question, material)
