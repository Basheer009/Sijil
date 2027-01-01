// The README's screenshots and GIF, from nothing, over a made-up notebook.
//
//   node tools/demo_shots.mjs                      build C:\Temp\sijil-demo, start a server, shoot everything
//   node tools/demo_shots.mjs D:\elsewhere\demo    the same in another throwaway folder
//   node tools/demo_shots.mjs --no-build           reuse the demo folder as it is (still starts a server)
//   node tools/demo_shots.mjs --url http://127.0.0.1:8790/ --only sessions,search
//                                                  shoot against a server you started yourself
//   node tools/demo_shots.mjs --no-gif | --gif-only
//
// What it does: runs `uv run python tools/demo_notebook.py <folder>` (every
// project, prompt and note in it is invented), starts
// `.venv\Scripts\python.exe main.py --no-window` with SIJIL_DATA_DIR,
// CLAUDE_CONFIG_DIR, CLAUDE_MEM_DATA_DIR and SIJIL_PAD_DIR all inside that
// folder, marks one demo session as open now (a `sessions\<pid>.json` naming
// the server's own pid), then drives a headless Chromium:
//
//   assets/screenshots/<screen>-<light|dark>.png   1440x900
//     sessions, search, todos, notes, home, tokens, tokens-project, claude-settings, cleanup
//   assets/sijil.gif                               ~12 s, 1100 px wide (ffmpeg)
//
// Needs: uv, Node, the frontend built (`cd frontend && npm run build`), and
// ffmpeg for the GIF (PATH, or C:\ffmpeg\bin\ffmpeg.exe, or SIJIL_FFMPEG).
// Playwright comes from the global @playwright/mcp install or SIJIL_PLAYWRIGHT;
// its browser from SIJIL_CHROME, else the newest ms-playwright one on disk.
// It never touches %APPDATA%\Sijil, ~/.claude or a running Sijil: the server it
// starts is its own, on a free port, and it stops only that one.

import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync, renameSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createServer } from 'node:net';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const { chromium } = createRequire(import.meta.url)(
  process.env.SIJIL_PLAYWRIGHT || 'playwright-core');

const args = process.argv.slice(2);
const flag = name => { const i = args.indexOf(name); if (i < 0) return false; args.splice(i, 1); return true; };
const option = name => { const i = args.indexOf(name); if (i < 0) return null; const v = args[i + 1]; args.splice(i, 2); return v; };
const noBuild = flag('--no-build');
const noGif = flag('--no-gif');
const gifOnly = flag('--gif-only');
const given = option('--url');
const only = (option('--only') || '').split(',').filter(Boolean);
const folder = resolve(args[0] || 'C:\\Temp\\sijil-demo');

const SHOTS_DIR = join(ROOT, 'assets', 'screenshots');
const GIF = join(ROOT, 'assets', 'sijil.gif');
const SIZE = { width: 1440, height: 900 };
const GIF_SIZE = { width: 1200, height: 750 };
const sleep = ms => new Promise(r => setTimeout(r, ms));

function say(text) { console.log(`demo_shots: ${text}`); }

// ── the demo and its server ─────────────────────────────────────────────────

function build() {
  say(`building the demo notebook in ${folder}`);
  const run = spawnSync('uv', ['run', 'python', 'tools/demo_notebook.py', folder], { cwd: ROOT, stdio: 'inherit' });
  if (run.status !== 0) throw new Error('tools/demo_notebook.py failed');
}

function freePort() {
  return new Promise((ok, fail) => {
    const s = createServer();
    s.once('error', fail);
    s.listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => ok(port)); });
  });
}

async function startServer(env) {
  const port = await freePort();
  // A clean environment for it: nothing of a Claude Code session or of
  // another Sijil leaks in, and every path it reads is the demo's.
  const base = Object.fromEntries(Object.entries(process.env).filter(([k]) =>
    !/^(SIJIL_|CLAUDE|_PYI_)/i.test(k)));
  const child = spawn(join(ROOT, '.venv', 'Scripts', 'python.exe'), ['main.py', '--no-window', '--port', String(port)],
    { cwd: ROOT, env: { ...base, ...env }, stdio: 'ignore' });
  const url = `http://127.0.0.1:${port}/`;
  for (let i = 0; i < 120; i++) {
    try { if ((await fetch(url + 'api/settings')).ok) break; } catch { /* not up yet */ }
    if (child.exitCode !== null) throw new Error('the server stopped while starting');
    await sleep(500);
  }
  // The venv's python.exe is a launcher: the server's own pid is the one in instance.json.
  let pid = 0;
  const inst = join(env.SIJIL_DATA_DIR, 'instance.json');
  for (let i = 0; i < 40 && !pid; i++) {
    try { pid = JSON.parse(readFileSync(inst, 'utf8')).pid || 0; } catch { await sleep(250); }
  }
  say(`server on ${url} (pid ${pid || child.pid})`);
  return { url, child, pid };
}

function stopServer(server) {
  if (!server) return;
  for (const pid of new Set([server.pid, server.child.pid].filter(Boolean))) {
    try { process.kill(pid); } catch { /* gone already */ }
  }
}

/** One demo session open now, as Claude Code's own `sessions\<pid>.json`
 *  says - with the server's pid, so it reads as a live process. */
function markLive(claudeDir, pid, session) {
  if (!pid || !session) return;
  const dir = join(claudeDir, 'sessions');
  mkdirSync(dir, { recursive: true });
  for (const f of readdirSync(dir)) rmSync(join(dir, f));
  const now = Date.now();
  writeFileSync(join(dir, `${pid}.json`), JSON.stringify({
    pid, sessionId: session.sid, cwd: session.cwd, name: 'tidepool', nameSource: 'user', status: 'busy',
    kind: 'interactive', startedAt: now - 50 * 60000, statusUpdatedAt: now - 20000, version: '2.1.339',
  }, null, 2));
}

// ── the browser ─────────────────────────────────────────────────────────────

function browserPath() {
  if (process.env.SIJIL_CHROME) return process.env.SIJIL_CHROME;
  const base = join(process.env.LOCALAPPDATA || '', 'ms-playwright');
  if (!existsSync(base)) return undefined;
  const shells = readdirSync(base).filter(d => d.startsWith('chromium_headless_shell-')).sort().reverse();
  for (const d of shells) {
    const exe = join(base, d, 'chrome-headless-shell-win64', 'chrome-headless-shell.exe');
    if (existsSync(exe)) return exe;
  }
  return undefined;
}

async function boot(page, url, theme) {
  await page.goto(url);
  await page.waitForFunction(() => window.__sijil?.booted && !document.getElementById('splash'), null, { timeout: 120000 });
  await page.evaluate(async t => {
    await window.__sijil.setSetting('theme', t);
    // Every project opens on Sessions again, whatever the last shot left.
    await window.__sijil.setSetting('tab_by_place', {});
  }, theme);
  await page.waitForTimeout(400);
}

const ids = page => page.evaluate(() => Object.fromEntries(window.__sijil.projects.map(p => [p.name, p.id])));

async function closeSheet(page) {
  await page.evaluate(() => window.__sijil.closeSheet?.());
}

/** The screens, each from a freshly booted page. */
const SHOTS = {
  async sessions(page) {
    const pid = (await ids(page)).tidepool;
    await page.evaluate(p => window.__sijil.go(p, 'responses'), pid);
    await page.waitForSelector('.steps-bar');
    await page.locator('.steps-bar').first().click();
    await page.waitForSelector('.steps');
    await page.locator('.steps').first().getByText('Output', { exact: true }).first().click();
    // Off the card, or its hover toolbar is in the picture.
    await page.mouse.move(120, 780);
    await page.evaluate(() => document.activeElement?.blur());
    await page.waitForTimeout(600);
  },
  async search(page) {
    const pid = (await ids(page)).lantern;
    await page.evaluate(p => window.__sijil.go(p, 'responses'), pid);
    await page.waitForTimeout(400);
    await page.keyboard.press('Control+k');
    await page.waitForSelector('.ev-row, input', { timeout: 5000 });
    await page.keyboard.type('light', { delay: 40 });
    await page.waitForSelector('.ev-row');
    await page.waitForTimeout(1500);
  },
  async todos(page) {
    const pid = (await ids(page)).tidepool;
    await page.evaluate(p => window.__sijil.go(p, 'todos'), pid);
    await page.waitForSelector('.run-said');
    await page.mouse.move(120, 780);
    await page.waitForTimeout(600);
  },
  async notes(page) {
    const pid = (await ids(page)).tidepool;
    const note = await page.evaluate(async p => {
      const r = await fetch(`/api/notes?project_id=${p}`).then(x => x.json());
      return (r.items || []).find(n => n.title === 'Release checklist');
    }, pid);
    await page.evaluate(p => window.__sijil.go(p, 'notes'), pid);
    await page.waitForTimeout(400);
    await page.evaluate(n => window.__sijil.openItem('note', { id: n.id, project_id: n.project_id }), note);
    await page.waitForTimeout(900);
  },
  async home(page) {
    await page.evaluate(() => window.__sijil.act('openHome', 'home'));
    await page.waitForTimeout(1500);
  },
  async tokens(page) {
    await page.evaluate(() => window.__sijil.act('openTokens', 'all'));
    await page.waitForSelector('.tok-projects');
    await page.waitForTimeout(800);
  },
  async 'tokens-project'(page) {
    const pid = (await ids(page)).lantern;
    await page.evaluate(p => window.__sijil.act('openTokens', p), pid);
    await page.waitForSelector('.tok-start');
    await page.evaluate(() => document.querySelector('.tok-halves').scrollIntoView({ block: 'end' }));
    await page.waitForTimeout(800);
  },
  async 'claude-settings'(page) {
    await page.evaluate(() => window.__sijil.act('claudeSettings', false, 'settings'));
    await page.waitForTimeout(1500);
  },
  async cleanup(page) {
    await page.evaluate(() => window.__sijil.act('openTool', 'gone'));
    await page.waitForSelector('button.head');
    await page.locator('button.head', { hasText: 'tidepool-old' }).click();
    await page.waitForTimeout(1500);
  },
};

async function shoot(browser, url) {
  mkdirSync(SHOTS_DIR, { recursive: true });
  for (const theme of ['light', 'dark']) {
    for (const [name, steps] of Object.entries(SHOTS)) {
      if (only.length && !only.includes(name)) continue;
      const context = await browser.newContext({ viewport: SIZE, deviceScaleFactor: 1 });
      const page = await context.newPage();
      const problems = [];
      page.on('pageerror', e => problems.push(e.message));
      await boot(page, url, theme);
      await steps(page);
      const out = join(SHOTS_DIR, `${name}-${theme}.png`);
      await page.screenshot({ path: out });
      say(`${out} (${Math.round(statSync(out).size / 1024)} KB)${problems.length ? `  page errors: ${problems.join(' | ')}` : ''}`);
      await context.close();
    }
  }
}

// ── the GIF ─────────────────────────────────────────────────────────────────

// A pointer drawn into the page: headless Chromium records none of its own.
const CURSOR = () => {
  addEventListener('DOMContentLoaded', () => {
    const c = document.createElement('div');
    c.id = 'demo-cursor';
    c.style.cssText = 'position:fixed;left:0;top:0;width:22px;height:22px;z-index:2147483647;pointer-events:none;'
      + 'transform:translate(-100px,-100px);transition:none';
    c.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M3 2 L3 18 L7.5 13.8 L10.6 20.4 L13.4 19.2 L10.4 12.8 L16.5 12.6 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    document.body.appendChild(c);
    addEventListener('mousemove', e => { c.style.transform = `translate(${e.clientX - 3}px, ${e.clientY - 2}px)`; }, true);
  });
};

function ffmpegPath() {
  if (process.env.SIJIL_FFMPEG) return process.env.SIJIL_FFMPEG;
  if (spawnSync('ffmpeg', ['-version']).status === 0) return 'ffmpeg';
  return 'C:\\ffmpeg\\bin\\ffmpeg.exe';
}

async function gif(browser, url) {
  const framesDir = join(folder, 'frames');
  rmSync(framesDir, { recursive: true, force: true });
  mkdirSync(framesDir, { recursive: true });
  const context = await browser.newContext({ viewport: GIF_SIZE, deviceScaleFactor: 1 });
  await context.addInitScript(CURSOR);
  const page = await context.newPage();
  await boot(page, url, 'dark');
  await page.evaluate(() => window.__sijil.act('openHome', 'home'));
  await page.mouse.move(640, 430);
  await page.waitForTimeout(900);

  // Frames from Chromium's own screencast: one each time the page paints,
  // with its time, so the GIF plays at the speed it happened. (Playwright's
  // recordVideo needs a download of its own ffmpeg.)
  const cdp = await context.newCDPSession(page);
  const frames = [];
  cdp.on('Page.screencastFrame', f => {
    frames.push({ t: f.metadata.timestamp, data: f.data });
    cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {});
  });
  await cdp.send('Page.startScreencast', { format: 'png', everyNthFrame: 1 });

  let at = { x: 640, y: 430 };
  async function glide(locator) {
    const box = await locator.boundingBox();
    const to = { x: box.x + Math.min(box.width / 2, 60), y: box.y + box.height / 2 };
    await page.mouse.move(to.x, to.y, { steps: 20 });
    at = to;
    await page.waitForTimeout(180);
  }
  async function click(locator) { await glide(locator); await page.mouse.click(at.x, at.y); }

  await page.waitForTimeout(900);                                           // Home
  await click(page.locator('.rail-row', { hasText: 'tidepool' }).first());   // a project's Sessions
  await page.waitForSelector('.steps-bar');
  await page.waitForTimeout(1000);
  await click(page.locator('.steps-bar').first());                          // what Claude ran
  await page.waitForTimeout(1500);
  await page.mouse.move(at.x + 300, at.y - 140, { steps: 12 });
  await page.keyboard.press('Control+k');                                   // the search box
  await page.waitForTimeout(500);
  await page.keyboard.type('light', { delay: 150 });
  await page.waitForSelector('.ev-row');
  await page.waitForTimeout(1100);
  await click(page.locator('button.chip', { hasText: 'Notes' }).first());   // only the notes
  await page.waitForTimeout(700);
  await click(page.locator('.ev-row', { hasText: 'Level ideas' }).first());  // a note, in another project
  await page.waitForTimeout(1600);
  await click(page.locator('button.tab', { hasText: 'Sessions' }).first());  // and its sessions
  await page.waitForSelector('[data-response-id]', { timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(1700);
  const end = Date.now() / 1000;
  await cdp.send('Page.stopScreencast');
  await context.close();
  if (frames.length < 5) throw new Error(`the screencast gave ${frames.length} frames`);

  // ffmpeg's concat list: each frame shown until the next one came. The
  // GIF runs at 12 fps, so a frame less than 1/24 s after the last kept one
  // is dropped - its successor shows the same moment.
  const picked = [];
  for (const f of frames) if (!picked.length || f.t - picked[picked.length - 1].t >= 1 / 24) picked.push(f);
  const lines = [];
  picked.forEach((f, i) => {
    const name = `f${String(i).padStart(5, '0')}.png`;
    writeFileSync(join(framesDir, name), Buffer.from(f.data, 'base64'));
    const next = i + 1 < picked.length ? picked[i + 1].t : Math.max(end, f.t + 0.5);
    lines.push(`file '${name}'`, `duration ${(next - f.t).toFixed(3)}`);
  });
  lines.push(`file 'f${String(picked.length - 1).padStart(5, '0')}.png'`);
  writeFileSync(join(framesDir, 'list.txt'), lines.join(String.fromCharCode(10)) + String.fromCharCode(10));
  const seconds = end - frames[0].t;

  const part = GIF + '.part.gif';
  const filter = 'fps=12,scale=1100:-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];'
    + '[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle';
  const r = spawnSync(ffmpegPath(), ['-y', '-f', 'concat', '-safe', '0', '-i', 'list.txt', '-filter_complex', filter, part],
    { cwd: framesDir, stdio: ['ignore', 'ignore', 'pipe'] });
  if (r.status !== 0) throw new Error(`ffmpeg failed: ${String(r.stderr).slice(-600)}`);
  renameSync(part, GIF);
  rmSync(framesDir, { recursive: true, force: true });
  say(`${GIF} (${seconds.toFixed(1)} s, ${frames.length} frames, ${Math.round(statSync(GIF).size / 1024)} KB)`);
}

// ── main ────────────────────────────────────────────────────────────────────

let server = null;
let browser = null;
try {
  let url = given;
  if (!url) {
    if (!noBuild) build();
    const demo = JSON.parse(readFileSync(join(folder, 'demo.json'), 'utf8'));
    server = await startServer(demo.env);
    url = server.url;
    markLive(demo.env.CLAUDE_CONFIG_DIR, server.pid, demo.sessions.find(s => s.cwd.endsWith('tidepool')));
  }
  browser = await chromium.launch({ headless: true, executablePath: browserPath() });
  if (!gifOnly) await shoot(browser, url);
  if (!noGif && !only.length) await gif(browser, url);
} finally {
  if (browser) await browser.close();
  stopServer(server);
}
