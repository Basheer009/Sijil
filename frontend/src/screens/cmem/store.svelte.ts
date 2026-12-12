/* The claude-mem tab: what claude-mem's observer noted in this project's
 * sessions - session summaries, or every observation - newest first, a page
 * at a time. Read from claude-mem's own database on every request, never
 * stored and never written: "Copy into a note" is how any of it becomes
 * Sijil's.
 *
 * claude-mem knows a project only by its folder's basename, so the server
 * reads it under every name the project's Claude folders have, and sets
 * aside the sessions another Sijil project of the same name owns. */

import { GET, POST, qs } from '$lib/api';
import { app } from '$lib/app.svelte';
import { fmtFull } from '$lib/format';
import { firstLine } from '$lib/text';

export type CmemKind = 'summaries' | 'observations';

export interface CmemItem {
  id: number;
  project: string;
  at: number;
  files: string[];
  // an observation
  type?: string;
  title?: string;
  subtitle?: string;
  narrative?: string;
  facts?: string[];
  // a session summary
  request?: string;
  investigated?: string;
  learned?: string;
  completed?: string;
  next_steps?: string;
  notes?: string;
}

class Cmem {
  /** The project the items belong to; null before the first read. */
  pid = $state<number | null>(null);
  kind = $state<CmemKind>('summaries');
  items = $state<CmemItem[]>([]);
  counts = $state({ summaries: 0, observations: 0 });
  more = $state(false);
  loading = $state(false);
  error = $state('');
  /** claude-mem's names this project is read under. */
  names = $state<string[]>([]);
  /** Sessions left to another Sijil project of the same name. */
  setAside = $state(0);

  async load(more = false) {
    const pid = app.pid, kind = this.kind, q = app.q.trim();
    const before = more && this.items.length ? this.items[this.items.length - 1].id : 0;
    this.loading = true;
    try {
      const data = await GET(`/api/claude-mem${qs({ project_id: pid, kind, q, before })}`);
      if (pid !== app.pid || kind !== this.kind || q !== app.q.trim()) return;
      this.pid = pid;
      this.items = more ? [...this.items, ...data.items] : data.items;
      this.counts = data.counts;
      this.more = !!data.more;
      this.error = data.error || '';
      this.names = data.projects || [];
      this.setAside = data.set_aside || 0;
    } catch (error) { app.fail(error); }
    finally { this.loading = false; }
  }

  reset() {
    this.pid = null;
    this.items = [];
    this.more = false;
    this.error = '';
    this.setAside = 0;
  }

  setKind(kind: CmemKind) {
    if (this.kind === kind) return;
    this.kind = kind;
    this.items = [];
    this.more = false;
    this.load();
  }

  /** The tab's badge: one per session, once this project has been read. */
  get count() { return this.pid === app.pid ? this.counts.summaries || '' : ''; }

  /** A summary or an observation as markdown, for a note or the clipboard. */
  text(item: CmemItem) {
    const date = fmtFull(item.at);
    if (item.type !== undefined) {
      return [`# ${item.title || item.type}`, item.subtitle && `_${item.subtitle}_`, `${item.type} · ${date}`,
        item.narrative, item.facts?.length && item.facts.map(f => `- ${f}`).join('\n'),
        item.files.length && `Files: ${item.files.join(', ')}`].filter(Boolean).join('\n\n');
    }
    const part = (label: string, text?: string) => text && `## ${label}\n\n${text}`;
    return [`# ${firstLine(item.request || '', 120) || 'Session summary'}`, date, part('Asked', item.request),
      part('Investigated', item.investigated), part('Learned', item.learned), part('Completed', item.completed),
      part('Next steps', item.next_steps), part('Notes', item.notes),
      item.files.length && `Files: ${item.files.join(', ')}`].filter(Boolean).join('\n\n');
  }

  /** A copy as a new note in this project - through the Notes screen when
   *  it is there, which opens it to edit. */
  async toNote(item: CmemItem) {
    const body = this.text(item);
    try {
      if (app.has('newNote')) {
        const note = await app.act('newNote', body);
        if (note) app.say('Copied into a new note.', 'sage');
        return;
      }
      const note = await POST('/api/notes', { project_id: app.pid, body });
      app.refreshCounts();
      app.say('Copied into a new note.', 'sage', () => app.openItem('note', note), 'Open');
    } catch (error) { app.fail(error); }
  }
}

export const cmem = new Cmem();
