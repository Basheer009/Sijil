/* The Todos tab's state: one place's todos (or, in General, every place's),
 * the composer, the edit in progress, and a selection.
 *
 * A todo is one text: the first line is the task, the rest its details. The
 * composer has a box for each, and joins them with a newline - exactly what
 * v2's Shift+Enter made - so nothing on the server knows the difference. */

import { tick } from 'svelte';
import { SvelteSet } from 'svelte/reactivity';
import { DELETE, GET, PATCH, POST } from '$lib/api';
import { app } from '$lib/app.svelte';
import { plural } from '$lib/format';
import { matchesQuery } from '$lib/render';
import { atWork, type Run } from './runs';

export interface TodoLink {
  kind: 'note' | 'response' | 'media';
  id: number;
  title: string;
  archived: number;
  /** Where a linked response or picture lives; null for a note (fetched). */
  project_id: number | null;
}

export interface Todo {
  id: number;
  project_id: number | null;
  text: string;
  /** 'claude' for a todo a session added through SijilMCP (3.11). */
  author?: string;
  done: number;
  done_at: number;
  sort_order: number;
  created_at: number;
  /** A reminder (3.18): when, in seconds; 0 for none. */
  remind_at?: number;
  project_name?: string | null;
  project_color?: string | null;
  links: TodoLink[];
  /** Given to Claude (4.0): its newest run. */
  run?: Run | null;
}

export const head = (t: Pick<Todo, 'text'>) => t.text.split('\n')[0];
export const more = (t: Pick<Todo, 'text'>) => t.text.split('\n').slice(1).join('\n').trim();

/** Todos as a markdown task list: `- [ ]` or `- [x]` and the title, the
 *  details indented under it so they stay part of that item. */
export function asMarkdown(list: Todo[]) {
  return list.map((t) => {
    const details = more(t);
    const body = details ? `\n${details.split('\n').map(l => (l.trim() ? `  ${l}` : '')).join('\n')}` : '';
    return `- [${t.done ? 'x' : ' '}] ${head(t)}${body}`;
  }).join('\n');
}

class Todos {
  items = $state<Todo[]>([]);
  loading = $state(false);
  /** General only: every place's open todos, grouped by place. */
  all = $state(false);
  showDone = $state(false);

  draftTitle = $state('');
  draftMore = $state('');
  editing = $state(0);
  editText = $state('');

  selected = new SvelteSet<number>();
  /** Where a Shift+click range starts. */
  anchor = 0;

  /** The composer's title box, set by the component. Not state: focus only. */
  titleEl: HTMLInputElement | null = null;
  private seq = 0;

  /* ── what is shown ─────────────────────────────────────────────────── */
  get scope() { return !app.pid && this.all ? 'all' : 'project'; }

  /** The header box, client-side: a place has tens of todos, not thousands. */
  get shown(): Todo[] {
    const q = app.q.trim();
    return this.items.filter(t => !q || matchesQuery(t.text, q));
  }

  get open() { return this.shown.filter(t => !t.done); }
  get done() { return this.shown.filter(t => t.done); }

  /** In General with "All projects" on, each todo says where it lives. */
  get groups() {
    if (app.pid || !this.all) return [{ key: 'here', name: '', color: '', items: this.open }];
    const groups = new Map<number, { key: string; name: string; color: string; items: Todo[] }>();
    for (const t of this.open) {
      const key = t.project_id || 0;
      if (!groups.has(key)) groups.set(key, { key: String(key), name: t.project_name || 'General', color: t.project_color || 'sky', items: [] });
      groups.get(key)!.items.push(t);
    }
    // General's own first: it is the place on screen.
    return [...groups.entries()].sort(([a], [b]) => (a ? 1 : 0) - (b ? 1 : 0)).map(([, g]) => g);
  }

  /** Rows in the order they are drawn - for a Shift+click range. */
  get visible(): Todo[] {
    return [...this.groups.flatMap(g => g.items), ...(this.showDone ? this.done : [])];
  }

  get picked(): Todo[] { return this.items.filter(t => this.selected.has(t.id)); }

  /* ── loading ───────────────────────────────────────────────────────── */
  reset() {
    this.items = [];
    this.editing = 0;
    this.selected.clear();
  }

  async load() {
    const mine = ++this.seq;
    this.loading = true;
    try {
      const data = await GET(`/api/todos?project_id=${app.pid}&scope=${this.scope}`);
      // A place left while this was in flight keeps what the next load brings.
      if (mine !== this.seq) return;
      this.items = data.items;
      app.todoCounts = data.counts;
      for (const id of [...this.selected]) if (!this.items.some(t => t.id === id)) this.selected.delete(id);
    } catch (error) { app.fail(error); }
    finally { if (mine === this.seq) this.loading = false; }
  }

  setAll(on: boolean) { this.all = on; this.selected.clear(); return this.load(); }

  /* ── the composer ──────────────────────────────────────────────────── */
  /** The N key, the search box's New todo: from any tab. */
  async focusComposer() {
    if (app.view !== 'place' || app.tab !== 'todos') await app.setTab('todos');
    await tick();
    // The tab is mounted the first time it shows; give it a frame or two.
    for (let i = 0; i < 5 && !this.titleEl; i++) await new Promise(r => requestAnimationFrame(r));
    this.titleEl?.focus();
  }

  get draftText() {
    const title = this.draftTitle.trim();
    const details = this.draftMore.replace(/\s+$/, '').replace(/^\n+/, '');
    // Details with no title: their first line becomes the task.
    if (!title) return details.trim() ? details.trim() : '';
    return details.trim() ? `${title}\n${details}` : title;
  }

  async add() {
    const text = this.draftText;
    if (!text) return;
    const [title, details] = [this.draftTitle, this.draftMore];
    this.draftTitle = '';
    this.draftMore = '';
    this.titleEl?.focus();
    try {
      await POST('/api/todos', { text, project_id: app.pid });
      await this.load();
      app.refreshCounts();
    } catch (error) {
      app.fail(error);
      this.draftTitle = title;
      this.draftMore = details;
    }
  }

  /* ── one todo ──────────────────────────────────────────────────────── */
  replace(saved: Todo) {
    const at = this.items.findIndex(t => t.id === saved.id);
    // The list row carries its place's name and colour; the PATCH answer does not.
    if (at >= 0) this.items[at] = { ...this.items[at], ...saved };
  }

  /* ── given to Claude (4.0) ─────────────────────────────────────────── */
  /** The todo something is being asked for, so a button is not pressed twice. */
  running = $state(0);

  /** `go-on`, `stop`, `drop`: one thing done to a todo's run. */
  async run(t: Todo, what: 'go-on' | 'stop' | 'drop', body: Record<string, unknown> = {}): Promise<boolean> {
    if (this.running) return false;
    this.running = t.id;
    try {
      this.replace(await POST<Todo>(`/api/todos/${t.id}/run/${what}`, body));
      app.refreshLive();
      return true;
    } catch (error) { app.fail(error); return false; }
    finally { this.running = 0; }
  }

  async openRun(t: Todo) {
    try {
      await POST(`/api/todos/${t.id}/run/open`, {});
      app.say('It opens in a terminal.', 'sage');
    } catch (error) { app.fail(error); }
  }

  async dropRun(t: Todo) {
    const n = t.run?.changes.length || 0;
    const what = t.run?.worktree
      ? `Delete Claude's answer and its copy of the project${n ? `, with the ${plural(n, 'file')} it changed there` : ''}?`
      : "Delete Claude's answer from this todo?";
    if (confirm(`${what} The conversation stays in Sessions.`) && await this.run(t, 'drop')) app.say('Thrown away. The todo stays.', 'rose');
  }

  async runToNote(t: Todo) {
    try {
      const note = await POST(`/api/todos/${t.id}/run/note`, {});
      app.refreshCounts();
      app.say('Kept as a note.', 'sage', () => app.openItem('note', note), 'Open');
    } catch (error) { app.fail(error); }
  }

  /** The list follows a run while it is on screen and one is at work; the
   *  server tells the windows too, but a browser only hears this. */
  followRuns() {
    if (!document.hidden && !this.editing && this.items.some(t => atWork(t.run))) this.load();
  }

  /** Set or clear a todo's reminder (0). Told once, by a notification, when
   *  it comes; due, it is on Home under Needs you. */
  async remind(t: Todo, at: number) {
    try {
      const saved = await PATCH<Todo>(`/api/todos/${t.id}`, { remind_at: at });
      this.replace(saved);
      app.say(at ? `I'll remind you ${remindLabel(at).toLowerCase()}.` : 'Reminder cleared.', 'sage');
    } catch (error) { app.fail(error); }
  }

  async toggle(t: Todo) {
    const done = t.done ? 0 : 1;
    t.done = done;
    try {
      const saved = await PATCH<Todo>(`/api/todos/${t.id}`, { done });
      this.replace(saved);
      // The server archives the notes a finished todo explained - unless
      // another open todo still needs them - and brings back exactly those.
      const notes = (saved.links || []).filter(l => l.kind === 'note');
      const archived = notes.filter(l => l.archived).length;
      if (done && archived) {
        app.say(`Done — ${plural(archived, 'linked note')} archived with it.`, 'sage', () => this.toggle(t), 'Undo');
      } else if (!done && notes.length) {
        app.say('Reopened — its notes are back.', 'sage');
      }
      app.refreshCounts();
    } catch (error) { t.done = done ? 0 : 1; app.fail(error); }
  }

  startEdit(t: Todo) {
    this.editing = t.id;
    this.editText = t.text;
  }

  async saveEdit() {
    const t = this.items.find(x => x.id === this.editing);
    const text = this.editText.trim();
    this.editing = 0;
    if (!t || !text || text === t.text) return;
    const before = t.text;
    t.text = text;
    try { await PATCH(`/api/todos/${t.id}`, { text }); } catch (error) { t.text = before; app.fail(error); }
  }

  cancelEdit() { this.editing = 0; }

  async remove(t: Todo) {
    try {
      await DELETE(`/api/todos/${t.id}`);
      this.items = this.items.filter(x => x.id !== t.id);
      this.selected.delete(t.id);
      app.refreshCounts();
      // A copy Claude changed is the user's work too: it is never deleted
      // without a word, so it is said where it stays.
      const kept = t.run?.changes.length ? ` Claude's copy, with what it changed, stays in ${t.run.worktree}.` : '';
      app.say(`Todo deleted.${kept}`, 'rose', () => this.restore([t]), 'Undo');
    } catch (error) { app.fail(error); }
  }

  /**
   * Bring deleted todos back: the same text, place, links, state and place
   * in the list. Their ids are new and their dates are today's - the server
   * has no "undelete", and a todo is little more than its words. Marking one
   * done again archives its notes again, which is where they were.
   */
  async restore(list: Todo[], also = '') {
    try {
      for (const t of list) {
        const links = t.links.map(l => ({ kind: l.kind, id: l.id }));
        const made = await POST<Todo>('/api/todos', { text: t.text, project_id: t.project_id || 0, links, ...(t.run ? { run: t.run } : {}) });
        await PATCH(`/api/todos/${made.id}`, { sort_order: t.sort_order, ...(t.done ? { done: 1 } : {}) });
      }
      await this.load();
      app.refreshCounts();
      app.say(`${list.length === 1 ? 'Todo' : plural(list.length, 'todo')} restored.${also}`, 'sage');
    } catch (error) { app.fail(error); }
  }

  async clearDone() {
    if (!confirm('Remove every finished todo here?')) return;
    try {
      await POST('/api/todos/clear-done', { project_id: app.pid, scope: this.scope });
      await this.load();
    } catch (error) { app.fail(error); }
  }

  copy(t: Todo) { return app.copyText(t.text, 'Todo copied.'); }

  /** A todo with its details in a note: make the note, link it, open it. */
  async addDetailsNote(t: Todo) {
    try {
      const note = await POST('/api/notes', { project_id: t.project_id || 0, title: head(t), body: '' });
      const saved = await POST<Todo>(`/api/todos/${t.id}/links`, { kind: 'note', id: note.id });
      this.replace(saved);
      await app.openItem('note', note);
    } catch (error) { app.fail(error); }
  }

  async unlink(t: Todo, link: TodoLink) {
    try { this.replace(await DELETE<Todo>(`/api/todos/${t.id}/links/${link.kind}/${link.id}`)); }
    catch (error) { app.fail(error); }
  }

  async linkNote(t: Todo, noteId: number) {
    try { this.replace(await POST<Todo>(`/api/todos/${t.id}/links`, { kind: 'note', id: noteId })); }
    catch (error) { app.fail(error); }
  }

  /** A linked note may live anywhere - the picker searches every note - so
   *  it is fetched first, and opened where it actually lives. */
  async openLink(link: TodoLink) {
    if (link.kind === 'response') {
      if (app.has('peekResponse')) return app.act('peekResponse', link.id);
      return app.openItem('response', { id: link.id, project_id: link.project_id || 0 });
    }
    if (link.kind === 'media') return app.act('openMedia', link.id, [link.id]);
    try {
      const note = await GET(`/api/notes/${link.id}`);
      await app.openItem('note', note);
    } catch (error) { app.fail(error); }
  }

  move(t: Todo) { app.act('move', t, 'todo'); }

  /** Opened from anywhere - a search hit, a chip on a note, a toast. */
  async reveal(item: { id: number; project_id?: number | null; done?: number }) {
    await app.go(item.project_id || 0, 'todos');
    const t = this.items.find(x => x.id === item.id);
    if (item.done || t?.done) this.showDone = true;
    app.flash(`todo-${item.id}`);
  }

  /* ── the selection ─────────────────────────────────────────────────── */
  pick(t: Todo, range = false) {
    if (range && this.anchor) {
      const rows = this.visible;
      const a = rows.findIndex(x => x.id === this.anchor);
      const b = rows.findIndex(x => x.id === t.id);
      if (a >= 0 && b >= 0) {
        for (const x of rows.slice(Math.min(a, b), Math.max(a, b) + 1)) this.selected.add(x.id);
        return;
      }
    }
    if (this.selected.has(t.id)) this.selected.delete(t.id); else this.selected.add(t.id);
    this.anchor = t.id;
  }

  selectAll() { for (const t of this.visible) this.selected.add(t.id); }

  clearSelection() { this.selected.clear(); this.anchor = 0; }

  /** Done for all of them - or, when every one is done already, reopen. */
  async markPicked() {
    const list = this.picked;
    const done = list.some(t => !t.done) ? 1 : 0;
    try {
      const saved = await Promise.all(list.filter(t => t.done !== done)
        .map(t => PATCH<Todo>(`/api/todos/${t.id}`, { done })));
      saved.forEach(s => this.replace(s));
      const archived = new Set(saved.flatMap(s => (s.links || []).filter(l => l.kind === 'note' && l.archived).map(l => l.id))).size;
      this.clearSelection();
      app.refreshCounts();
      app.say(done
        ? `${plural(saved.length, 'todo')} done${archived ? ` — ${plural(archived, 'linked note')} archived with them` : ''}.`
        : `${plural(saved.length, 'todo')} reopened.`, 'sage');
    } catch (error) { app.fail(error); await this.load(); }
  }

  async deletePicked() {
    const list = this.picked;
    if (!list.length) return;
    try {
      await Promise.all(list.map(t => DELETE(`/api/todos/${t.id}`)));
      this.items = this.items.filter(t => !this.selected.has(t.id));
      this.clearSelection();
      app.refreshCounts();
      app.say(`${plural(list.length, 'todo')} deleted.`, 'rose', () => this.restore(list), 'Undo');
    } catch (error) { app.fail(error); await this.load(); }
  }

  /**
   * The todos, written out as a new note's task list - and, to convert,
   * deleted once the note exists. The note goes where the place on screen
   * is: in General with every project showing, that is General too.
   */
  async toNote(list: Todo[], convert = false) {
    if (!list.length) return;
    // Keep the order they are drawn in, not the order they were picked.
    const order = this.visible.map(t => t.id);
    const sorted = [...list].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
    try {
      const note = await POST('/api/notes', { project_id: app.pid, body: `${asMarkdown(sorted)}\n`, title: '' });
      if (convert) {
        await Promise.all(sorted.map(t => DELETE(`/api/todos/${t.id}`)));
        const gone = new Set(sorted.map(t => t.id));
        this.items = this.items.filter(t => !gone.has(t.id));
      }
      for (const t of sorted) this.selected.delete(t.id);
      app.refreshCounts();
      const n = plural(sorted.length, 'todo');
      // Undo brings the todos back and leaves the note: it may already have
      // been typed into, and a copy of a list harms nothing.
      if (convert) app.say(`${n} turned into a note.`, 'sage', () => this.restore(sorted, ' The note stays.'), 'Undo');
      else app.say(`${n} copied into a new note.`, 'sage');
      await app.openItem('note', note);
    } catch (error) { app.fail(error); await this.load(); }
  }
}

export const todos = new Todos();

/** When a reminder is, in words: "Today 18:00", "Tomorrow 09:00",
 *  "Mon 28 Dec 09:00" - and "Due since …" once it has come. */
export function remindLabel(at: number, now = Date.now() / 1000): string {
  const d = new Date(at * 1000);
  const time = d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  const start = new Date(); start.setHours(0, 0, 0, 0);
  const day = Math.floor((d.getTime() - start.getTime()) / 86_400_000);
  const when = day === 0 ? `Today ${time}` : day === 1 ? `Tomorrow ${time}` : day === -1 ? `Yesterday ${time}`
    : `${d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })} ${time}`;
  return at <= now ? `Due since ${when.charAt(0).toLowerCase()}${when.slice(1)}` : when;
}
