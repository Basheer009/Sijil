// Drive the v3 frontend in a headless Chromium of its own - one per run, so
// several can work at once without sharing a browser.
//
//   node tools/v3shot.mjs <url> [steps.js] [out.png] [--light] [--size 1500x950]
//
// `steps.js` is the body of an async function run in the page, with `app`
// (window.__sijil), `sleep(ms)` and `$(sel)` / `$$(sel)` in scope; whatever it
// returns is printed as JSON. The screenshot is taken after it. Console
// errors and page errors are printed too - a run with any is worth reading.
//
// The page is the Vite dev server (npx vite --port 51xx) or the built app
// from `main.py --no-window --port 8781`. Never point either at the real
// notebook: run the backend with SIJIL_DATA_DIR set to a throwaway copy.

import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
// playwright-core as Node finds it (`npm i -g playwright-core`, or the copy
// inside another install) - or wherever SIJIL_PLAYWRIGHT points (a
// playwright-core folder, an npx cache's will do).
const { chromium } = createRequire(import.meta.url)(
  process.env.SIJIL_PLAYWRIGHT || 'playwright-core');

const args = process.argv.slice(2);
const flag = name => { const i = args.indexOf(name); if (i < 0) return null; const v = args[i + 1]; args.splice(i, 2); return v; };
const light = args.includes('--light');
if (light) args.splice(args.indexOf('--light'), 1);
const size = (flag('--size') || '1500x950').split('x').map(Number);
const [url, stepsFile, out] = args;
if (!url) { console.error('usage: node tools/v3shot.mjs <url> [steps.js] [out.png]'); process.exit(2); }

// SIJIL_CHROME: a browser already on disk, when this Playwright's own is not
// downloaded (e.g. ms-playwright\chromium_headless_shell-1228\…\chrome-headless-shell.exe).
const browser = await chromium.launch({ headless: true, executablePath: process.env.SIJIL_CHROME || undefined });
const page = await browser.newPage({ viewport: { width: size[0], height: size[1] } });
const problems = [];
page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') problems.push(`${m.type()}: ${m.text()}`); });
page.on('pageerror', e => problems.push(`pageerror: ${e.message}`));

await page.goto(url);
// The app is up once the launch screen has gone and the shell has booted.
await page.waitForFunction(() => window.__sijil?.booted && !document.getElementById('splash'), null, { timeout: 120000 });
if (light !== null && light) await page.evaluate(() => window.__sijil.setSetting('theme', 'light'));

if (stepsFile) {
  const body = readFileSync(stepsFile, 'utf8');
  const result = await page.evaluate(async (code) => {
    const fn = new Function('app', 'sleep', '$', '$$', `return (async () => {\n${code}\n})();`);
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    return fn(window.__sijil, sleep, s => document.querySelector(s), s => [...document.querySelectorAll(s)]);
  }, body);
  console.log(JSON.stringify(result, null, 2));
}
await page.waitForTimeout(300);
if (out) { await page.screenshot({ path: out }); console.log(`screenshot: ${out}`); }
if (problems.length) console.log(`\n${problems.length} console problem(s):\n${problems.join('\n')}`);
await browser.close();
