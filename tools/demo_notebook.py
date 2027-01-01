"""Build a made-up demo world for Sijil's README pictures - from nothing.

    uv run python tools/demo_notebook.py C:\\Temp\\sijil-demo

Inside the folder it makes:

    claude\\   a fake Claude Code config folder (CLAUDE_CONFIG_DIR): session logs
              in Claude Code's own JSONL shape, .claude.json, settings.json,
              history.jsonl, memory, a plugin, skills and agents - and three
              project folders that are gone, for Settings > Claude Code > Clean up
    code\\     the invented projects the logs ran in, each with a README, a
              CLAUDE.md and docs
    data\\     the Sijil notebook (SIJIL_DATA_DIR), filled by Sijil's own sync
              over those logs, plus notes, todos, commands and pictures
    mem\\, pad\\, screenshots\\   empty: claude-mem, the scratchpads and the
              screenshot inbox, so nothing is read from this machine's own

Nothing here is real: every project, prompt and answer is invented. The
folder is wiped and built again on every run - but only a folder this script
made (it leaves a `.sijil-demo` marker) or an empty one.

`tools/demo_shots.mjs` runs this, starts a server over the result and takes
the README's screenshots and GIF.
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

MARKER = ".sijil-demo"
ROOT = Path(__file__).resolve().parent.parent
NS = uuid.UUID("6b1d3c1e-2f43-4c55-9d2a-5e0a7d1c9b10")
CLAUDE_VERSION = "2.1.339"
OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"


# ── where ───────────────────────────────────────────────────────────────────

def refuse(why: str) -> None:
    print(f"demo_notebook: {why}", file=sys.stderr)
    sys.exit(2)


def check_target(arg: str) -> Path:
    if not arg or not arg.strip():
        refuse("give a folder to build the demo in, e.g. C:\\Temp\\sijil-demo")
    target = Path(arg.strip()).resolve()
    real_data = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Sijil"
    forbidden = [real_data, Path.home() / ".claude", Path.home() / ".claude-mem"]
    for bad in forbidden:
        bad = bad.resolve()
        if target == bad or bad in target.parents or target in bad.parents:
            refuse(f"{target} is, or holds, real data ({bad}) - pick a throwaway folder")
    if target == Path.home().resolve() or target.parent == target:
        refuse(f"{target} is too broad a folder to wipe")
    if target.exists():
        if not target.is_dir():
            refuse(f"{target} is a file")
        if any(target.iterdir()) and not (target / MARKER).is_file():
            refuse(f"{target} is not empty and was not made by this script - not touching it")
    return target


# ── time ────────────────────────────────────────────────────────────────────

NOW = time.time()
MIDNIGHT = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def at(day: float, hour: float) -> float:
    """A local moment `day` days ago at `hour` o'clock."""
    return MIDNIGHT - day * 86400 + hour * 3600


def iso(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
        f"{int((stamp % 1) * 1000):03d}Z"


def mangle(path: str) -> str:
    import re
    return re.sub(r"[^A-Za-z0-9]", "-", path)


# ── the story: sessions ─────────────────────────────────────────────────────
# A turn is a prompt, what Claude ran (commands, agents) and its answer. A
# short `lead` is the narration Claude writes before its tool calls - Sijil
# drops it, as it does in real logs.

def C(command: str, output: str, title: str = "", failed: bool = False) -> dict:
    return {"kind": "command", "command": command, "output": output, "title": title, "failed": failed}


def A(agent: str, title: str, prompt: str, report: str) -> dict:
    return {"kind": "agent", "agent": agent, "title": title, "prompt": prompt, "report": report}


def T(prompt: str, answer: str, *steps: dict, lead: str = "", image: str = "") -> dict:
    return {"prompt": prompt, "answer": answer, "steps": list(steps), "lead": lead, "image": image}


def S(project: str, title: str, day: float, hour: float, turns: list, model: str = OPUS,
      branch: str = "main", ago: float = 0.0) -> dict:
    """`day` days ago at `hour` - or, with `ago`, ending that many hours before
    the script runs (today's work, whatever the time of day)."""
    return {"project": project, "title": title, "day": day, "hour": hour, "turns": turns,
            "model": model, "branch": branch, "ago": ago}


FENCE = "```"

SESSIONS = [
    # ── tidepool: a weather and tides CLI in Python ─────────────────────────
    S("tidepool", "Hourly forecast flag", 0, 10.5, ago=0.8, turns=[
        T("add a --hourly flag to `tidepool forecast` that prints the next 12 hours as a table",
          f"""Added `--hourly` to `tidepool forecast`. It asks open-meteo for `hourly=temperature_2m,precipitation_probability,wind_speed_10m` and prints the next 12 rows with `rich`'s table, so it lines up with the daily view.

{FENCE}python
@forecast.command()
@click.option("--hourly", is_flag=True, help="The next 12 hours instead of the week.")
def forecast(place: str, hourly: bool) -> None:
    spot = resolve(place)
    data = client.forecast(spot, hourly=hourly)
    table = hourly_table(data, hours=12) if hourly else daily_table(data)
    console.print(table)
{FENCE}

`hourly_table()` lives in `tidepool/render.py` next to `daily_table()`. I added two tests in `tests/test_hourly.py`: one for the 12-row cut, one that a missing `precipitation_probability` shows as a dash instead of crashing. All 24 tests pass.""",
          C("uv run pytest -q", "........................                                       [100%]\n24 passed in 1.84s", "Run the test suite"),
          C('uv run tidepool forecast --hourly "Half Moon Bay"',
            "Half Moon Bay - next 12 hours\n"
            " Time   Temp   Rain  Wind\n"
            " 11:00  14.2°   5%   12 km/h\n"
            " 12:00  15.0°   5%   14 km/h\n"
            " 13:00  15.6°  10%   17 km/h\n"
            " 14:00  15.9°  20%   19 km/h\n"
            " 15:00  15.1°  35%   22 km/h\n"
            " 16:00  14.4°  40%   21 km/h", "Try the new flag"),
          lead="Let me look at how the daily table is built first."),
        T("the times are off by an hour in the table. open-meteo returns local time doesn't it?",
          f"""It does - but only when you ask for it. Without `timezone=auto` open-meteo returns **GMT**, and `hourly_table()` was then formatting those times as if they were local. That is the one-hour shift you saw (more in summer).

The fix is two lines:

1. `client.forecast()` now always sends `timezone=auto`, so the times come back in the place's own zone.
2. `hourly_table()` reads `utc_offset_seconds` from the response and builds aware datetimes, so "now" is compared in the same zone:

{FENCE}python
tz = timezone(timedelta(seconds=data["utc_offset_seconds"]))
now = datetime.now(tz)
rows = [(t, r) for t, r in zip(times, rows) if t >= now.replace(minute=0)]
{FENCE}

I added a regression test that freezes the clock at 23:30 in `America/Los_Angeles` and checks the first row is 23:00, not 00:00 of the wrong day. It failed before the fix and passes now.""",
          C("uv run pytest tests/test_hourly.py -q",
            "F..\n=================================== FAILURES ===================================\n"
            "___________________________ test_first_row_is_local ___________________________\n"
            "    assert rows[0].hour == 23\nE   assert 7 == 23\n"
            "1 failed, 2 passed in 0.41s", "Run the hourly tests", failed=True),
          C("uv run pytest -q", "...........................                                    [100%]\n27 passed in 1.92s", "Run the test suite"),
          lead="I'll write a failing test for that first."),
        T("cache the API responses for 10 minutes so repeated runs don't hit the network",
          f"""Done. Responses are cached on disk for 10 minutes, keyed by the request:

- **Where:** `platformdirs.user_cache_dir("tidepool")`, one JSON file per request, named by a SHA-1 of the URL and its sorted params.
- **When it is used:** a file younger than `cache_ttl` (600 s, settable in `~/.config/tidepool/config.toml`) is read instead of the network.
- **Bypass:** `--fresh` skips the cache for one run; `tidepool cache clear` empties it.

{FENCE}python
def cached_get(url: str, params: dict, ttl: int = 600) -> dict:
    key = hashlib.sha1(f"{{url}}?{{sorted(params.items())}}".encode()).hexdigest()
    path = CACHE_DIR / f"{{key}}.json"
    if path.exists() and time.time() - path.stat().st_mtime < ttl:
        return json.loads(path.read_text())
    data = httpx.get(url, params=params, timeout=10).raise_for_status().json()
    path.write_text(json.dumps(data))
    return data
{FENCE}

The agent found the two places that call the API directly (`client.py` and the geocoder); both go through `cached_get()` now. 27 tests pass, including a new one with a fake clock.""",
          A("Explore", "Find where HTTP requests are made",
            "Find every place in this repo that makes an HTTP request (httpx, requests, urllib). List file, function and what it fetches.",
            "Two places make HTTP requests:\n\n1. `tidepool/client.py` - `forecast()` and `marine()` call `httpx.get` on api.open-meteo.com and marine-api.open-meteo.com.\n2. `tidepool/geocode.py` - `search()` calls `httpx.get` on geocoding-api.open-meteo.com.\n\nNo other module imports httpx; `tests/conftest.py` patches `httpx.get` with respx."),
          C("uv run pytest -q", "...........................                                    [100%]\n27 passed in 1.97s", "Run the test suite")),
    ]),
    S("tidepool", "Tide chart sparkline", 2, 21.2, [
        T("here's the tide output in my terminal. the sparkline is jagged around low tide - why?",
          f"""The jaggedness is a sampling problem, not a data one. The tide heights come in every **6 minutes**, but the sparkline has only 48 cells for 24 hours, so `sparkline()` takes every 5th point. Near low tide the curve is flat and small wiggles in the samples land on different cells - and each cell is one of only 8 block characters, so a 2 cm change can jump a whole step.

Two changes make it smooth:

1. **Average, don't pick.** Each cell is the mean of the samples it covers.
2. **Scale to the day's range** instead of a fixed 0-8 ft, so the 8 levels are spent where the curve actually moves.

{FENCE}python
def sparkline(heights: list[float], width: int = 48) -> str:
    step = len(heights) / width
    cells = [mean(heights[int(i * step):int((i + 1) * step)]) for i in range(width)]
    lo, hi = min(cells), max(cells)
    return "".join(BLOCKS[round((h - lo) / (hi - lo or 1) * 7)] for h in cells)
{FENCE}

With your screenshot's data the low-tide trough is now one clean dip.""",
          lead="", image="tide"),
        T("write a short release note for 0.4.0",
          """## tidepool 0.4.0

**New**
- `tidepool forecast --hourly` shows the next 12 hours as a table.
- Pass a place name (`tidepool forecast "Monterey"`) instead of coordinates.
- Responses are cached for 10 minutes; `--fresh` skips the cache, `tidepool cache clear` empties it.

**Fixed**
- Hourly times were shown in GMT instead of the place's own time zone.
- The tide sparkline was jagged around low tide.

Thanks to everyone who reported the time zone bug.""",
          C("git log --oneline v0.3.2..HEAD",
            "a91c2e4 Cache API responses for 10 minutes\n"
            "6f0d1b8 Smooth the tide sparkline\n"
            "3c77e95 Fix hourly times: ask open-meteo for local time\n"
            "e24b0a1 Add --hourly to forecast\n"
            "9d81f3a Look places up by name", "Commits since the last release")),
    ], model=SONNET),
    S("tidepool", "Look places up by name", 9, 15.3, [
        T("let people pass a place name instead of lat/lon. use open-meteo's geocoding endpoint",
          f"""`tidepool forecast` now takes a name or coordinates:

{FENCE}text
tidepool forecast "Monterey"
tidepool forecast 36.60,-121.89
{FENCE}

`resolve()` tries to parse `lat,lon` first; anything else goes to `geocoding-api.open-meteo.com/v1/search` with `count=5`. One match is used directly. Several matches print a short numbered list (name, region, country) and ask - unless stdin is not a terminal, where the first match wins and a note goes to stderr, so scripts keep working.

The chosen place is remembered in `~/.config/tidepool/places.toml`, so `tidepool forecast monterey` is instant the second time.""",
          C("uv add httpx", "Resolved 18 packages in 211ms\nInstalled 1 package in 9ms\n + httpx==0.28.1", "Add httpx"),
          C('uv run tidepool forecast "Monterey"',
            "Monterey, California, United States\n"
            " Sat  16° / 9°   sunny\n Sun  15° / 10°  fog then sun\n Mon  14° / 10°  light rain", "Try a place name")),
    ]),
    # tidepool's first folder, before it was renamed - gone now.
    S("tidepool-old", "Scaffold the CLI", 19, 11.0, [
        T("set up a python cli called tidepool with click, uv, and a pytest skeleton",
          f"""The project is set up:

{FENCE}text
tidepool/
  pyproject.toml        uv, click, rich; pytest as a dev dependency
  src/tidepool/
    __init__.py
    cli.py              the `tidepool` group with `forecast` and `tides`
  tests/
    test_cli.py         CliRunner smoke test
{FENCE}

`uv run tidepool --help` works and the one test passes. The entry point is `tidepool = "tidepool.cli:main"` in `[project.scripts]`, so `uv tool install .` puts it on your PATH.""",
          C("uv init --package tidepool", "Initialized project `tidepool` at `tidepool`", "Create the package"),
          C("uv run pytest -q", ".                                                              [100%]\n1 passed in 0.09s", "Run the test")),
        T("what's a good way to structure the forecast vs tides commands?",
          """Keep the commands thin and put the work in modules that know nothing about click:

- `cli.py` - parses arguments, calls one function, prints. No HTTP, no maths.
- `client.py` - talks to the APIs and returns plain dicts.
- `tides.py` - the harmonic maths: heights from constituents, highs and lows.
- `render.py` - turns data into `rich` tables and sparklines.

That way `forecast` and `tides` share `client` and `render`, the tide maths can be tested with fixed numbers and no network, and a future `--json` flag is a second renderer rather than a rewrite.""",
          ),
    ], model=SONNET),
    S("tidepool-old", "Pick a weather API", 18, 16.0, [
        T("compare open-meteo and the NWS api for this",
          """For a small CLI, **open-meteo** is the better fit:

| | open-meteo | NWS (api.weather.gov) |
|---|---|---|
| Coverage | worldwide | United States only |
| Key | none | none, but a User-Agent is required |
| Calls | one request for daily + hourly | `/points` first, then a second request for the grid |
| Marine data | yes (wave height, swell) | no |
| Units | metric or imperial by parameter | mixed, per field |

NWS is the authority for US warnings and alerts, so it could be a later `tidepool alerts` command. For forecasts, open-meteo's single call and worldwide coverage keep the code simpler.""",
          ),
    ]),

    # ── pantry: a recipe site in SvelteKit ──────────────────────────────────
    S("pantry", "Ingredient scaling", 1, 14.2, [
        T("recipes should scale: a servings stepper that multiplies every ingredient quantity",
          f"""Added a servings stepper to the recipe page. Quantities are stored as numbers with a unit, so scaling is one multiplication per line:

{FENCE}ts
export function scale(line: Ingredient, from: number, to: number): Ingredient {{
  if (line.qty == null) return line;            // "salt, to taste"
  return {{ ...line, qty: line.qty * (to / from) }};
}}
{FENCE}

- The stepper is `ServingsStepper.svelte`, min 1, max 48, and the choice is in the URL (`?serves=6`) so a scaled recipe can be shared.
- Display goes through `formatQty()`, which turns `0.333` into `1/3` and `1.5` into `1 1/2`.
- Lines without a number ("a pinch", "to taste") are left alone.

`npm run check` is clean and the new `scale.test.ts` covers halving, doubling and the no-number case.""",
          C("npm run check", "> pantry@0.9.0 check\n> svelte-kit sync && svelte-check\n\nsvelte-check found 0 errors and 0 warnings", "Type-check"),
          C("npm run test -- scale",
            " ✓ src/lib/scale.test.ts (6 tests) 4ms\n\n Test Files  1 passed (1)\n      Tests  6 passed (6)", "Run the scaling tests"),
          lead="I'll check how ingredients are stored before adding the stepper."),
        T("1.5 eggs is silly. round counts of whole things, keep weights exact",
          f"""Agreed - eggs and onions come whole, flour does not. Each unit now has a **kind**:

- **count** (egg, clove, onion, lemon): rounded to the nearest half for 1-3, and to a whole number above that. "1.5 eggs" becomes "2 eggs" when scaling up and "1 egg" when scaling down - rounding toward the original recipe.
- **weight / volume** (g, ml, cup, tbsp): kept exact, then shown as a friendly fraction.

{FENCE}ts
const COUNT_UNITS = new Set(['', 'egg', 'clove', 'onion', 'lemon', 'can']);
if (COUNT_UNITS.has(line.unit)) qty = roundCount(qty, to > from ? 'up' : 'down');
{FENCE}

When rounding changes a count by more than 25%, the line gets a small "≈" so the cook knows it was adjusted.""",
          ),
    ]),
    S("pantry", "Full-text search", 4, 20.4, [
        T("add search over titles and ingredients. sqlite FTS5?",
          f"""Yes - FTS5 is built into the SQLite we already ship, and it is plenty for a few thousand recipes. I added a contentless index kept in step by triggers:

{FENCE}sql
CREATE VIRTUAL TABLE recipe_fts USING fts5(
  title, ingredients, content='', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER recipe_ai AFTER INSERT ON recipes BEGIN
  INSERT INTO recipe_fts(rowid, title, ingredients)
  VALUES (new.id, new.title, new.ingredients_text);
END;
{FENCE}

- The migration backfills the index from existing rows.
- `/search?q=` ranks with `bm25(recipe_fts, 3.0, 1.0)` so a title match outweighs an ingredient match.
- `remove_diacritics` makes "jalapeno" find "jalapeño".""",
          C("npx drizzle-kit generate", "Reading config file 'drizzle.config.ts'\n3 tables\n[✓] Your SQL migration file ➜ drizzle/0007_recipe_fts.sql 🚀", "Generate the migration"),
          C("npm run dev", "  VITE v6.2.0  ready in 412 ms\n\n  ➜  Local:   http://localhost:5173/\n  ➜  Network: use --host to expose", "Start the dev server")),
        T("searching 'chick' should find chickpea and chicken",
          f"""FTS5 matches whole tokens, so `chick` only found a recipe with the word "chick". The search box now turns each word into a **prefix query**:

{FENCE}ts
const match = q.trim().split(/\\s+/).map(w => `"${{w.replace(/"/g, '')}}"*`).join(' ');
{FENCE}

So `chick` becomes `"chick"*` and finds chickpea and chicken; `chick lem` finds the lemon chicken. Quoting each word keeps a stray `-` or `:` in the box from being read as FTS syntax. I also added `prefix='2 3'` to the index so short prefixes stay fast.""",
          ),
    ], model=SONNET),
    S("pantry", "Resize photo uploads", 11, 10.1, [
        T("recipe photos upload at 6MB from phones. resize on upload to 1600px webp",
          f"""Uploads are resized on the server with `sharp` before they are stored:

{FENCE}ts
const out = await sharp(buffer)
  .rotate()                                   // respect the phone's EXIF orientation
  .resize({{ width: 1600, height: 1600, fit: 'inside', withoutEnlargement: true }})
  .webp({{ quality: 80 }})
  .toBuffer();
{FENCE}

- A 6 MB phone photo comes out around **180-250 KB**.
- `.rotate()` with no argument fixes sideways photos, then strips the EXIF (and its GPS position).
- A 400 px thumbnail is made at the same time for the recipe grid.

`npm run build` passes; sharp's prebuilt binary is picked up for both Windows and the Linux server.""",
          C("npm i sharp", "added 3 packages, and audited 412 packages in 4s\n\nfound 0 vulnerabilities", "Install sharp"),
          C("npm run build", "vite v6.2.0 building SSR bundle for production...\n✓ 214 modules transformed.\n✓ built in 3.81s\n\nRun npm run preview to preview your production build locally.", "Build")),
    ]),
    # pantry's first prototype folder - gone, and never filed in Sijil.
    S("pantry-prototype", "Static recipe card", 20, 13.0, [
        T("make a static html prototype of a recipe card with print styles",
          """Here is `card.html`: a single recipe card with the photo, title, servings, ingredients and steps. The `@media print` block hides the navigation, puts the ingredients in two columns and avoids breaking a step across pages (`break-inside: avoid`). Open it and press Ctrl+P to see the printed version.""",
          ),
    ]),
    S("pantry-prototype", "Astro or SvelteKit", 17, 19.0, [
        T("would astro be simpler than sveltekit for this?",
          """For a read-only recipe collection, Astro would be simpler. Once you want accounts, saved recipes, search and uploads, SvelteKit's server routes and form actions save you from bolting a backend onto Astro. Since the plan includes uploads and search, I'd go with SvelteKit.""",
          ),
    ]),

    # ── lantern: a small canvas game in TypeScript ──────────────────────────
    S("lantern", "Walls block the light", 0, 21.5, ago=4.5, turns=[
        T("the lantern's light should be blocked by walls. right now it shines through",
          f"""The light now stops at walls. Instead of a fixed radial gradient, each frame builds a **visibility polygon** from the lantern and fills only that:

1. Collect the wall segments within the light radius.
2. Cast a ray toward every segment end (plus two rays ±0.0001 rad either side, to see past corners).
3. Keep the nearest hit of each ray, sort by angle, and fill the polygon with the gradient as a clip.

{FENCE}ts
for (const angle of angles) {{
  const hit = nearestHit(origin, angle, segments) ?? pointAt(origin, angle, radius);
  points.push(hit);
}}
ctx.save();
ctx.beginPath(); points.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
ctx.clip();
ctx.fillStyle = lightGradient; ctx.fillRect(0, 0, w, h);
ctx.restore();
{FENCE}

The agent confirmed walls are already stored as tile edges, so no level files had to change. Tests pass.""",
          A("Explore", "How lighting is drawn",
            "How is the lantern's light drawn today? Find the render code, how walls are stored per level, and anything that already does line-of-sight.",
            "Lighting is drawn in `src/render/light.ts` - `drawLight()` fills a radial gradient centred on the player with `globalCompositeOperation = 'lighter'`. Nothing clips it.\n\nWalls: each level's tiles are parsed in `src/level/load.ts`; `buildEdges()` already merges adjacent wall tiles into straight segments (`level.edges: Segment[]`) for collision.\n\nLine of sight: `src/ai/sees.ts` has `segmentIntersect()` used by the moths - reusable for ray casting."),
          C("npm run test", " ✓ src/render/light.test.ts (5)\n ✓ src/level/load.test.ts (9)\n ✓ src/ai/sees.test.ts (4)\n\n Test Files  3 passed (3)\n      Tests  18 passed (18)", "Run the tests")),
        T("it drops to 40fps on level 3. profile it",
          """Level 3 has 212 wall segments, and every frame cast ~640 rays against all of them: about **135,000 intersection tests per frame**. Two changes bring it back to a steady 60 fps:

- **Only nearby walls.** Segments go in a uniform grid (64 px cells) once at load; each frame reads only the cells inside the light radius - 30-40 segments instead of 212.
- **No duplicate angles.** Neighbouring segments share endpoints, so angles are de-duplicated before casting (640 → ~260 rays).

| | before | after |
|---|---|---|
| intersection tests / frame | 135,680 | 9,100 |
| light pass | 14.2 ms | 1.1 ms |
| fps on level 3 | 40 | 60 |

The bench is in `bench/light.bench.ts` so this can be checked again when levels grow.""",
          C("npm run bench -- light",
            " ✓ bench/light.bench.ts\n   name                     hz      min     max    mean\n"
            " · light pass (level 3)   906.12  0.98ms  1.44ms  1.10ms\n"
            " · light pass (level 1)  2,811.40  0.31ms  0.52ms  0.36ms", "Benchmark the light pass")),
    ]),
    S("lantern", "Save slots", 3, 16.4, [
        T("add three save slots in localStorage with a version field so old saves don't crash new builds",
          f"""Saves now live in three slots, `lantern.save.1` to `.3`, each a JSON object with a `version`:

{FENCE}ts
interface SaveV2 {{ version: 2; level: number; oil: number; found: string[]; savedAt: number }}

export function load(slot: number): SaveV2 | null {{
  const raw = localStorage.getItem(`lantern.save.${{slot}}`);
  if (!raw) return null;
  try {{ return migrate(JSON.parse(raw)); }} catch {{ return null; }}
}}
{FENCE}

- `migrate()` upgrades a version 1 save (no `found` list) by adding an empty one; an unknown future version returns `null` and the slot shows as "made by a newer version" instead of crashing.
- The title screen shows each slot's level, oil and when it was saved.

Six tests cover empty, broken JSON, v1 → v2 and a future version.""",
          C("npm run test -- save", " ✓ src/save/save.test.ts (6)\n\n Test Files  1 passed (1)\n      Tests  6 passed (6)", "Run the save tests")),
    ], model=SONNET),
    S("lantern", "Level select screen", 8, 19.2, [
        T("add a level select screen that only shows levels you've reached",
          """The level select screen is in `src/scenes/LevelSelect.ts`. It reads the furthest level from the save slot, draws reached levels as lit lanterns and the rest as unlit outlines, and arrow keys or the mouse pick one. Locked levels cannot be chosen but show their name, so players know what is ahead. The build passes and the bundle grew by 3 KB.""",
          C("npm run build", "vite v6.2.0 building for production...\n✓ 48 modules transformed.\ndist/index.html          0.46 kB\ndist/assets/index.js   61.20 kB │ gzip: 21.04 kB\n✓ built in 612ms", "Build")),
    ]),

    # ── quill: a Markdown parser in Rust ────────────────────────────────────
    S("quill", "Emphasis edge cases", 1, 9.5, [
        T("`**foo*bar**` parses wrong. check it against the commonmark spec examples",
          f"""Four spec examples failed, all from the same cause: quill closed emphasis as soon as it found a matching delimiter, ignoring CommonMark's **rule of 3** - when one side of a pair can both open and close, the pair is only valid if the sum of the run lengths is not a multiple of 3 (unless both are).

{FENCE}rust
fn can_pair(opener: &Delim, closer: &Delim) -> bool {{
    if (opener.both || closer.both) && (opener.len + closer.len) % 3 == 0 {{
        return opener.len % 3 == 0 && closer.len % 3 == 0;
    }}
    true
}}
{FENCE}

With that check in `process_emphasis()`, `**foo*bar**` gives `<strong>foo*bar</strong>` as the spec says. All 132 emphasis examples pass now.""",
          C("cargo test --test spec -- emphasis",
            "running 132 tests\n...\nfailures:\n    spec::example_411\n    spec::example_412\n    spec::example_429\n    spec::example_433\n\n"
            "test result: FAILED. 128 passed; 4 failed; 0 ignored; finished in 0.21s", "Run the emphasis spec tests", failed=True),
          C("cargo test --test spec -- emphasis", "running 132 tests\n\ntest result: ok. 132 passed; 0 failed; 0 ignored; finished in 0.19s", "Run them again")),
        T("how fast is it now vs pulldown-cmark?",
          """On the bench corpus (the CommonMark spec plus 40 README files, 1.9 MB):

| parser | time | throughput |
|---|---|---|
| quill | 6.8 ms | 279 MB/s |
| pulldown-cmark 0.13 | 5.9 ms | 322 MB/s |

quill is about 15% slower. The profile points at inline parsing: every `*` and `_` pushes a delimiter even inside code spans, which are only recognised later. Scanning code spans first would skip most of that work; I'd expect it to close most of the gap. The rule-of-3 fix itself costs nothing measurable.""",
          C("cargo bench --bench inline",
            "inline/quill            time:   [6.7712 ms 6.8040 ms 6.8391 ms]\n"
            "inline/pulldown-cmark   time:   [5.8820 ms 5.9101 ms 5.9409 ms]", "Benchmark against pulldown-cmark")),
    ]),
    S("quill", "Errors that point at the column", 5, 13.1, [
        T("errors should point at the column, like rustc does",
          f"""Errors now carry a span and print the line with a caret under the problem:

{FENCE}text
error: unclosed link destination
 --> README.md:12:24
   |
12 | See the [guide](docs/guide.md for details.
   |                ^ this `(` is never closed
{FENCE}

`ParseError` holds `{{ line, col, len, message, help }}`; `Display` renders the snippet with the line number gutter, and `col` counts characters, not bytes, so the caret lands right under Arabic or emoji text too.""",
          C("cargo run --example errors",
            "error: unclosed link destination\n --> README.md:12:24\n   |\n12 | See the [guide](docs/guide.md for details.\n   |                ^ this `(` is never closed", "Show a sample error")),
    ], model=SONNET),
    S("quill", "Fuzz the inline parser", 12, 17.3, [
        T("set up cargo-fuzz for the inline parser",
          """`fuzz/fuzz_targets/inline.rs` feeds arbitrary bytes (as lossy UTF-8) to `parse_inline()` and checks two things: it never panics, and rendering is stable (`render(parse(render(parse(x))))` equals `render(parse(x))`). The seed corpus is the spec examples. A first 60-second run found one panic - an index past the end on a lone trailing backslash - fixed in `escape.rs` with a test.""",
          C("cargo fuzz run inline -- -max_total_time=60",
            "#2048\tpulse  cov: 1873 ft: 6114 corp: 412/18Kb exec/s: 2048 rss: 61Mb\n"
            "Done 121734 runs in 61 second(s)", "Fuzz for a minute")),
    ]),

    # ── porchlight: home automation scripts in Python ───────────────────────
    S("porchlight", "Porch light at sunset", 2, 18.6, [
        T("turn the porch light on at sunset and off at 23:30. use astral for the sunset time",
          f"""The schedule is in `porchlight/schedule.py`. Each day at 00:05 it works out the day's sunset with `astral` for the location in `config.yaml`, then schedules two jobs:

{FENCE}python
def plan_day(today: date) -> list[Job]:
    s = sun(CITY.observer, date=today, tzinfo=CITY.timezone)
    return [
        Job(at=s["sunset"], topic="shellies/porch/relay/0/command", payload="on"),
        Job(at=datetime.combine(today, time(23, 30), CITY.timezone), topic=..., payload="off"),
    ]
{FENCE}

If sunset is already past when the service starts (a restart in the evening), the light is switched on straight away rather than waiting until tomorrow. `--dry-run` prints the plan without sending anything to MQTT.""",
          C("uv run python -m porchlight --dry-run",
            "porch light plan for today\n  17:52  on   (sunset)\n  23:30  off\nnothing sent: --dry-run", "Print today's plan")),
        T("the motion sensor fires 5 times a second. debounce it to one event per 30s",
          f"""Motion events now go through a small debouncer: the first event turns the light on, later ones within 30 s only extend the timer.

{FENCE}python
class Debounce:
    def __init__(self, seconds: float):
        self.seconds, self.last = seconds, 0.0

    def __call__(self, now: float) -> bool:
        fire = now - self.last >= self.seconds
        if fire:
            self.last = now
        return fire
{FENCE}

The light stays on for 3 minutes after the **last** motion, not the first, so walking around the porch does not leave you in the dark. Tests use a fake clock and cover a burst of 150 events (one fires) and two events 31 s apart (both fire).""",
          C("uv run pytest -q", "..........                                                     [100%]\n10 passed in 0.33s", "Run the tests")),
    ], model=SONNET),
    S("porchlight", "Run it as a service", 6, 11.2, [
        T("make it a systemd service on the raspberry pi",
          f"""Added `deploy/porchlight.service` as a **user** service, so it runs without root:

{FENCE}ini
[Unit]
Description=porchlight - porch and garden lights
After=network-online.target

[Service]
ExecStart=%h/porchlight/.venv/bin/python -m porchlight
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
{FENCE}

Install with `systemctl --user enable --now porchlight`, and run `loginctl enable-linger` once so it starts at boot without anyone logged in. Logs are in `journalctl --user -u porchlight`.""",
          C("systemctl --user status porchlight",
            "● porchlight.service - porchlight - porch and garden lights\n     Loaded: loaded (~/.config/systemd/user/porchlight.service; enabled)\n"
            "     Active: active (running) since Sat 11:14:02; 3s ago\n   Main PID: 2291 (python)", "Check the service")),
    ]),
    S("porchlight", "إطفاء الأضواء عند الخروج", 13, 21.0, [
        T("اكتب لي سكربت يطفئ كل الأضواء إذا لم يكن أحد في البيت لمدة ٢٠ دقيقة",
          f"""أضفت قاعدة جديدة في `porchlight/away.py`: تراقب هواتف أفراد العائلة على الشبكة المحلية، وإذا غاب الجميع لمدة **٢٠ دقيقة** متواصلة تُطفأ كل الأضواء.

{FENCE}python
AWAY_AFTER = timedelta(minutes=20)

def check(now: datetime) -> None:
    if any(phone.seen_within(AWAY_AFTER, now) for phone in PHONES):
        return
    for light in ALL_LIGHTS:
        mqtt.publish(light.command_topic, "off")
{FENCE}

- يُعدّ الهاتف موجوداً إذا ظهر على الراوتر خلال آخر ٢٠ دقيقة، فلا تنطفئ الأضواء لأن هاتفاً دخل وضع توفير الطاقة لدقيقة.
- ضوء الشرفة مستثنى بعد الغروب، كي لا تعود إلى بيت مظلم.
- الأسماء والعناوين في `config.yaml` تحت `phones:`.""",
          ),
    ]),
]


# ── the story: everything the user wrote ────────────────────────────────────

NOTES = [
    # project, folder, title, body, markdown, day, hour
    ("tidepool", "Release", "Release checklist", f"""Before tagging a new version of tidepool.

## Steps

1. Bump `version` in `pyproject.toml`
2. Update `CHANGELOG.md` - one line per change, newest first
3. Run the suite on the oldest and newest Python
   - `uv run --python 3.11 pytest -q`
   - `uv run --python 3.13 pytest -q`
4. Tag and push

## Publishing

{FENCE}bash
git tag -a v0.4.0 -m "tidepool 0.4.0"
git push origin v0.4.0
{FENCE}

**Never** run `uv publish` by hand: the upload to PyPI runs in CI on the tag.

## Supported Pythons

| Python | Status |
|---|---|
| 3.11 | supported |
| 3.13 | supported |
""", True, 0, 11.5),
    ("tidepool", None, "API notes", """open-meteo
- no key, 10k calls a day is plenty
- timezone=auto gives local times + utc_offset_seconds
- marine data: marine-api.open-meteo.com/v1/marine (wave height, swell period)

tides
- harmonic constituents per station, M2 dominates on this coast
- heights every 6 minutes -> average into the sparkline cells, don't pick""", False, 2, 22.0),
    ("pantry", None, "Scaling rules", """## Scaling rules

- **Weights and volumes** stay exact, shown as friendly fractions (1/3 cup)
- **Counts** (eggs, cloves, lemons) round to a half up to 3, whole numbers above
- Round toward the original recipe: up when scaling up, down when scaling down
- A count changed by more than 25% gets a `≈`
- "To taste" and "a pinch" never scale
""", True, 1, 15.0),
    ("pantry", None, "Search ideas", """search
- prefix match per word ("chick" -> chickpea, chicken)
- title weighs 3x ingredients
- later: filter by time (< 30 min), by diet tag
- try trigram tokenizer if typos become a problem""", False, 4, 21.0),
    ("lantern", None, "Level ideas", """level 4 - the mill: the light flickers when the wheel turns
level 5 - moths follow the lantern; hide the light to lose them
level 6 - two lanterns, swap between them
oil should matter more: running out = only a candle radius

art: keep walls dark blue, never pure black""", False, 3, 17.0),
    ("quill", None, "Benchmarks", """## Benchmarks

Corpus: the CommonMark spec + 40 READMEs, 1.9 MB.

| parser | time | MB/s |
|---|---|---|
| quill | 6.8 ms | 279 |
| pulldown-cmark | 5.9 ms | 322 |

Next: scan code spans *before* emphasis delimiters.
""", True, 1, 10.5),
    ("porchlight", None, "Wiring", """porch light: shelly relay, topic shellies/porch/relay/0
garden string lights: second relay, same box
motion sensor: zigbee, via zigbee2mqtt -> porch/motion
broker: mosquitto on the pi, port 1883, user porchlight

the pi is on the shelf in the hallway, ethernet""", False, 6, 12.0),
    (None, None, "أفكار للمشاريع القادمة", """أفكار للمشاريع القادمة

- تطبيق صغير لمواعيد سقي النباتات، يقرأ توقعات المطر من tidepool
- صفحة في pantry للوصفات الموسمية حسب الشهر
- لعبة lantern: مرحلة كاملة بلا ضوء إلا ضوء القمر

لا أبدأ أي شيء جديد قبل إصدار tidepool 0.4.0""", False, 5, 22.5),
    (None, None, "Shell snippets", f"""# Shell snippets

Find the biggest folders:

{FENCE}bash
du -sh */ | sort -h | tail -5
{FENCE}

Which process holds a port:

{FENCE}powershell
Get-NetTCPConnection -LocalPort 5173 | Select-Object OwningProcess
{FENCE}
""", True, 10, 9.0),
]

# project, text, done-day (None = open), links: ("note", title) or ("response", prompt start)
# The todo Claude answered (4.0), and what it said.
ASKED = "Why is the first forecast of the day so slow?\nIt takes about four seconds; the second one is instant."
ANSWERED = """The first run asks open-meteo **three times, one after the other**; every later run reads the cache.

- `client.py` asks for the place, then the forecast, then the marine data, and waits for each.
- `cached_get` keeps an answer 10 minutes, so the first run of a day never finds one.

What I would change, smallest first:

1. Keep a place's coordinates for good (`cache.py`): towns do not move. That is one request of the three.
2. Ask for forecast and marine together (`client.py`), in two threads.

Together about 1.3 seconds instead of 4. I read only; nothing was changed."""
MORNING = (
    "In lantern the light now stops at walls, and level 3 is back to a steady 60 fps after a drop to 40. Pantry's recipes "
    "scale with a servings stepper: eggs round to whole numbers, weights stay exact. Quill passes the four failing "
    "emphasis examples. Claude has answered why tidepool's first forecast is slow - begin there, then the 0.4.0 checklist.")

TODOS = [
    ("tidepool", "Write a man page for tidepool", None, []),
    ("tidepool", ASKED, None, [("note", "Release checklist")]),
    ("tidepool", "Cache forecast responses for 10 minutes", 0.5, [("response", "cache the API")]),
    ("tidepool", "Fix the UTC offset in --hourly", 0.6, [("response", "the times are off")]),
    ("tidepool", "Release 0.4.0 - go through the checklist", None, [("note", "Release checklist")]),
    ("pantry", "Scale fractions to nice numbers (1/3 cup, not 0.33)", None, [("note", "Scaling rules")]),
    ("pantry", "Try the trigram tokenizer for typos", None, [("note", "Search ideas")]),
    ("pantry", "Strip EXIF from uploaded photos", 9, []),
    ("lantern", "Tune the light falloff on level 3", None, [("media", "Level 3 light")]),
    ("lantern", "Moths should flee when the lantern is hidden", None, []),
    ("quill", "Fuzz the inline parser overnight", None, [("response", "set up cargo-fuzz")]),
    ("quill", "Scan code spans before emphasis delimiters", None, [("note", "Benchmarks")]),
    ("porchlight", "Move the MQTT password out of config.yaml", None, []),
    (None, "Renew the pantry domain before January", None, []),
]

# project, group, title, body, shell
COMMANDS = [
    ("tidepool", "Test", "Run the tests", "uv run pytest -q", "powershell"),
    ("tidepool", "Test", "Both Pythons", "uv run --python 3.11 pytest -q; uv run --python 3.13 pytest -q", "powershell"),
    ("tidepool", "Try it", "Hourly, Half Moon Bay", 'uv run tidepool forecast --hourly "Half Moon Bay"', "powershell"),
    ("tidepool", "Try it", "Tides this week", "uv run tidepool tides --days 7", "powershell"),
    ("pantry", "", "Dev server", "npm run dev", "powershell"),
    ("pantry", "", "Build", "npm run build", "powershell"),
    ("pantry", "", "Check types", "npm run check", "powershell"),
    ("lantern", "", "Dev server on the network", "npm run dev -- --host", "powershell"),
    ("lantern", "", "Light benchmark", "npm run bench -- light", "powershell"),
    ("quill", "", "Spec tests", "cargo test --test spec", "powershell"),
    ("quill", "", "Bench", "cargo bench --bench inline", "powershell"),
    ("porchlight", "", "Today's plan", "uv run python -m porchlight --dry-run", "powershell"),
]

PROJECTS = [  # name, colour - in the rail's order of first appearance
    ("tidepool", "teal"), ("pantry", "coral"), ("lantern", "gold"), ("quill", "violet"), ("porchlight", "sage"),
]


# ── pictures ────────────────────────────────────────────────────────────────

def _font(size: int):
    from PIL import ImageFont
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _mono(size: int):
    from PIL import ImageFont
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "cour.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def picture_tide() -> bytes:
    """A terminal-looking tide chart with a jagged low tide (invented numbers)."""
    import math
    from PIL import Image, ImageDraw
    w, h = 880, 420
    img = Image.new("RGB", (w, h), (24, 26, 30))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 30], fill=(40, 43, 50))
    for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
        d.ellipse([12 + i * 20, 10, 24 + i * 20, 22], fill=c)
    mono = _mono(17)
    d.text((24, 48), '$ tidepool tides "Half Moon Bay"', font=mono, fill=(200, 205, 215))
    d.text((24, 78), "Half Moon Bay - tide height (ft), next 24 h", font=mono, fill=(140, 200, 255))
    left, top, right, bottom = 70, 120, w - 30, h - 70
    d.line([left, bottom, right, bottom], fill=(80, 85, 95))
    d.line([left, top, left, bottom], fill=(80, 85, 95))
    for ft in range(0, 7, 2):
        y = bottom - (bottom - top) * ft / 6
        d.text((left - 34, y - 9), f"{ft}", font=mono, fill=(130, 135, 145))
        d.line([left, y, right, y], fill=(40, 44, 52))
    pts = []
    for i in range(240):
        t = i / 240 * 24
        hgt = 3.2 + 2.4 * math.cos((t - 3.1) / 12.42 * 2 * math.pi) + 0.6 * math.cos((t - 7) / 6.2 * 2 * math.pi)
        if hgt < 1.4:
            hgt += 0.35 * math.sin(i * 2.7) + 0.2 * math.cos(i * 5.1)
        pts.append((left + (right - left) * i / 239, bottom - (bottom - top) * max(0.1, hgt) / 6))
    d.line(pts, fill=(98, 197, 214), width=3)
    for hr in range(0, 25, 6):
        x = left + (right - left) * hr / 24
        d.text((x - 16, bottom + 10), f"{hr:02d}:00", font=mono, fill=(130, 135, 145))
    d.text((24, h - 34), "low 0.9 ft 09:12   high 5.8 ft 15:40", font=mono, fill=(200, 205, 215))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def picture_level() -> bytes:
    """Level 3 of the invented game: walls on a grid and the lantern's light."""
    from PIL import Image, ImageDraw
    cell, cols, rows = 40, 20, 12
    w, h = cols * cell, rows * cell
    img = Image.new("RGB", (w, h), (16, 20, 38))
    d = ImageDraw.Draw(img, "RGBA")
    walls = set()
    for x in range(cols):
        walls.add((x, 0)); walls.add((x, rows - 1))
    for y in range(rows):
        walls.add((0, y)); walls.add((cols - 1, y))
    for x in range(4, 9):
        walls.add((x, 4))
    for y in range(4, 10):
        walls.add((12, y))
    for x in range(14, 18):
        walls.add((x, 7))
    walls |= {(6, 8), (7, 8), (8, 8), (3, 7)}
    lx, ly = 9.5 * cell, 6.5 * cell
    poly = [(lx, ly), (lx + 110, ly - 230), (lx + 100, ly - 90), (12 * cell, 4 * cell), (12 * cell, 9.5 * cell),
            (lx + 40, ly + 200), (lx - 150, ly + 140), (lx - 210, ly - 40), (lx - 60, ly - 100)]
    d.polygon(poly, fill=(255, 210, 120, 70))
    for r, a in ((70, 60), (40, 70), (18, 90)):
        d.ellipse([lx - r, ly - r, lx + r, ly + r], fill=(255, 220, 140, a))
    for (x, y) in walls:
        d.rectangle([x * cell, y * cell, x * cell + cell - 1, y * cell + cell - 1], fill=(44, 58, 104),
                    outline=(60, 78, 134))
    d.ellipse([lx - 8, ly - 8, lx + 8, ly + 8], fill=(255, 236, 170))
    d.text((cell + 8, cell + 6), "level 3 - the cellar", font=_font(18), fill=(220, 226, 240))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def picture_card() -> bytes:
    """A wireframe of the invented recipe page."""
    from PIL import Image, ImageDraw
    w, h = 760, 520
    img = Image.new("RGB", (w, h), (250, 247, 240))
    d = ImageDraw.Draw(img)
    ink, soft = (60, 56, 50), (200, 192, 178)
    d.rounded_rectangle([30, 30, w - 30, h - 30], radius=14, outline=ink, width=2)
    d.rectangle([60, 60, 330, 250], outline=soft, width=2)
    d.line([60, 60, 330, 250], fill=soft, width=2)
    d.line([60, 250, 330, 60], fill=soft, width=2)
    d.text((360, 62), "Lemon chickpea stew", font=_font(26), fill=ink)
    d.text((360, 104), "35 min  ·  serves", font=_font(16), fill=(120, 112, 100))
    d.rounded_rectangle([510, 100, 600, 128], radius=8, outline=ink, width=2)
    d.text((523, 103), "-  4  +", font=_font(17), fill=ink)
    d.text((360, 150), "Ingredients", font=_font(18), fill=ink)
    for i in range(5):
        d.line([360, 186 + i * 22, 360 + 180 - (i % 3) * 30, 186 + i * 22], fill=soft, width=6)
    d.text((60, 280), "Steps", font=_font(18), fill=ink)
    for i in range(6):
        d.line([60, 318 + i * 26, w - 70 - (i % 2) * 120, 318 + i * 26], fill=soft, width=6)
    d.text((w - 210, h - 60), "wireframe v2", font=_font(14), fill=(150, 140, 125))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


# ── the fake Claude Code folder ─────────────────────────────────────────────

# Tokens (3.20): what a start comes to, how long each CLAUDE.md is, in
# characters, and how fast a conversation grows.
START = {OPUS: 41_000, SONNET: 38_000, HAIKU: 33_000}
INSTRUCTIONS = {"lantern": 52_000, "quill": 6_400}
GROWS = {"tidepool": 5_200, "lantern": 7_400, "pantry": 4_300}


def reads(sid: str, turn: int) -> int:
    """How many files Claude looks at before it does anything in a turn: steps
    Sijil shows nowhere, and most of what a conversation costs."""
    return 9 + uuid.uuid5(NS, f"{sid}:reads:{turn}").int % 16


def agent_log(path: Path, cwd: str, sid: str, stamp: float) -> None:
    """An agent's own log, beside its session's: ten steps on a small model."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for i in range(10):
            fh.write(json.dumps({"type": "assistant", "isSidechain": True, "cwd": cwd, "sessionId": sid,
                                 "uuid": str(uuid.uuid5(NS, f"{path.stem}:{i}")), "timestamp": iso(stamp + i * 6),
                                 "message": {"id": f"msg_{path.stem}_{i}", "type": "message", "role": "assistant", "model": SONNET,
                                             "content": [{"type": "text", "text": "Looking."}],
                                             "usage": {"input_tokens": 4, "output_tokens": 900,
                                                       "cache_read_input_tokens": 19_000 + i * 6_000,
                                                       "cache_creation_input_tokens": 6_000}}}) + "\n")


def write_session(claude: Path, code: Path, session: dict, tide_png: bytes) -> dict:
    """One session log, as Claude Code writes it. Returns where and when."""
    cwd = str(code / session["project"])
    sid = str(uuid.uuid5(NS, f"session:{session['project']}:{session['title']}"))
    folder = claude / "projects" / mangle(cwd)
    folder.mkdir(parents=True, exist_ok=True)
    clock = at(session["day"], session["hour"])
    # A turn takes ~8 minutes; a session today must have ended by now.
    length = sum(240 + 90 * len(t["steps"]) + 5 * reads(sid, i) for i, t in enumerate(session["turns"])) + 300
    if session["ago"]:
        clock = NOW - session["ago"] * 3600 - length
    elif clock + length > NOW - 900:
        clock = NOW - 900 - length
    start = clock
    lines: list[dict] = []
    parent = None
    n = 0

    def base(kind: str) -> dict:
        nonlocal n
        n += 1
        return {"parentUuid": parent, "isSidechain": False, "userType": "external", "cwd": cwd,
                "sessionId": sid, "version": CLAUDE_VERSION, "gitBranch": session["branch"], "type": kind,
                "uuid": str(uuid.uuid5(NS, f"{sid}:{n}")), "timestamp": iso(clock)}

    def push(record: dict, seconds: float) -> None:
        nonlocal parent, clock
        lines.append(record)
        parent = record["uuid"]
        clock += seconds

    # What Claude has in front of it: the start, then more with every step.
    context, before = START[session["model"]] + INSTRUCTIONS.get(session["project"], 1800) // 3, 0
    grows = GROWS.get(session["project"], 3_600)

    def attached(**what: object) -> None:
        rec = base("attachment")
        rec["attachment"] = what
        push(rec, 0)

    def assistant(content: list, seconds: float) -> None:
        nonlocal context, before
        rec = base("assistant")
        made, read = context - before, before
        wrote = 300 + len(json.dumps(content)) // 3
        rec["message"] = {"id": f"msg_{rec['uuid'][:20].replace('-', '')}", "type": "message", "role": "assistant",
                          "model": session["model"], "content": content, "stop_reason": None,
                          "usage": {"input_tokens": 6, "output_tokens": wrote, "cache_read_input_tokens": read,
                                    "cache_creation_input_tokens": made,
                                    "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": made}}}
        before = context
        context += wrote + grows + int(rec["uuid"][:4], 16) % (grows // 2)
        rec["requestId"] = f"req_{rec['uuid'][:22].replace('-', '')}"
        push(rec, seconds)

    lines.append({"type": "ai-title", "aiTitle": session["title"], "sessionId": sid})
    first_prompt = ""
    for number, turn in enumerate(session["turns"]):
        rec = base("user")
        if turn["image"]:
            data = base64.b64encode(tide_png).decode()
            rec["message"] = {"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
                {"type": "text", "text": turn["prompt"]}]}
        else:
            rec["message"] = {"role": "user", "content": turn["prompt"]}
        push(rec, 20)
        if not first_prompt:
            # What Claude Code logs of the start (3.20 sizes it).
            first_prompt = turn["prompt"]
            attached(type="instructions", files=[
                {"path": str(claude / "CLAUDE.md"), "content": "x" * 240},
                {"path": str(code / session["project"] / "CLAUDE.md"), "content": "x" * INSTRUCTIONS.get(session["project"], 1800)},
                {"path": str(folder / "memory" / "MEMORY.md"), "content": "x" * 620}])
            attached(type="skill_listing", content="x" * 21000, skillCount=74)
            attached(type="agent_listing_delta", addedTypes=["a"] * 9, addedLines=["x" * 260] * 9)
            attached(type="deferred_tools_delta", addedNames=["t"] * 46, addedLines=["x" * 38] * 46)
            attached(type="mcp_instructions_delta", addedNames=["context7", "sijil"], addedBlocks=["x" * 1750, "x" * 460])
        if turn["lead"]:
            assistant([{"type": "text", "text": turn["lead"]}], 15)
        for i in range(reads(sid, number)):
            assistant([{"type": "tool_use", "id": f"toolu_{uuid.uuid5(NS, f'{sid}:read:{number}:{i}').hex[:24]}", "name": "Read",
                        "input": {"file_path": str(code / session["project"] / "README.md")}}], 5)
        for i, step in enumerate(turn["steps"]):
            tid = f"toolu_{uuid.uuid5(NS, f'{sid}:tool:{n}:{i}').hex[:24]}"
            if step["kind"] == "command":
                assistant([{"type": "tool_use", "id": tid, "name": "Bash",
                            "input": {"command": step["command"], "description": step["title"]}}], 25)
                res = base("user")
                if step["failed"]:
                    text = f"Error: Exit code 1\n{step['output']}"
                    res["message"] = {"role": "user", "content": [
                        {"tool_use_id": tid, "type": "tool_result", "content": text, "is_error": True}]}
                    res["toolUseResult"] = text
                else:
                    res["message"] = {"role": "user", "content": [
                        {"tool_use_id": tid, "type": "tool_result", "content": step["output"], "is_error": False}]}
                    res["toolUseResult"] = {"stdout": step["output"], "stderr": "", "interrupted": False,
                                            "isImage": False}
                push(res, 30)
            else:
                assistant([{"type": "tool_use", "id": tid, "name": "Agent",
                            "input": {"description": step["title"], "prompt": step["prompt"],
                                      "subagent_type": step["agent"]}}], 70)
                res = base("user")
                agent_id = uuid.uuid5(NS, f"{sid}:agent:{i}").hex[:17]
                res["message"] = {"role": "user", "content": [
                    {"tool_use_id": tid, "type": "tool_result", "content": [{"type": "text", "text": step["report"]}]}]}
                res["toolUseResult"] = {"status": "completed", "prompt": step["prompt"], "agentId": agent_id,
                                        "content": [{"type": "text", "text": step["report"]}],
                                        "totalDurationMs": 48211, "totalTokens": 23110, "totalToolUseCount": 9}
                push(res, 20)
                agent_log(folder / sid / "subagents" / f"agent-{agent_id}.jsonl", cwd, sid, clock - 90)
        assistant([{"type": "text", "text": turn["answer"]}], 200)
    with (folder / f"{sid}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for record in lines:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    mtime = clock
    os.utime(folder / f"{sid}.jsonl", (mtime, mtime))
    return {"sid": sid, "cwd": cwd, "folder": folder.name, "start": start,
            "end": mtime, "prompt": first_prompt, "prompts": [t["prompt"] for t in session["turns"]]}


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.lstrip("\n"), encoding="utf-8", newline="\n")


PROJECT_FILES = {
    "tidepool": {
        "README.md": """# tidepool

Weather and tides for the coast, in your terminal.

```text
tidepool forecast "Half Moon Bay"          the week
tidepool forecast --hourly "Half Moon Bay" the next 12 hours
tidepool tides --days 3                    highs, lows and a sparkline
```

Data from [open-meteo](https://open-meteo.com) - no API key needed.

## Install

```bash
uv tool install tidepool
```
""",
        "CLAUDE.md": """# tidepool - notes for Claude

- Python 3.11+, managed with uv. Run tests with `uv run pytest -q`.
- `cli.py` only parses and prints; HTTP lives in `client.py`, maths in `tides.py`.
- Every request goes through `cached_get()` - never call httpx directly.
- Times from open-meteo are local only with `timezone=auto`; always send it.
""",
        "docs/architecture.md": """# Architecture

```text
cli.py  ->  client.py  ->  open-meteo
   |           |
   v           v
render.py   tides.py (harmonics)
```

The cache lives in the user cache dir, one JSON file per request, 10 minutes.
""",
        "docs/tides.md": """# How tide heights are computed

Each station has harmonic constituents (amplitude, phase, speed). The height
at time t is the mean level plus the sum of every constituent's cosine. M2,
the principal lunar semidiurnal constituent, dominates on the Pacific coast.
""",
        "CHANGELOG.md": "# Changelog\n\n## 0.4.0 (unreleased)\n- --hourly, place names, response cache\n",
    },
    "pantry": {
        "README.md": """# pantry

A small recipe site: scale any recipe, search titles and ingredients, print a
clean card for the kitchen.

Built with SvelteKit and SQLite.

```bash
npm install
npm run dev
```
""",
        "CLAUDE.md": """# pantry - notes for Claude

- SvelteKit 2, Svelte 5 runes, TypeScript strict. `npm run check` must be clean.
- SQLite through drizzle; migrations with `npx drizzle-kit generate`.
- Quantities are numbers + units; never store "1 1/2" as text.
""",
        "docs/search.md": """# Search

FTS5 table `recipe_fts` over title and ingredients, kept in step by
triggers. Each word becomes a prefix query; titles weigh 3x.
""",
        "docs/deploy.md": "# Deploy\n\nadapter-node behind Caddy on a small VPS. Photos in `/var/lib/pantry/photos`.\n",
    },
    "lantern": {
        "README.md": """# lantern

A short puzzle game about carrying a lantern through dark places. Walls block
the light; oil runs out; moths follow you.

```bash
npm install
npm run dev
```
""",
        "CLAUDE.md": """# lantern - notes for Claude

- TypeScript + Vite, plain canvas 2D, no engine.
- 60 fps on level 3 is the bar: run `npm run bench -- light` after touching lighting.
- Saves are versioned (`version` field); add a step to `migrate()` for every change.
""",
        "docs/levels.md": """# Level format

Levels are text grids: `#` wall, `.` floor, `L` lantern start, `o` oil, `m` moth.
`buildEdges()` merges wall tiles into segments for collision and light.
""",
    },
    "quill": {
        "README.md": """# quill

A CommonMark parser in Rust, small and fast, with error messages that point
at the column.

```rust
let html = quill::to_html("Hello, *world*!");
```

Passes the CommonMark 0.31 spec suite.
""",
        "CLAUDE.md": """# quill - notes for Claude

- `cargo test --test spec` runs the CommonMark examples; all must pass.
- Benchmarks: `cargo bench --bench inline`, compare against pulldown-cmark.
- No unsafe. No allocation in the inline scanner's hot loop.
""",
        "docs/design.md": """# Design

Two passes: block structure first (line by line), then inlines per block with
a delimiter stack (CommonMark's "process emphasis" algorithm).
""",
    },
    "porchlight": {
        "README.md": """# porchlight

Scripts for the porch and garden lights on a Raspberry Pi: on at sunset, off
at bedtime, motion with a sensible timeout, everything off when nobody's home.

Talks MQTT to the relays.
""",
        "CLAUDE.md": """# porchlight - notes for Claude

- Python 3.11 on a Raspberry Pi; runs as a systemd user service.
- `--dry-run` prints what would be sent and sends nothing; use it when testing.
- Topics and phones are in config.yaml - never hard-code them.
""",
        "docs/topics.md": "# MQTT topics\n\n- `shellies/porch/relay/0/command` - on / off\n- `porch/motion` - motion events from zigbee2mqtt\n",
    },
}

MEMORY = {
    "tidepool": {
        "MEMORY.md": "- [Time zones](timezones.md) - open-meteo is GMT unless timezone=auto\n- [Cache](cache.md) - every request goes through cached_get\n",
        "timezones.md": "---\nname: Time zones\n---\nopen-meteo returns GMT unless `timezone=auto` is sent. The hourly table bug came from this.\n",
        "cache.md": "---\nname: Cache\n---\nResponses are cached 10 minutes in the user cache dir. `--fresh` skips it.\n",
    },
    "pantry": {
        "MEMORY.md": "- [Units](units.md) - counts round, weights stay exact\n",
        "units.md": "---\nname: Units\n---\nCount units (egg, clove) round when scaling; weights and volumes stay exact.\n",
    },
    "quill": {
        "MEMORY.md": "- [Spec](spec.md) - all CommonMark examples must pass\n",
        "spec.md": "---\nname: Spec\n---\nThe rule of 3 for emphasis delimiters is easy to forget.\n",
    },
    "tidepool-old": {
        "MEMORY.md": "- [Layout](layout.md) - cli thin, work in modules\n",
        "layout.md": "---\nname: Layout\n---\ncli.py parses and prints; client.py fetches; tides.py does the maths.\n",
    },
    "pantry-prototype": {
        "MEMORY.md": "- [Print](print.md) - the card prints in two columns\n",
        "print.md": "---\nname: Print\n---\nThe prototype card uses break-inside: avoid for steps.\n",
    },
}


def build_claude(claude: Path, code: Path, sessions: list[dict]) -> None:
    """Everything else in the fake config folder."""
    def j(path: Path, data: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    write_text(claude / "CLAUDE.md", """# How I like to work

- Explain the why in commit messages, not the what.
- Prefer small, boring dependencies.
- Run the tests before saying something works.
- Ask before deleting anything outside the project.
""")
    for name, files in MEMORY.items():
        base = claude / "projects" / mangle(str(code / name)) / "memory"
        for fname, text in files.items():
            write_text(base / fname, text)

    j(claude / "settings.json", {
        "$schema": "https://json.schemastore.org/claude-code-settings.json",
        "model": "opus",
        "autoCompactWindow": 400000,
        "cleanupPeriodDays": 60,
        "showThinkingSummaries": True,
        "spinnerTipsEnabled": False,
        "permissions": {
            "defaultMode": "acceptEdits",
            "allow": ["Bash(uv run pytest:*)", "Bash(cargo test:*)", "Bash(npm run test:*)"],
        },
        "modelSettings": {OPUS: {"effortLevel": "high"}},
        "enabledPlugins": {"commit-helper@demo-plugins": True, "test-runner@demo-plugins": False},
        "skillOverrides": {"sql-review": "name-only"},
    })
    # A project of its own: quill asks for more effort and plan mode.
    j(code / "quill" / ".claude" / "settings.local.json", {"effortLevel": "xhigh", "permissions": {"defaultMode": "plan"}})
    j(code / "pantry" / ".mcp.json", {"mcpServers": {"playwright": {"command": "npx", "args": ["@playwright/mcp@latest"]}}})

    # A plugin market with two plugins, one on and one off.
    for name, version, about in (("commit-helper", "1.2.0", "Writes commit messages from the staged diff."),
                                 ("test-runner", "0.8.1", "Runs the project's tests and explains failures.")):
        root = claude / "plugins" / "cache" / "demo-plugins" / name / version
        j(root / ".claude-plugin" / "plugin.json", {"name": name, "version": version, "description": about})
        write_text(root / "skills" / name / "SKILL.md",
                   f"---\nname: {name}\ndescription: {about}\n---\n\n# {name}\n\n{about}\n")
        write_text(root / "commands" / f"{name.split('-')[0]}.md", f"---\ndescription: {about}\n---\n{about}\n")
    write_text(claude / "plugins" / "cache" / "demo-plugins" / "test-runner" / "0.8.1" / "agents" / "failure-explainer.md",
               "---\nname: failure-explainer\ndescription: Reads a failing test's output and explains the cause.\n---\nExplain the failure.\n")
    j(claude / "plugins" / "installed_plugins.json", {"version": 2, "plugins": {
        f"{name}@demo-plugins": [{"scope": "user", "version": version, "installedAt": iso(at(25, 10)),
                                  "lastUpdated": iso(at(4, 10)),
                                  "installPath": str(claude / "plugins" / "cache" / "demo-plugins" / name / version)}]
        for name, version in (("commit-helper", "1.2.0"), ("test-runner", "0.8.1"))}})

    for name, about in (("changelog", "Writes a CHANGELOG entry from the commits since the last tag."),
                        ("sql-review", "Reviews SQL migrations for locking and missing indexes.")):
        write_text(claude / "skills" / name / "SKILL.md", f"---\nname: {name}\ndescription: {about}\n---\n\n{about}\n")
    for name, about in (("test-writer", "Writes focused unit tests for a function, with edge cases."),
                        ("docs-reviewer", "Reads docs for stale commands and broken examples.")):
        write_text(claude / "agents" / f"{name}.md", f"---\nname: {name}\ndescription: {about}\n---\n\n{about}\n")

    # .claude.json: every folder Claude Code was opened in, the gone ones too.
    def entry(**more: object) -> dict:
        return {"allowedTools": [], "mcpContextUris": [], "mcpServers": {}, "enabledMcpjsonServers": [],
                "disabledMcpjsonServers": [], "hasTrustDialogAccepted": True, "projectOnboardingSeenCount": 4,
                "hasClaudeMdExternalIncludesApproved": False, **more}
    projects = {}
    for name in ("tidepool", "pantry", "lantern", "quill", "porchlight"):
        projects[(code / name).as_posix()] = entry(**({"disabledMcpServers": ["sqlite"]} if name == "quill" else {}))
    projects[(code / "tidepool-old").as_posix()] = entry(allowedTools=["Bash(uv run pytest:*)"])
    projects[(code / "pantry-prototype").as_posix()] = entry()
    projects[(code / "weather-api-sketch").as_posix()] = entry(projectOnboardingSeenCount=1)
    j(claude / ".claude.json", {
        "numStartups": 214, "theme": "dark", "installMethod": "native", "autoUpdates": True,
        "hasCompletedOnboarding": True,
        "mcpServers": {
            "context7": {"type": "stdio", "command": "npx", "args": ["-y", "@upstash/context7-mcp"]},
            "sqlite": {"type": "stdio", "command": "uvx",
                       "args": ["mcp-server-sqlite", "--db-path", str(code / "pantry" / "pantry.db")]},
        },
        "projects": projects,
    })

    # history.jsonl: the up-arrow list, prompts by folder.
    rows = []
    for s in sessions:
        for i, prompt in enumerate(s["prompts"]):
            rows.append({"display": prompt, "pastedContents": {}, "timestamp": int((s["start"] + i * 500) * 1000),
                         "project": s["cwd"]})
    sketch = str(code / "weather-api-sketch")
    for i, prompt in enumerate(("sketch a tiny FastAPI that proxies open-meteo and caches it",
                                "add a /health route", "is this worth keeping or fold it into tidepool?")):
        rows.append({"display": prompt, "pastedContents": {}, "timestamp": int(at(16, 20 + i * 0.2) * 1000),
                     "project": sketch})
    rows.sort(key=lambda r: r["timestamp"])
    with (claude / "history.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


# ── the notebook ────────────────────────────────────────────────────────────

def build_notebook(target: Path, code: Path, written: list[dict], pictures: dict[str, bytes]) -> dict:
    from sijil import __version__, media, morning, sessions
    from sijil.config import ensure_dirs
    from sijil.db import Database

    ensure_dirs()
    db = Database()
    db.set_settings({
        "last_seen_version": __version__,      # no What's new over the pictures
        "update_check": "off",                 # and no request to GitHub
        "sync_sessions_on_launch": False,      # the pictures stay the same
        "backup_on_launch": False,
        "media_backfilled": True, "prompts_full": True, "steps_read": True, "messages_read": True,
        "screenshots_dir": str(target / "screenshots"),   # never the real Pictures folder
        "screenshots_cleared_at": NOW,
        "hidden_tabs": ["pad", "cmem"],
        "theme": "dark",
    })
    pid = {}
    for name, colour in PROJECTS:
        pid[name] = int(db.create_project(name, color=colour)["id"])

    # The renamed folder still feeds tidepool; the prototype was never filed.
    old = str(code / "tidepool-old")
    db.upsert_session_link(old, folder=mangle(old), label="tidepool-old", project_id=pid["tidepool"], linked=1)
    proto = str(code / "pantry-prototype")
    db.upsert_session_link(proto, folder=mangle(proto), label="pantry-prototype", linked=0)

    result = sessions.sync(db)
    print(f"  sync: {result['created']} turns from {result['sessions']} sessions, {result['images']} picture(s)")

    def response_like(start: str) -> int:
        row = db.query_one("SELECT id FROM responses WHERE prompt LIKE ? ORDER BY id LIMIT 1", (start + "%",))
        if not row:
            raise SystemExit(f"demo_notebook: no response starts with {start!r}")
        return int(row["id"])

    # Notes, dated as if written over the weeks.
    note_ids: dict[str, int] = {}
    folders: dict[tuple, int] = {}
    for project, folder, title, body, markdown, day, hour in NOTES:
        place = pid[project] if project else None
        folder_id = None
        if folder:
            key = (place, folder)
            if key not in folders:
                folders[key] = int(db.create_folder(place, folder)["id"])
            folder_id = folders[key]
        source = response_like("recipes should scale") if title == "Scaling rules" else None
        note = db.create_note(place, body, title=title, folder_id=folder_id, plain=not markdown,
                              source_response_id=source)
        stamp = min(at(day, hour), NOW - 1800)
        db.execute("UPDATE notes SET created_at = ?, updated_at = ? WHERE id = ?", (stamp - 3600, stamp, note["id"]))
        note_ids[title] = int(note["id"])

    # Pictures: the tide chart came in with a prompt; two more by hand.
    media_ids: dict[str, int] = {}
    for project, key, title, origin, day in (("lantern", "level", "Level 3 light", "paste", 0.4),
                                             ("pantry", "card", "Recipe card wireframe", "file", 3.0)):
        stored = media.store(pictures[key])
        mid, _ = db.add_media(pid[project], stored, origin=origin, caption=title,
                              occurred_at=min(at(day, 15), NOW - 3600))
        media_ids[title] = int(mid)

    # Todos, some linked, some done.
    for project, text, done_day, links in TODOS:
        place = pid[project] if project else None
        made = []
        for kind, what in links:
            if kind == "note":
                made.append({"kind": "note", "id": note_ids[what]})
            elif kind == "response":
                made.append({"kind": "response", "id": response_like(what)})
            else:
                made.append({"kind": "media", "id": media_ids[what]})
        todo = db.create_todo(text, place, links=made)
        created = at((done_day or 4) + 2, 10)
        db.execute("UPDATE todos SET created_at = ? WHERE id = ?", (created, todo["id"]))
        if done_day is not None:
            db.update_todo(int(todo["id"]), done=True)
            db.execute("UPDATE todos SET done_at = ? WHERE id = ?", (min(at(done_day, 12), NOW - 1200), todo["id"]))

    # One of them given to Claude, and answered.
    asked = next(t for t in db.todos(pid["tidepool"]) if t["text"] == ASKED)
    run = db.add_run(int(asked["id"]), job_id="a1b2c3d4", session_id="", folder=str(code / "tidepool"), mode="look",
                     model="", sent=ASKED, at=NOW - 2400, worktree="")
    db.update_run(int(run["id"]), state="answered", said=ANSWERED, context=38_000, ended_at=NOW - 2280)
    db.set_settings({"morning_summary": "on", "morning_said": {
        "today": morning.begins(NOW).date().isoformat(), "by": "Claude · haiku", "said": MORNING}})

    # Saved commands.
    for project, group, title, body, shell in COMMANDS:
        fields = {"title": title, "body": body, "shell": shell}
        if group:
            fields["group_name"] = group
        db.create_command(pid[project], **fields)

    # A couple of tags on turns.
    for start, tags in (("it drops to 40fps", ["perf"]), ("how fast is it now", ["perf"]),
                        ("write a short release note", ["release"])):
        db.set_item_tags("response", response_like(start), tags)

    db.set_settings({"last_project_id": pid["tidepool"], "last_tab": "responses",
                     "tab_by_place": {str(v): "responses" for v in pid.values()}})
    stats = {"projects": len(pid), "responses": int(db.scalar("SELECT COUNT(*) FROM responses")),
             "notes": int(db.scalar("SELECT COUNT(*) FROM notes")),
             "todos": int(db.scalar("SELECT COUNT(*) FROM todos")),
             "media": int(db.scalar("SELECT COUNT(*) FROM media"))}
    db.close()
    return stats


def main() -> None:
    target = check_target(sys.argv[1] if len(sys.argv) > 1 else "")
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    (target / MARKER).write_text("Made by tools/demo_notebook.py - safe to delete.\n", encoding="utf-8")
    claude, code, data = target / "claude", target / "code", target / "data"
    for sub in (claude, code, data, target / "mem", target / "pad", target / "screenshots"):
        sub.mkdir(parents=True, exist_ok=True)

    # Everything Sijil reads points inside the demo folder from here on -
    # set before `sijil` is imported, which reads them at import time.
    env = {"SIJIL_DATA_DIR": str(data), "CLAUDE_CONFIG_DIR": str(claude),
           "CLAUDE_MEM_DATA_DIR": str(target / "mem"), "SIJIL_PAD_DIR": str(target / "pad")}
    os.environ.update(env)
    sys.path.insert(0, str(ROOT))

    print(f"Building the demo in {target}")
    for name, files in PROJECT_FILES.items():
        for rel, text in files.items():
            write_text(code / name / rel, text)
    pictures = {"tide": picture_tide(), "level": picture_level(), "card": picture_card()}
    written = [write_session(claude, code, s, pictures["tide"]) for s in SESSIONS]
    print(f"  {len(written)} session logs in {claude / 'projects'}")
    build_claude(claude, code, written)
    stats = build_notebook(target, code, written, pictures)
    print("  notebook: " + ", ".join(f"{v} {k}" for k, v in stats.items()))
    (target / "demo.json").write_text(json.dumps({"env": env, "sessions": written}, indent=2), encoding="utf-8")

    print("\nStart a server over it (PowerShell):\n")
    for key, value in env.items():
        print(f'  $env:{key} = "{value}"')
    print("  .venv\\Scripts\\python.exe main.py --no-window --port 8790\n")
    print("or bash:\n")
    print("  " + " ".join(f'{k}="{v}"' for k, v in env.items()) + " .venv/Scripts/python.exe main.py --no-window --port 8790")


if __name__ == "__main__":
    main()
