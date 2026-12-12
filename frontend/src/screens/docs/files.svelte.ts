/* The Docs tab: a project's own markdown, and Claude's memory of it - two
 * lists behind one switch (`kind`), both read from disk on every open and
 * never stored. These files belong to the project and to Claude, and change
 * underneath us. General has the memory side only: the global CLAUDE.md.
 *
 * The lists load with the place, not with the tab: their counts sit on the
 * tab, which shows whichever tab is open. */

import { tick } from 'svelte';
import { GET } from '$lib/api';
import { app } from '$lib/app.svelte';
import { shortPath } from '$lib/format';
import { markHtml, queryRegex, renderBody } from '$lib/render';
import type { DocFile, DocRow, OpenFile, PlaceFiles, Side } from './types';
import { commonDir } from './actions';

class Docs {
  /** The place the lists belong to; -1 before the first load. */
  pid = $state(-1);
  docs = $state<DocFile[]>([]);
  memory = $state<DocFile[]>([]);
  workspaces = $state<string[]>([]);
  linked = $state(true);
  loading = $state(false);
  /** A search narrows the lists; the counts on the tab stay the totals. */
  matched = $state<{ docs: DocFile[]; memory: DocFile[] } | null>(null);
  kind = $state<Side>('docs');
  file = $state<OpenFile | null>(null);

  /** Where the arrow keys are when that is not the open file: a folder, or
   *  a file still loading. `anchor` is the file that was open when it was set. */
  nav = $state({ key: '', anchor: '' });

  /** The search's place among the marks in the open file, for "3/17". */
  hitPos = $state(-1);
  hitCount = $state(0);
  /** Go to the first mark once the file on screen has drawn its marks. */
  jumpFirst = false;
  /** The reader's scroll box. Raw state: `bind:this` wants a reactive home. */
  bodyEl = $state.raw<HTMLElement | null>(null);
  private marks: HTMLElement[] = [];
  private pending: { key: string; promise: Promise<void> } | null = null;
  private opening = 0;

  /* ── the lists ────────────────────────────────────────────────────────── */
  /** One side - narrowed by the search, when there is one. General has
   *  only the memory side. */
  filesOf(kind: Side): DocFile[] {
    const key: Side = kind === 'memory' || !app.pid ? 'memory' : 'docs';
    return (this.matched ? this.matched[key] : this[key]) || [];
  }

  get list() { return this.filesOf(this.kind); }
  get memorySide() { return this.kind === 'memory' || !app.pid; }
  get here() { return this.pid === app.pid; }

  /** The tab's badge: both sides in a project, the memory in General. */
  get count() {
    if (!this.here) return 0;
    return app.pid ? this.docs.length + this.memory.length : this.memory.length;
  }

  /** Read the folder again. `q` defaults to the header box while this tab is
   *  the one on screen; the same request asked twice at once is made once. */
  loadFiles(q: string | null = null): Promise<void> {
    const pid = app.pid;
    const query = q ?? (app.view === 'place' && app.tab === 'docs' ? app.q.trim() : '');
    const key = `${pid}|${query}`;
    if (this.pending?.key === key) return this.pending.promise;
    const promise = this.fetchFiles(pid, query).finally(() => {
      if (this.pending?.key === key) this.pending = null;
    });
    this.pending = { key, promise };
    return promise;
  }

  private async fetchFiles(pid: number, q: string) {
    this.loading = true;
    try {
      const data = await GET<PlaceFiles>(`/api/places/${pid}/files${q ? `?q=${encodeURIComponent(q)}` : ''}`);
      if (pid !== app.pid) return;
      if (q) {
        if (q !== app.q.trim()) return;               // typed on since
        this.matched = { docs: data.docs, memory: data.memory };
        // Nothing on this side, something on the other: show that side.
        const other: Side = this.kind === 'docs' ? 'memory' : 'docs';
        if (pid && !data[this.kind].length && data[other].length) this.kind = other;
        // The open file stays open while it matches; one that does not gives
        // way to the first that does, so the marks are on screen at once.
        const list = this.list;
        if (list.length && !list.some(f => f.path === this.file?.path)) await this.openFile(list[0]);
        else { this.jumpFirst = true; await tick(); this.refreshHits(); }
      } else {
        this.pid = pid;
        this.docs = data.docs;
        this.memory = data.memory;
        this.workspaces = data.workspaces;
        this.linked = data.linked;
        this.matched = null;
      }
    } catch (error) { app.fail(error); }
    finally { this.loading = false; }
  }

  /** The tab came into view: the lists, and a file to read. */
  async load() {
    if (this.pid !== app.pid || (app.searching && !this.matched)) await this.loadFiles();
    if (!app.pid) this.kind = 'memory';
    else if (!this.filesOf(this.kind).length) {
      // A project with no markdown of its own opens on its memory.
      const other: Side = this.kind === 'docs' ? 'memory' : 'docs';
      if (this.filesOf(other).length) this.kind = other;
    }
    const list = this.list;
    if (this.file && list.some(f => f.path === this.file!.path)) return;
    const first = list.find(f => /^readme/i.test(f.name)) || list.find(f => f.kind === 'index') || list[0];
    this.file = null;
    if (first) await this.openFile(first);
  }

  /** The place changed: drop the old one's file, and read the new one's
   *  lists for the count on the tab. Runs before an old tab name `memory`
   *  can pick the side, so the side is reset here and not after. */
  reset(pid: number) {
    this.file = null;
    this.matched = null;
    this.nav = { key: '', anchor: '' };
    this.kind = 'docs';
    if (pid !== this.pid) {
      this.docs = [];
      this.memory = [];
      this.workspaces = [];
    }
    queueMicrotask(() => { if (app.pid === pid) this.loadFiles(''); });
  }

  /** Docs or Memory. The shell calls it too, when a saved tab name from
   *  before 2.3 (`memory`) lands on this tab. */
  async setKind(kind: Side) {
    if (this.kind === kind) return;
    this.kind = kind;
    this.file = null;
    if (app.view === 'place' && app.tab === 'docs') await this.load();
  }

  async openFile(f: DocFile) {
    const ticket = ++this.opening;
    try {
      const file = await GET<OpenFile>(`/api/memory/file?path=${encodeURIComponent(f.path)}`);
      if (ticket !== this.opening) return;            // another file was asked for since
      // To the top before the new text lands; a search then jumps to its
      // first mark once the marks are drawn.
      this.bodyEl?.scrollTo({ top: 0 });
      this.jumpFirst = app.searching;
      this.file = { ...file, kind: f.kind, label: f.label };
    } catch (error) { app.fail(error); }
  }

  /** The doc's own name, without the folders the tree already shows. */
  name(f: DocFile) {
    if (f.kind !== 'doc') return f.label || f.name;
    const rel = f.label || f.name;
    return rel.includes('/') ? rel.slice(rel.lastIndexOf('/') + 1) : rel;
  }

  /* ── the tree ─────────────────────────────────────────────────────────── */
  /** Where a file sits in the tree: per Claude folder when a project has
   *  more than one, then its folders on disk - or, on the Memory side, what
   *  it is. */
  private trail(f: DocFile, memory: boolean): string[] {
    const many = this.workspaces.length > 1;
    if (memory) {
      return [...(many && f.kind !== 'global' ? [shortPath(f.group)] : []),
        f.kind === 'setup' ? (f.folder || 'Setup') : f.kind === 'note' || f.kind === 'index' ? 'Memory notes' : 'CLAUDE.md'];
    }
    return [...(many ? [shortPath(f.group)] : []), ...(f.folder ? f.folder.split('/') : [])];
  }

  private get prefix() { return `${app.pid}|${this.memorySide ? 'memory' : 'docs'}|`; }

  /**
   * The list as rows of a tree: folders you can fold, files under them -
   * one flat run with a depth each, so a tree of any depth needs no
   * recursive component. Folded state is kept per place and side
   * (`docs_folded`, keys `<pid>|<docs|memory>|<path>`); a search shows
   * everything.
   */
  get rows(): DocRow[] {
    type Node = { dirs: Map<string, Node>; files: DocFile[] };
    const memory = this.memorySide;
    const root: Node = { dirs: new Map(), files: [] };
    for (const f of this.list) {
      let node = root;
      for (const part of this.trail(f, memory)) {
        if (!node.dirs.has(part)) node.dirs.set(part, { dirs: new Map(), files: [] });
        node = node.dirs.get(part)!;
      }
      node.files.push(f);
    }
    const all = (node: Node): DocFile[] => [...node.files, ...[...node.dirs.values()].flatMap(all)];
    const folded = new Set<string>(app.searching ? [] : (app.settings.docs_folded || []));
    const prefix = this.prefix;
    const rows: DocRow[] = [];
    const walk = (node: Node, depth: number, path: string[]) => {
      for (const f of node.files) rows.push({ key: `f:${f.path}`, file: f, depth });
      for (const [first, start] of node.dirs) {
        // A folder holding nothing but one folder is one row, the way an
        // editor shows `src/Flash/MTK`: four clicks to reach a file is three
        // too many.
        let child = start;
        const names = [first];
        while (!child.files.length && child.dirs.size === 1) {
          const [[name, next]] = child.dirs;
          names.push(name);
          child = next;
        }
        const trail = [...path, ...names];
        const fold = prefix + trail.join('/');
        const files = all(child);
        const shut = folded.has(fold);
        rows.push({ key: `d:${fold}`, dir: true, fold, name: names.join('/'), depth,
          count: files.length, folded: shut, path: commonDir(files.map(f => f.path)) });
        if (!shut) walk(child, depth + 1, trail);
      }
    };
    walk(root, 0, []);
    return rows;
  }

  toggleFold(key: string) {
    if (app.searching) return;                        // a search shows every match
    const folded = new Set<string>(app.settings.docs_folded || []);
    if (folded.has(key)) folded.delete(key); else folded.add(key);
    app.setSetting('docs_folded', [...folded]);
  }

  /** Every folder on this side folded, or all of them open. */
  get allFolded() {
    const dirs = this.rows.filter(r => r.dir && r.depth === 0);
    return dirs.length > 0 && dirs.every(r => r.dir && r.folded);
  }

  foldAll() {
    const prefix = this.prefix;
    const others = (app.settings.docs_folded || []).filter((k: string) => !k.startsWith(prefix));
    if (this.allFolded) return app.setSetting('docs_folded', others);
    // Every folder, not just the top ones: unfolding one then shows its
    // children shut, which is what folding everything should mean.
    const keys = new Set<string>();
    for (const f of this.list) {
      const trail = this.trail(f, this.memorySide);
      for (let i = 1; i <= trail.length; i += 1) keys.add(prefix + trail.slice(0, i).join('/'));
    }
    return app.setSetting('docs_folded', [...others, ...keys]);
  }

  /* ── the arrow keys ───────────────────────────────────────────────────────
   * Up and Down walk the rows on screen (a file opens as it is reached, a
   * folder is only marked), Left goes to the folder a row is in and then
   * folds it, Right unfolds and steps in, Enter folds the marked folder. */
  get navOpen() { return this.file ? `f:${this.file.path}` : ''; }

  /** Where the keys are: `nav.key` while the open file is still the one it
   *  was set against (or has become it), else the open file. A click on
   *  another file takes the keys with it. */
  get navAt() {
    const { key, anchor } = this.nav;
    const open = this.navOpen;
    return key && (open === anchor || open === key) ? key : open;
  }

  private navGo(row: DocRow) {
    this.nav = { key: row.key, anchor: this.navOpen };
    if (!row.dir) this.openFile(row.file);
    tick().then(() => document.querySelector(`[data-nav="${CSS.escape(row.key)}"]`)?.scrollIntoView({ block: 'nearest' }));
  }

  private navFold(row: DocRow & { dir: true }) {
    this.toggleFold(row.fold);
    this.nav = { key: row.key, anchor: this.navOpen };
  }

  navKey(key: string): boolean {
    const rows = this.rows;
    const i = rows.findIndex(r => r.key === this.navAt);
    const row = rows[i];
    if (key === 'Enter' && !row?.dir) return false;
    // A row clicked a moment ago still holds the focus, and its ring would
    // stay there while the keys move on.
    const active = document.activeElement as HTMLElement | null;
    if (active?.closest?.('[data-nav]')) active.blur();
    if (!rows.length) return true;
    if (key === 'ArrowDown' || key === 'ArrowUp') {
      const j = i < 0 ? (key === 'ArrowDown' ? 0 : rows.length - 1)
        : Math.max(0, Math.min(rows.length - 1, i + (key === 'ArrowDown' ? 1 : -1)));
      if (j !== i) this.navGo(rows[j]);
    } else if (key === 'ArrowLeft' && row) {
      if (row.dir && !row.folded && !app.searching) { this.navFold(row); return true; }
      for (let k = i - 1; k >= 0; k -= 1) {
        if (rows[k].dir && rows[k].depth < row.depth) { this.navGo(rows[k]); return true; }
      }
    } else if (key === 'ArrowRight' && row?.dir) {
      if (row.folded) this.navFold(row);
      else if (rows[i + 1] && rows[i + 1].depth > row.depth) this.navGo(rows[i + 1]);
    } else if (key === 'Enter' && row?.dir) {
      this.navFold(row);
    }
    return true;
  }

  /* ── the open file, and the search's marks in it ──────────────────────── */
  /** Rendered once per file; the marks are laid over it per query. */
  private rendered = $derived(renderBody(this.file?.text || ''));
  get html() { return markHtml(this.rendered, queryRegex(app.q)); }

  /** The marks in the file on screen - a hidden one does not count. */
  refreshHits() {
    this.marks = this.bodyEl
      ? [...this.bodyEl.querySelectorAll<HTMLElement>('mark.hit')].filter(el => el.getClientRects().length)
      : [];
    this.hitCount = this.marks.length;
    this.hitPos = -1;
    if (this.jumpFirst && app.searching && this.marks.length) this.gotoHit(0);
    this.jumpFirst = false;
  }

  gotoHit(i: number) {
    for (const el of this.marks) el.classList.remove('is-current');
    this.hitPos = i;
    const el = this.marks[i];
    el?.classList.add('is-current');
    el?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  /** Enter / F3 in the box: the next mark, wrapping; Shift the one before. */
  step(delta: number) {
    if (!this.marks.length || !this.marks[0].isConnected) {
      const pos = this.hitPos;
      this.refreshHits();
      this.hitPos = pos;
    }
    const n = this.marks.length;
    if (!n) return;
    const next = this.hitPos + delta;
    this.gotoHit(next >= n ? 0 : next < 0 ? n - 1 : next);
  }

  get hits() { return app.searching ? { pos: this.hitPos, count: this.hitCount } : null; }
}

export const docs = new Docs();
