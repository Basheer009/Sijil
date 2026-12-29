/* The Docs & memory sheet: every project's markdown and everything Claude
 * keeps about it, across all of them - read from disk, never stored here.
 * Three columns: places, the files of the one picked, the file. */

import { tick } from 'svelte';
import { GET } from '$lib/api';
import { app } from '$lib/app.svelte';
import { esc, markEscaped, markHtml, renderBody, searchTerms, termsRegex } from '$lib/render';
import { shortPath } from '$lib/format';
import type { DocFile, MemoryGroup, MemorySurvey, OpenFile } from './types';

interface Section {
  key: string;
  label: string;
  icon: string;
  count: number;
  groups: { folder: string; files: DocFile[] }[];
}

class Memory {
  busy = $state(false);
  survey = $state<MemorySurvey | null>(null);
  file = $state<OpenFile | null>(null);
  filter = $state('');
  /** The place picked on the left; '' while searching means all of them. */
  group = $state('');
  results = $state<{ files: DocFile[]; total: number; hits: number } | null>(null);
  searching = $state(false);
  /** The reader's scroll box. Raw state: `bind:this` wants a reactive home. */
  bodyEl = $state.raw<HTMLElement | null>(null);
  private timer: ReturnType<typeof setTimeout> | undefined;

  async open() {
    app.openSheet('memory');
    if (!this.survey) await this.load();
  }

  async load() {
    this.busy = true;
    try {
      this.survey = await GET<MemorySurvey>('/api/memory');
      if (!this.group && this.survey.groups.length) this.group = this.survey.groups[0].name;
      if (this.results) await this.search();
    } catch (error) { app.fail(error); }
    finally { this.busy = false; }
  }

  async openFile(f: DocFile) {
    this.busy = true;
    try {
      this.bodyEl?.scrollTo({ top: 0 });
      this.file = await GET<OpenFile>(`/api/memory/file?path=${encodeURIComponent(f.path)}`);
      if (this.results) {
        await tick();
        this.bodyEl?.querySelector('mark.hit')?.scrollIntoView({ block: 'center' });
      }
    } catch (error) { app.fail(error); }
    finally { this.busy = false; }
  }

  onFilter() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.search(), 260);
  }

  async search() {
    const q = this.filter.trim();
    if (q.length < 2) { this.results = null; this.searching = false; return; }
    this.searching = true;
    try {
      const result = await GET(`/api/memory/search?q=${encodeURIComponent(q)}`);
      if (this.filter.trim() !== q) return;
      this.results = result;
      const groups = new Set(result.files.map((f: DocFile) => f.group));
      if (!groups.has(this.group)) this.group = '';
    } catch (error) { app.fail(error); }
    finally { this.searching = false; }
  }

  /** A project doc or a memory file found by a search elsewhere: this sheet,
   *  searching for the same words, with the file open. */
  async reveal(f: DocFile, q = '') {
    app.openSheet('memory');
    this.filter = q || '';
    this.file = null;
    // The file asked for first: the list of every project's docs takes
    // seconds on a machine with many, and comes in beside it (3.20).
    const listed = this.survey ? null : this.load();
    await this.search();
    this.group = f.group || '';
    await this.openFile(f);
    await listed;
    if (!f.group) {
      const own = this.survey?.groups.find(g => g.files.some(x => x.path.toLowerCase() === f.path.toLowerCase()));
      if (own) this.group = own.name;
    }
  }

  /* ── the columns ──────────────────────────────────────────────────────── */
  get groups(): MemoryGroup[] {
    const groups = this.survey?.groups || [];
    if (!this.results) return groups;
    const hits = new Map<string, number>();
    for (const f of this.results.files) hits.set(f.group, (hits.get(f.group) || 0) + (f.hits || 0));
    return groups.filter(g => hits.has(g.name)).map(g => ({ ...g, hits: hits.get(g.name) }));
  }

  get current(): MemoryGroup | null {
    if (this.results && !this.group) return null;
    return this.groups.find(g => g.name === this.group) || this.groups[0] || null;
  }

  get files(): DocFile[] {
    // The group on screen, not the one asked for: a group a search has
    // since left out falls back to the first, and its files must follow.
    const group = this.group ? this.current?.name : '';
    if (this.results) return this.results.files.filter(f => !group || f.group === group);
    return this.current?.files || [];
  }

  /**
   * The middle column, grouped by where the file lives. A project's own
   * files and what Claude remembers about it answer different questions, so
   * they are two sections - and within the project's files, one heading per
   * folder, so `docs/` reads as `docs/`.
   */
  get sections(): Section[] {
    const files = this.files;
    const order = [['global', 'Global', 'globe'], ['files', 'Project files', 'folder'], ['memory', 'Claude memory', 'brain']];
    const out: Section[] = [];
    for (const [key, label, icon] of order) {
      const mine = files.filter(f => (f.section || (f.kind === 'doc' || f.kind === 'project' ? 'files'
        : f.kind === 'global' ? 'global' : 'memory')) === key);
      if (!mine.length) continue;
      const folders = new Map<string, DocFile[]>();
      for (const f of mine) {
        const folder = key === 'files' ? (f.folder || '') : '';
        if (!folders.has(folder)) folders.set(folder, []);
        folders.get(folder)!.push(f);
      }
      const groups = [...folders.entries()]
        .sort((a, b) => (a[0] ? 1 : 0) - (b[0] ? 1 : 0) || a[0].localeCompare(b[0]))
        .map(([folder, list]) => ({ folder, files: list }));
      out.push({ key, label, icon, count: mine.length, groups });
    }
    return out;
  }

  groupLabel(g: MemoryGroup) { return g.project_name || shortPath(g.name); }
  fileName(f: DocFile) { return f.kind === 'doc' ? shortPath(f.label || f.name) : (f.label || f.name); }

  private get re() { return this.results ? termsRegex(searchTerms(this.filter)) : null; }
  private rendered = $derived(renderBody(this.file?.text || ''));
  get html() { return markHtml(this.rendered, this.re); }
  line(text: string) { return markEscaped(esc(text), termsRegex(searchTerms(this.filter))); }
}

export const mem = new Memory();
