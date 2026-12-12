/* The Scratchpad tab: the files Claude left in this project's session
 * scratchpads - code, output, screenshots, and folders it made. Files, not
 * notes: read here (a text file in a read-only editor), and kept as they are
 * - copied into Sijil's data folder - so they outlive Windows clearing %TEMP%.
 *
 * The top of each scratchpad is what is offered: new, kept, skipped, Keep
 * all. Below it is an explorer: a folder is read one level at a time when it
 * is opened (`/api/pad/dir`), never walked ahead, and any file in it reads
 * and keeps like one at the top - but is never "new", so a cloned repo does
 * not bury the counts. */

import { tick } from 'svelte';
import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import { GET, POST } from '$lib/api';
import { app } from '$lib/app.svelte';
import { fmtBytes, fmtNum } from '$lib/format';
import { matchesQuery } from '$lib/render';
import { langOf } from '../../editor/languages';

export interface PadFile {
  path: string; name: string; kind: 'text' | 'image' | 'file' | 'dir'; bytes: number; mtime: number;
  session: string; session_title?: string; state: '' | 'kept' | 'skipped'; copy?: string; gone?: boolean;
  /** Folders: how many things inside, one level down (capped at 1,000;
   *  null when not counted - the far pages of a huge folder). */
  entries?: number | null;
  /** The path inside the session's scratchpad, with `/`. */
  rel?: string;
  /** Below the top: browsed and kept, never offered as new. */
  deep?: boolean;
  /** A link or junction - opened only if it stays inside the scratchpads. */
  link?: boolean;
}
export interface PadGroup { key: string; title: string; at: number; items: PadFile[]; folded: boolean; fresh: number; kept: number }
export interface PadTally { files: number; dirs: number; bytes: number; capped: boolean }
interface Kids { items: PadFile[]; total: number; loading: boolean; error?: string }

/** One line of the tree. `item` rows are files and folders; the others
 *  belong to an open folder: still reading, empty, unreadable, or "+N more". */
export interface PadNode { key: string; type: 'item' | 'loading' | 'empty' | 'error' | 'more'; depth: number; item?: PadFile; dir?: PadFile; text?: string; more?: number }

/** Still waiting to be kept or skipped. A folder never is: it is listed to
 *  be opened, not kept. Nor is anything below the top. */
export const padFresh = (f: PadFile) => !f.state && f.kind !== 'dir' && !f.deep;

/** How many of a folder's entries one "+N more" reads at a time. */
const MORE = 5000;

export function tallyLabel(t: PadTally | null | undefined, tail = ' in all') {
  if (!t) return '';
  if (t.capped) return `${fmtNum(t.files + t.dirs)}+ files and folders${tail}`;
  const files = `${fmtNum(t.files)} file${t.files === 1 ? '' : 's'}`;
  return t.dirs ? `${files}, ${fmtNum(t.dirs)} folder${t.dirs === 1 ? '' : 's'}${tail}` : `${files}${tail}`;
}

class Pad {
  items = $state<PadFile[]>([]);
  loading = $state(false);
  sel = $state('');
  text = $state('');
  textLoading = $state(false);
  view = $state<'all' | 'kept'>('all');
  skipped = $state(false);
  /** A Markdown file reads rendered, like a note; Source shows it coloured. */
  mdSource = $state(false);
  navKey = $state('');
  /** Each opened folder's contents, by its path. */
  kids = new SvelteMap<string, Kids>();
  /** Which folders are open - for this run of the app only. Remembering
   *  every subfolder of every scratchpad in a setting would grow without end
   *  for folders Windows deletes anyway; the sessions' folds (`pad_folded`)
   *  are remembered as before. */
  openDirs = new SvelteSet<string>();
  /** Totals all the way down: per session, and for the place. */
  tallies = $state<Record<string, PadTally>>({});
  total = $state<PadTally | null>(null);
  /** The picked folder's totals, counted when it has stayed picked a moment. */
  dirTally = $state<{ path: string; t: PadTally | null }>({ path: '', t: null });
  private tallyTimer = 0;

  reset() {
    this.items = []; this.sel = ''; this.text = ''; this.navKey = '';
    this.kids.clear(); this.tallies = {}; this.total = null;
  }

  async load() {
    if (!app.pid) { this.items = []; return; }
    const pid = app.pid;
    this.loading = true;
    try {
      const data = await GET(`/api/pad?project_id=${pid}`);
      if (app.pid !== pid) return;
      this.items = data.items;
      this.reread();
      if (app.tab === 'pad' && app.view === 'place') {
        if (!this.list.some(f => f.path === this.sel) && !this.find(this.sel)) await this.open(this.list[0] || null);
      }
      this.loadTallies(pid);
    } catch (error) { app.fail(error); } finally { this.loading = false; }
  }

  /** After a reload: folders that are closed are read again when opened;
   *  the open ones, again now - parents first, so a folder that went away
   *  takes its open subfolders with it. */
  private async reread() {
    const tops = new Map(this.items.filter(f => f.kind === 'dir').map(f => [f.path, f]));
    for (const key of [...this.kids.keys()]) if (!this.openDirs.has(key)) this.kids.delete(key);
    const open = [...this.openDirs].sort((a, b) => a.length - b.length);
    for (const path of open) {
      const node = tops.get(path) || this.find(path);
      if (!node) { this.openDirs.delete(path); continue; }
      await this.fetchKids(node, false, true);
    }
  }

  private async loadTallies(pid: number) {
    try {
      const data = await GET(`/api/pad/stats?project_id=${pid}`);
      if (app.pid !== pid) return;
      this.tallies = data.sessions;
      this.total = data.total;
    } catch { /* the totals are a nicety; the list stands without them */ }
  }

  /** What the list shows at the top of each session: new and kept files,
   *  or the kept ones only; skipped files only when asked. A file kept from
   *  below the top sits in its folder in the tree - here only in the Kept
   *  view, or once its folder is gone. */
  get list(): PadFile[] {
    const q = app.q.trim();
    return this.items.filter(f => (this.view === 'kept' ? f.state === 'kept' : !f.deep || f.gone)
      && (this.skipped || f.state !== 'skipped') && (!q || matchesQuery(f.name, q)));
  }

  get counts() {
    const all = this.items;
    return { fresh: all.filter(padFresh).length, kept: all.filter(f => f.state === 'kept').length,
      skipped: all.filter(f => f.state === 'skipped').length };
  }

  /** The list in sessions, newest first - one session's scratchpad is one
   *  folder of files Claude wrote together, and is decided together: Keep
   *  all, Skip all. Each folds; a search opens them all. */
  get groups(): PadGroup[] {
    const folded = new Set<string>(app.q.trim() ? [] : (app.settings.pad_folded || []));
    const groups = new Map<string, PadGroup>();
    for (const f of this.list) {
      if (!groups.has(f.session)) {
        groups.set(f.session, { key: f.session, title: f.session_title || 'A session', at: f.mtime, items: [],
          folded: folded.has(f.session), fresh: 0, kept: 0 });
      }
      groups.get(f.session)!.items.push(f);
    }
    return [...groups.values()].map(g => ({ ...g, fresh: g.items.filter(padFresh).length,
      kept: g.items.filter(f => f.state === 'kept').length }));
  }

  get allFolded() { return this.groups.length > 0 && this.groups.every(g => g.folded); }

  toggleFold(key: string) {
    const folded = new Set<string>(app.settings.pad_folded || []);
    if (folded.has(key)) folded.delete(key); else folded.add(key);
    app.setSetting('pad_folded', [...folded].slice(-300));
  }

  foldAll() {
    const keys = this.groups.map(g => g.key);
    const folded = new Set<string>(app.settings.pad_folded || []);
    if (this.allFolded) keys.forEach(k => folded.delete(k)); else keys.forEach(k => folded.add(k));
    app.setSetting('pad_folded', [...folded].slice(-300));
  }

  /* ── the tree ───────────────────────────────────────────────────────── */

  /** A file or folder anywhere in what has been read: the top, or an open
   *  folder. */
  find(path: string): PadFile | null {
    if (!path) return null;
    const top = this.items.find(f => f.path === path && (!f.deep || f.gone || this.view === 'kept'));
    if (top) return top;
    for (const k of this.kids.values()) {
      const hit = k.items.find(f => f.path === path);
      if (hit) return hit;
    }
    return this.items.find(f => f.path === path) || null;
  }

  isOpen(f: PadFile) { return f.kind === 'dir' && this.openDirs.has(f.path); }

  /** One session's rows: its top-level things, and below each open folder
   *  what it holds, each with its depth - one flat run, so a tree of any
   *  depth needs no recursive component. */
  nodes(g: PadGroup): PadNode[] {
    const out: PadNode[] = [];
    const walk = (items: PadFile[], depth: number) => {
      for (const f of items) {
        out.push({ key: `p:${f.path}`, type: 'item', depth, item: f });
        if (!this.isOpen(f)) continue;
        const k = this.kids.get(f.path);
        if (!k || (k.loading && !k.items.length)) { out.push({ key: `l:${f.path}`, type: 'loading', depth: depth + 1, dir: f }); continue; }
        if (k.error) { out.push({ key: `e:${f.path}`, type: 'error', depth: depth + 1, dir: f, text: k.error }); continue; }
        if (!k.items.length) { out.push({ key: `z:${f.path}`, type: 'empty', depth: depth + 1, dir: f }); continue; }
        walk(k.items, depth + 1);
        if (k.total > k.items.length) {
          out.push({ key: `m:${f.path}`, type: 'more', depth: depth + 1, dir: f, more: k.total - k.items.length });
        }
      }
    };
    walk(g.items, 1);
    return out;
  }

  private async fetchKids(dir: PadFile, more = false, quiet = false) {
    const prev = this.kids.get(dir.path);
    const keep = more && prev ? prev.items : [];
    const offset = keep.length;
    const limit = more && prev ? Math.min(MORE, prev.total - offset) : 300;
    this.kids.set(dir.path, { items: prev?.items || [], total: prev?.total || 0, loading: true });
    try {
      const data = await GET(`/api/pad/dir?path=${encodeURIComponent(dir.path)}&offset=${offset}&limit=${limit}`);
      const items: PadFile[] = data.items.map((x: PadFile) => ({ ...x, session: dir.session, session_title: dir.session_title }));
      this.kids.set(dir.path, { items: [...keep, ...items], total: data.total, loading: false });
    } catch (error) {
      if (quiet) { this.kids.delete(dir.path); this.openDirs.delete(dir.path); return; }
      this.kids.set(dir.path, { items: [], total: 0, loading: false, error: (error as Error).message });
    }
  }

  async expand(f: PadFile) {
    if (f.kind !== 'dir' || this.openDirs.has(f.path)) return;
    this.openDirs.add(f.path);
    const k = this.kids.get(f.path);
    if (!k || k.error) await this.fetchKids(f);
  }

  collapse(f: PadFile) { this.openDirs.delete(f.path); }

  toggle(f: PadFile) { if (this.isOpen(f)) this.collapse(f); else this.expand(f); }

  loadMore(dir: PadFile) { return this.fetchKids(dir, true); }

  /** A row clicked: picked; a folder also opens, and a second click on the
   *  picked folder closes it again. */
  click(f: PadFile) {
    if (f.kind === 'dir') {
      if (this.sel === f.path) { this.toggle(f); return; }
      this.expand(f);
    }
    this.open(f);
  }

  /** The picked folder's own contents, for the card beside the list. */
  contents(f: PadFile) { return this.kids.get(f.path); }

  /* ── the picked file ────────────────────────────────────────────────── */

  get file(): PadFile | null { return this.find(this.sel); }
  get isMarkdown() { return this.file?.kind === 'text' && langOf(this.file.name).label === 'Markdown'; }

  async open(f: PadFile | null) {
    this.sel = f?.path || '';
    this.text = '';
    this.navKey = '';
    clearTimeout(this.tallyTimer);
    if (f?.kind === 'dir') {
      // A folder shows what it holds: read it (without opening it in the
      // list) and, once it has stayed picked a moment, count it all - the
      // arrow keys walking past fifty folders should not count fifty.
      if (!this.kids.get(f.path)) this.fetchKids(f, false, true);
      if (this.dirTally.path !== f.path) this.dirTally = { path: f.path, t: null };
      this.tallyTimer = window.setTimeout(async () => {
        try {
          const t = await GET(`/api/pad/stats?path=${encodeURIComponent(f.path)}`);
          if (this.sel === f.path) this.dirTally = { path: f.path, t };
        } catch { /* the card stands without it */ }
      }, 250);
      return;
    }
    if (!f || f.kind !== 'text') return;
    this.textLoading = true;
    try {
      const data = await GET(`/api/pad/text?path=${encodeURIComponent(f.path)}`);
      if (this.sel === f.path) this.text = data.text;
    } catch (error) { this.text = ''; app.fail(error); } finally { this.textLoading = false; }
  }

  /** A change to one file, wherever it is listed - the top, an open folder. */
  private patch(path: string, fields: Partial<PadFile>) {
    this.items = this.items.map(f => (f.path === path ? { ...f, ...fields } : f));
    for (const [key, k] of this.kids) {
      if (k.items.some(f => f.path === path)) {
        this.kids.set(key, { ...k, items: k.items.map(f => (f.path === path ? { ...f, ...fields } : f)) });
      }
    }
  }

  /** Keep it: copied, as it is, into Sijil's data folder. A folder is kept
   *  whole - every file at every level - and keeping it again brings over
   *  what changed since. */
  async keep(f: PadFile | null = this.file) {
    if (!f) return;
    if (f.kind === 'dir') return this.keepMany([f], f.name);
    try {
      const kept = await POST('/api/pad/keep', { path: f.path });
      this.patch(f.path, { state: 'kept', copy: kept.copy });
      // A deep file joins the Kept view (the list keeps showing it in its folder).
      if (f.deep && !this.items.some(x => x.path === f.path)) {
        this.items = [...this.items, { ...f, state: 'kept', copy: kept.copy, gone: false }];
      }
      app.say(`Kept ${f.name} - Sijil has its own copy now.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  /** Skip it: no longer offered. The file is left alone. */
  async skip(f: PadFile | null = this.file) {
    if (!f) return;
    try {
      const next = this.list[this.list.findIndex(x => x.path === f.path) + 1];
      await POST('/api/pad/skip', { path: f.path });
      this.patch(f.path, { state: 'skipped' });
      if (!this.skipped && this.sel === f.path) this.open(next || this.list[0] || null);
      app.say(`Skipped ${f.name}.`, 'sage', () => this.undo(f), 'Undo');
    } catch (error) { app.fail(error); }
  }

  /** Take it back: a skipped file is offered again; a kept one loses its
   *  copy - and disappears, if Windows has already cleared the original. */
  async undo(f: PadFile | null = this.file) {
    if (!f) return;
    if (f.state === 'kept' && f.gone && !confirm(`Remove Sijil's copy of ${f.name}? The original is gone, so it will be gone for good.`)) return;
    if (f.state === 'kept' && f.kind === 'dir' && !f.gone && !confirm(`Remove Sijil's copy of ${f.name} and everything in it? The original stays where it is.`)) return;
    try {
      const r = await POST('/api/pad/undo', { path: f.path });
      // A deep file was at the top only as a kept one; it stays in its folder.
      if (r.gone || f.deep) this.items = this.items.filter(x => x.path !== f.path);
      if (r.gone) {
        for (const [key, k] of this.kids) {
          if (k.items.some(x => x.path === f.path)) this.kids.set(key, { ...k, items: k.items.filter(x => x.path !== f.path), total: k.total - 1 });
        }
      } else this.patch(f.path, { state: '', copy: '' });
      if (f.kind === 'dir') await this.load();
      if (!this.file) this.open(this.list[0] || null);
    } catch (error) { app.fail(error); }
  }

  /** What Keep all takes from a session: everything at its top that is
   *  still there - files not kept yet, and every folder, whole (a kept one
   *  again, for what changed). A file the user skipped stays skipped. */
  keepable(g: PadGroup) {
    return this.items.filter(f => f.session === g.key && !f.deep && !f.gone && f.state !== 'skipped'
      && (f.kind === 'dir' || f.state !== 'kept'));
  }

  /** A whole session's scratchpad kept: every file, every folder, every level. */
  keepGroup(g: PadGroup) { return this.keepMany(this.keepable(g), `“${g.title}”`, this.tallies[g.key]); }

  /** Files and whole folders, kept in one go. A big one is confirmed first,
   *  with how much it is - a cloned repo or node_modules is thousands. */
  private async keepMany(todo: PadFile[], what: string, tally?: PadTally | null) {
    if (!todo.length) return;
    const dirs = todo.filter(f => f.kind === 'dir');
    if (!tally && dirs.length === 1) {
      try { tally = await GET(`/api/pad/stats?path=${encodeURIComponent(dirs[0].path)}`); } catch { tally = null; }
    }
    if (tally && (tally.capped || tally.files > 2000 || tally.bytes > 200 * 1024 * 1024)
        && !confirm(`Keep ${what}? That is ${tallyLabel(tally, '')}${tally.capped ? '' : `, ${fmtBytes(tally.bytes)}`} - all of it is copied into Sijil's data folder.`)) return;
    if (dirs.length) app.say(`Keeping ${what}…`, 'sky');
    try {
      const r = await POST('/api/pad/keep', { paths: todo.map(f => f.path) });
      for (const k of r.items) this.patch(k.path, { state: 'kept', copy: k.copy });
      let files = 0;
      const failed: string[] = [...(r.problems || [])];
      for (const k of r.items) {
        if (k.tree) { files += k.tree.copied + k.tree.same; failed.push(...k.tree.failed); } else files += 1;
      }
      // The files inside a kept folder show as kept: read the open ones again.
      if (dirs.length) await this.load();
      const n = `${fmtNum(files)} file${files === 1 ? '' : 's'}`;
      if (failed.length) app.say(`Kept ${n}; ${failed.length} could not be copied: ${failed.slice(0, 3).join('; ')}`, 'rose');
      else app.say(`Kept ${what}: ${n} - Sijil has its own copy now.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  /** ... or every new file in it skipped. Kept ones stay kept. */
  async skipGroup(g: PadGroup) {
    const fresh = g.items.filter(padFresh);
    if (!fresh.length) return;
    try {
      await POST('/api/pad/skip', { paths: fresh.map(f => f.path) });
      const gone = new Set(fresh.map(f => f.path));
      this.items = this.items.map(f => (gone.has(f.path) ? { ...f, state: 'skipped' as const } : f));
      if (!this.skipped && gone.has(this.sel)) this.open(this.list[0] || null);
      app.say(`Skipped ${fresh.length} file${fresh.length === 1 ? '' : 's'} from “${g.title}”.`, 'sage', async () => {
        for (const f of fresh) await POST('/api/pad/undo', { path: f.path });
        this.items = this.items.map(f => (gone.has(f.path) ? { ...f, state: '' as const } : f));
      }, 'Undo');
    } catch (error) { app.fail(error); }
  }

  async skipAll() {
    const fresh = this.items.filter(padFresh);
    if (!fresh.length || !confirm(`Skip all ${fresh.length} new files? They are left where they are; Sijil just stops offering them.`)) return;
    try {
      await POST('/api/pad/skip', { paths: fresh.map(f => f.path) });
      const gone = new Set(fresh.map(f => f.path));
      this.items = this.items.map(f => (gone.has(f.path) ? { ...f, state: 'skipped' as const } : f));
      if (!this.file || (!this.skipped && gone.has(this.sel))) this.open(this.list[0] || null);
      app.say(`${fresh.length} file${fresh.length === 1 ? '' : 's'} skipped.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  /** A file in its own app (a spreadsheet in Excel), a folder in Explorer. */
  async openOutside(f: PadFile | null = this.file) {
    if (!f) return;
    try { await POST('/api/pad/open', { path: f.path }); } catch (error) { app.fail(error); }
  }

  async toNote(f: PadFile | null = this.file) {
    if (!f) return;
    try {
      const note = await POST('/api/pad/to-note', { path: f.path, project_id: app.pid });
      app.refreshCounts();
      app.say(`${f.name} is in a new note.`, 'sage', () => app.openItem('note', note), 'Open');
    } catch (error) { app.fail(error); }
  }

  async toMedia(f: PadFile | null = this.file) {
    if (!f) return;
    try {
      const m = await POST('/api/pad/to-media', { path: f.path, project_id: app.pid });
      app.refreshCounts();
      app.say(`${f.name} is in Media.`, 'sage', () => app.act('openMedia', m.id, [m.id]), 'Look');
    } catch (error) { app.fail(error); }
  }

  async copyPath(f: PadFile | null = this.file) {
    if (!f) return;
    try {
      const r = await POST('/api/media/copy-path', { pad: f.path });
      if (!r.copied) await app.copyText(r.path, 'Path copied.');
      else app.say(f.state === 'kept' ? "Path to Sijil's copy copied." : 'Path copied.', 'sage');
    } catch (error) { app.fail(error); }
  }

  async reveal(f: PadFile | null = this.file) {
    if (!f) return;
    try { app.reveal((await POST('/api/media/copy-path', { pad: f.path, dry: true })).path); } catch (error) { app.fail(error); }
  }

  /** A session's scratchpad folder itself, worked out from a file in it. */
  padDir(g: PadGroup) {
    const f = g.items.find(x => x.rel && !x.gone) || g.items[0];
    return f?.rel ? f.path.slice(0, f.path.length - f.rel.length - 1) : '';
  }

  url(f: PadFile) { return `/api/pad/image?path=${encodeURIComponent(f.path)}`; }

  icon(f: PadFile) {
    if (f.kind === 'image') return 'image';
    if (f.kind === 'dir') return f.link ? 'link' : this.isOpen(f) ? 'folderOpen' : 'folder';
    if (f.kind === 'file') return 'file';
    return /\.(md|markdown|txt|log)$/i.test(f.name) ? 'fileText' : 'code';
  }

  /** What a row says on its right: a file's size, a folder's count. */
  meta(f: PadFile) {
    if (f.kind !== 'dir') return fmtBytes(f.bytes);
    if (f.entries == null) return '';
    return f.entries >= 1000 ? '1,000+' : fmtNum(f.entries);
  }

  /** Where a file sits inside its scratchpad, for one listed away from its
   *  folder (the Kept view, a cleared folder). */
  where(f: PadFile) {
    const rel = f.rel || f.name;
    return rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/')) : '';
  }

  note(f: PadFile) {
    return `${fmtBytes(f.bytes)}. Sijil does not read this kind of file here - open it, or keep a copy before Windows clears it.`;
  }

  /* ── keys: the arrows walk the sessions, their files and open folders ── */
  get rows() {
    const rows: { key: string; dir?: boolean; fold?: string; folded?: boolean; depth: number; item?: PadFile }[] = [];
    for (const g of this.groups) {
      rows.push({ key: `d:${g.key}`, dir: true, fold: g.key, folded: g.folded, depth: 0 });
      if (g.folded) continue;
      for (const n of this.nodes(g)) {
        if (n.type === 'item') rows.push({ key: n.key, item: n.item, depth: n.depth, dir: n.item!.kind === 'dir', folded: !this.isOpen(n.item!) });
      }
    }
    return rows;
  }

  get at() { return this.navKey || (this.sel ? `p:${this.sel}` : ''); }

  async step(key: string) {
    if ((document.activeElement as HTMLElement | null)?.closest?.('[data-nav]')) (document.activeElement as HTMLElement).blur();
    const rows = this.rows;
    if (!rows.length) return;
    const i = rows.findIndex(r => r.key === this.at);
    const row = rows[i];
    const go = async (r: (typeof rows)[number]) => {
      if (r.item) await this.open(r.item); else this.navKey = r.key;
      await tick();
      document.querySelector(`[data-nav="${CSS.escape(r.key)}"]`)?.scrollIntoView({ block: 'nearest' });
    };
    // A session folds through its setting; a folder in it opens in the tree.
    const fold = (r: (typeof rows)[number], open: boolean) => {
      if (r.item) { if (open) this.expand(r.item); else this.collapse(r.item); } else this.toggleFold(r.fold!);
    };
    if (key === 'ArrowDown' || key === 'ArrowUp') {
      const j = i < 0 ? (key === 'ArrowDown' ? 0 : rows.length - 1)
        : Math.max(0, Math.min(rows.length - 1, i + (key === 'ArrowDown' ? 1 : -1)));
      if (j !== i) await go(rows[j]);
    } else if (key === 'ArrowLeft' && row) {
      if (row.dir && !row.folded && !(app.searching && !row.item)) { fold(row, false); return; }
      for (let k = i - 1; k >= 0; k -= 1) if (rows[k].dir && rows[k].depth < row.depth) { await go(rows[k]); return; }
    } else if (key === 'ArrowRight' && row?.dir) {
      if (row.folded) fold(row, true);
      else if (rows[i + 1] && rows[i + 1].depth > row.depth) await go(rows[i + 1]);
    } else if (key === 'Enter' && row?.dir) {
      fold(row, !!row.folded);
    }
  }
}

export const pad = new Pad();
