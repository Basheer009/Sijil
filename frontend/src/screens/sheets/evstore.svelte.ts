/* Search Everywhere (Ctrl+Shift+F), from anywhere. Every kind of thing at
 * once - responses, notes, todos, pictures, the Library, and the docs and
 * memory on disk - best matches first, each group with its total. The header
 * box stays what it was: a search of the tab on screen.
 *
 * The state lives here, not in the sheet: closing it and opening it again
 * finds the last search where it was left. */

import { GET, PATCH } from '$lib/api';
import { app } from '$lib/app.svelte';
import { shortPath } from '$lib/format';

export interface EvKind { key: string; label: string; count: number }
export interface EvGroup { kind: string; label: string; total: number; items: any[] }

const KINDS = [
  { key: 'response', label: 'Sessions' }, { key: 'note', label: 'Notes' },
  { key: 'todo', label: 'Todos' }, { key: 'media', label: 'Media' },
  { key: 'library', label: 'Library' }, { key: 'file', label: 'Docs & memory' },
];

/** A file on disk is named by its path inside the project; memory by its label. */
function fileName(f: any) { return f.kind === 'doc' ? shortPath(f.label || f.name) : (f.label || f.name); }

class Everywhere {
  q = $state('');
  /** One kind only, or '' for all of them. */
  kind = $state('');
  idx = $state(0);
  groups = $state<any[]>([]);
  files = $state<any[] | null>(null);
  totals = $state<Record<string, number>>({});
  loading = $state(false);
  /** The search the answers on screen belong to: a slow answer to an older
   *  one is dropped, never drawn over the newer. */
  private asked = '';
  private timer: ReturnType<typeof setTimeout> | undefined;
  /** The docs-and-memory searches, one at a time (3.13): each reads files
   *  on the server, and a burst of them for half-typed words kept it busy
   *  while what was opened from here waited. A search still waiting its turn
   *  when a newer one starts is never sent. */
  private filesChain: Promise<unknown> = Promise.resolve();

  get kinds(): EvKind[] {
    // The Library only while Settings shows it (3.8).
    return KINDS.filter(k => k.key !== 'library' || app.settings.show_library)
      .map(k => ({ ...k, count: this.totals[k.key] || 0 }));
  }

  /** The result groups as drawn, each row numbered for the arrow keys. */
  get shown(): EvGroup[] {
    const kind = this.kind;
    const labels = Object.fromEntries(KINDS.map(k => [k.key, k.label]));
    const groups = (this.groups || []).filter(g => g.items.length && (!kind || g.kind === kind)
        && (g.kind !== 'library' || app.settings.show_library))
      .map(g => ({ kind: g.kind, total: g.total, items: g.items.map((it: any) => ({ ...it, kind: g.kind })) }));
    const files = this.files || [];
    if (files.length && (!kind || kind === 'file')) {
      groups.push({
        kind: 'file', total: this.totals.file || files.length,
        items: files.slice(0, kind ? 40 : 6).map(f => ({
          ...f, kind: 'file', id: f.path, title: fileName(f),
          project_name: f.project_name || (f.kind === 'global' ? 'Global' : ''),
          snippet: (f.lines || [])[0] || '',
        })),
      });
    }
    let i = 0;
    return groups.map(g => ({ ...g, label: labels[g.kind], items: g.items.map((it: any) => ({ ...it, i: i++ })) }));
  }

  /** What the arrows walk: the recent searches while the box is empty. */
  get rows(): any[] {
    if (!this.q.trim()) return (app.settings.search_history || []).map((q, i) => ({ history: true, q, i }));
    return this.shown.flatMap(g => g.items);
  }

  /** Typing: wait for a pause, the way v2's `debounce.200ms` did. */
  queue() {
    clearTimeout(this.timer);
    // The spinner from the first key (3.6), not from the end of the pause.
    this.loading = this.q.trim().length >= 2;
    this.timer = setTimeout(() => this.run(), 200);
  }

  async run() {
    clearTimeout(this.timer);
    const q = this.q.trim();
    const kind = this.kind;
    this.idx = 0;
    if (q.length < 2) {
      this.groups = [];
      this.files = null;
      this.totals = {};
      this.loading = false;
      this.asked = '';
      return;
    }
    const asked = `${kind}|${q}`;
    this.asked = asked;
    this.loading = true;
    const still = () => this.asked === asked;
    const enc = encodeURIComponent(q);
    // The notebook answers at once; the files on disk take a moment longer
    // and fill in when they arrive.
    const jobs: Promise<unknown>[] = [
      GET(`/api/search?q=${enc}`).then(r => {
        if (!still()) return;
        const totals = { ...this.totals };
        for (const g of r.groups) totals[g.kind] = g.total;
        this.totals = totals;
        if (!kind || kind === 'file') this.groups = r.groups;
      }),
    ];
    const files = this.filesChain.then(() => (still() ? GET(`/api/memory/search?q=${enc}`) : null));
    this.filesChain = files.catch(() => {});
    jobs.push(files.then(r => {
      if (!r || !still()) return;
      this.files = r.files;
      this.totals = { ...this.totals, file: r.total };
    }));
    if (kind && kind !== 'file') {
      jobs.push(GET(`/api/search?q=${enc}&kind=${kind}&limit=40`).then(r => {
        if (still()) this.groups = r.groups;
      }));
    }
    const results = await Promise.allSettled(jobs);
    if (!still()) return;
    this.loading = false;
    const failed = results.find(r => r.status === 'rejected') as PromiseRejectedResult | undefined;
    if (failed) app.fail(failed.reason);
  }

  /** Something was opened: whatever is still on its way is not wanted -
   *  a pause in typing must not start a search after the sheet has gone,
   *  and a late answer must not draw into it. The box and the answers on
   *  screen stay, for the next time it opens (it searches again then). */
  settle() {
    clearTimeout(this.timer);
    this.asked = '';
    this.loading = false;
  }

  setKind(kind: string) {
    this.kind = this.kind === kind ? '' : kind;
    this.run();
  }

  /** Tab walks the kinds that found something, then back to all. */
  stepKind(delta: number) {
    const order = ['', ...this.kinds.filter(k => k.count).map(k => k.key)];
    const at = order.indexOf(this.kind);
    this.kind = order[(at + delta + order.length) % order.length];
    this.run();
  }

  /** Recent searches: the ones something was opened from, newest first. */
  remember(q: string) {
    if (q.length < 2) return;
    const low = q.toLowerCase();
    const list = [q, ...(app.settings.search_history || []).filter(x => x.toLowerCase() !== low)].slice(0, 12);
    this.saveHistory(list);
  }

  forget(q: string) {
    const list = (app.settings.search_history || []).filter(x => x !== q);
    this.idx = Math.min(this.idx, Math.max(0, list.length - 1));
    this.saveHistory(list);
  }

  clearHistory() { this.saveHistory([]); }

  /** Straight to the server, not through `setSetting`: nothing else needs to
   *  hear about it, and the list should not wait on the round trip. */
  private saveHistory(list: string[]) {
    app.settings.search_history = list;
    PATCH('/api/settings', { search_history: list }).catch(e => app.fail(e));
  }
}

export const ev = new Everywhere();
