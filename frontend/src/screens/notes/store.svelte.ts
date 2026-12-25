/* Notes - the user's own text.
 *
 * v3's model (agreed 10 Oct 2026): a note is **text** - always edited, no
 * Read view - unless it is **Markdown**, which reads rendered and edits on E,
 * a double-click or the Edit button. `notes.plain` is that format: 1 text,
 * 0 Markdown. Every note is in a folder; a place's default is Scratch. */

import { tick } from 'svelte';
import { SvelteSet } from 'svelte/reactivity';
import { DELETE, GET, PATCH, POST, qs } from '$lib/api';
import { app } from '$lib/app.svelte';
import { excerptWindows, esc, markEscaped, markHtml, queryRegex, renderBody } from '$lib/render';
import { firstLine } from '$lib/text';
import { fmtDate, fmtNum } from '$lib/format';
import type { Folder } from '$lib/types';

export interface Note {
  id: number; project_id: number | null; folder_id: number | null; folder_name?: string;
  project_name?: string; title: string; body: string; pinned: number;
  archived: number; plain: number;
  /** 'claude' for a note a session wrote through SijilMCP (3.11). */
  author?: string;
  source_response_id: number | null; char_count: number; created_at: number; updated_at: number;
  tags?: string[]; todos?: { id: number; text: string; done: number }[];
}
export interface NoteGroup { key: string; folder: Folder | null; label: string; items: Note[]; count: number; folded: boolean; head: boolean }

/** The filter strip: one at a time. The archive is asked of the server; the
 *  origin views narrow what it sent. */
export type NoteView = 'all' | 'response' | 'mine' | 'archived';

class Notes {
  items = $state<Note[]>([]);
  loading = $state(false);
  matched = $state('');
  view = $state<NoteView>('all');
  /** While searching: every note in every project, one flat list. */
  global = $state(false);
  current = $state<Note | null>(null);
  /** A Markdown note reads (`read`) or is edited (`edit`); a text note is
   *  always edited. */
  mode = $state<'read' | 'edit'>('edit');
  saving = $state<'' | 'editing' | 'saving' | 'saved'>('');
  newFolder = $state<string | null>(null);
  renaming = $state(0);
  renameText = $state('');
  /** Notes picked with Ctrl+click, for merging and moving together. */
  selected = new SvelteSet<number>();
  /** Where the arrow keys are, when it is not the open note. */
  navKey = $state('');

  /** The text on screen, kept out of reactive state: copying a megabyte of
   *  log into state on every keystroke would be felt. */
  draft = '';
  private timer: ReturnType<typeof setTimeout> | undefined;
  private busyNew = false;

  get isMarkdown() { return !!this.current && !this.current.plain; }
  /** The editor is what shows: a text note always, a Markdown one in Edit. */
  get editing() { return !!this.current && (!!this.current.plain || this.mode === 'edit'); }

  reset() {
    this.items = [];
    this.current = null;
    this.view = 'all';
    this.global = false;
    this.selected.clear();
    this.navKey = '';
  }

  /* ── the list ─────────────────────────────────────────────────────────── */
  async load() {
    this.loading = true;
    const pid = app.pid;
    try {
      // `#important` in the box is the tag, when there is one of that name.
      const q = app.q.trim();
      const tag = q.startsWith('#') ? app.tags.find(t => t.name.toLowerCase() === q.slice(1).toLowerCase())?.name || '' : '';
      const data = await GET(`/api/notes${qs({
        project_id: pid, archived: this.view === 'archived', tag,
        q: tag ? '' : q, everywhere: this.global && app.searching,
      })}`);
      if (pid !== app.pid) return;
      this.items = data.items;
      this.matched = data.matched;
      // A note moved to another place (or filtered away) is not this list's
      // to show any more.
      if (this.current && !this.items.some(x => x.id === this.current!.id) && !app.searching) this.current = null;
      // Land on something: the top of the first open folder, unless a note
      // is already open.
      if (!this.current && this.items.length) {
        const first = this.groups.find(g => !g.folded && g.items.length)?.items[0] || this.shown[0];
        if (first) await this.open(first);
      }
    } catch (error) { app.fail(error); } finally { this.loading = false; }
  }

  /** What the list shows after the origin filters. */
  get shown(): Note[] {
    const v = this.view;
    if (v === 'response') return this.items.filter(n => n.source_response_id);
    if (v === 'mine') return this.items.filter(n => !n.source_response_id && n.author !== 'claude');
    return this.items;
  }

  async setView(v: NoteView) {
    if (v !== 'all' && v === this.view) v = 'all';          // a second click clears it
    await this.flush();
    const refetch = v === 'archived' || this.view === 'archived';
    this.view = v;
    this.selected.clear();
    if (refetch) { this.current = null; await this.load(); }
  }

  /** The note list grouped under its folders - the one sidebar. Every
   *  folder shows while nothing narrows the list (an empty one is still
   *  somewhere to drop a note); a filter or a search hides the folders it
   *  emptied. Searching every project is one flat list. Latest first, the
   *  folders as well as the notes in them. */
  get groups(): NoteGroup[] {
    const items = this.shown;
    if (this.global && app.searching) return [{ key: 'all', head: false, folder: null, label: '', items, count: items.length, folded: false }];
    const narrowed = app.searching || this.view !== 'all';
    const folded = new Set(app.searching ? [] : (app.settings.notes_folded || []));
    const groups: NoteGroup[] = [];
    const folders = app.overview.folders || [];
    // The server's order, kept as notes are saved: a save moves its row's
    // `updated_at` and nothing else, so a note edited at the bottom of its
    // folder stayed there until the list was loaded again (todo 66).
    const order = (a: Note, b: Note) => (b.pinned || 0) - (a.pinned || 0) || (b.updated_at || 0) - (a.updated_at || 0);
    for (const f of folders) {
      const mine = items.filter(n => n.folder_id === f.id).sort(order);
      if (narrowed && !mine.length) continue;
      groups.push({ key: `f${f.id}`, head: true, folder: f, label: f.name, items: mine,
        count: narrowed ? mine.length : (f.note_count || mine.length), folded: folded.has(`f${f.id}`) });
    }
    // A note whose folder this place does not know (General's, in a search
    // of every project) still shows.
    const known = new Set(folders.map(f => f.id));
    const loose = items.filter(n => !n.folder_id || !known.has(n.folder_id));
    if (loose.length) groups.push({ key: 'u', head: groups.length > 0, folder: null, label: 'Elsewhere', items: loose, count: loose.length, folded: false });
    const latest = (g: NoteGroup) => Math.max((g.folder as any)?.last_at || g.folder?.created_at || 0, ...g.items.map(n => n.updated_at || 0));
    return groups.sort((a, b) => latest(b) - latest(a));
  }

  toggleFold(key: string) {
    if (app.searching) return;                     // a search shows every match
    const folded = new Set<string>(app.settings.notes_folded || []);
    if (folded.has(key)) folded.delete(key); else folded.add(key);
    app.setSetting('notes_folded', [...folded]);
  }

  unfold(key: string) {
    const folded: string[] = app.settings.notes_folded || [];
    if (folded.includes(key)) app.setSetting('notes_folded', folded.filter(k => k !== key));
  }

  /* ── one note ─────────────────────────────────────────────────────────── */
  async open(n: { id: number }, mode: 'read' | 'edit' | null = null) {
    try {
      await this.flush();
      const full: Note = await GET(`/api/notes/${n.id}`);
      this.current = full;
      this.draft = full.body;
      // A Markdown note opens to read when it has something to read.
      this.mode = mode || (full.plain || !full.body.trim() ? 'edit' : 'read');
      this.saving = '';
      this.navKey = '';
    } catch (error: any) {
      app.say(String(error.message), error.status === 404 ? 'amber' : 'rose');
      if (error.status === 404) {
        this.items = this.items.filter(x => x.id !== n.id);
        if (this.current?.id === n.id) this.current = null;
        app.refreshCounts();
      }
    }
  }

  /** Put the open note away - a click on the list's empty space. */
  async close() {
    await this.flush();
    this.current = null;
  }

  /** A new note, in `folderId` or the place's Scratch. The cursor goes in
   *  its text: a title is optional. */
  async create(body = '', folderId: number | null = null, format: 'text' | 'markdown' | '' = '') {
    // A second press while the first is on its way made a second empty note.
    if (this.busyNew) return null;
    this.busyNew = true;
    try {
      await this.flush();
      const note: Note = await POST('/api/notes', {
        project_id: app.view === 'place' ? app.pid : 0, body, folder_id: folderId,
        ...(format ? { format } : { format: app.setting('note_format') }),
      });
      if (app.view !== 'place' || app.tab !== 'notes') await app.setTab('notes');
      if (this.view !== 'all') { this.view = 'all'; await this.load(); }
      if (note.folder_id) this.unfold(`f${note.folder_id}`);
      if (!app.overview.folders.some(f => f.id === note.folder_id)) await app.loadOverview();
      this.items = [note, ...this.items.filter(x => x.id !== note.id)];
      // A copy, never the list's row: a save writes the row's trimmed title
      // and 1,500-character excerpt, and on the open note that ate the space
      // just typed in the title.
      this.current = { ...note };
      this.draft = note.body;
      this.mode = 'edit';
      this.saving = '';
      app.bumpSummary('notes', 1);
      editorFocus.request();
      return note;
    } catch (error) { app.fail(error); return null; } finally { this.busyNew = false; }
  }

  /** A new note straight from the clipboard, read by the server so the
   *  webview never asks for a clipboard permission. */
  async paste() {
    try {
      const clip = await GET('/api/clipboard');
      if (!clip.text.trim()) { app.say('The clipboard is empty.', 'tan'); return; }
      await this.create(clip.text);
      app.say('Pasted into a new note.', 'sage');
    } catch (error) { app.fail(error); }
  }

  /* ── saving ───────────────────────────────────────────────────────────── */
  /** The editor's text changed. Autosave: half a second out. */
  edited(text: string) {
    this.draft = text;
    this.queue();
  }

  /** Something other than the text changed - the title. */
  queue() {
    this.saving = 'editing';
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), 500);
  }

  text() { return this.current ? this.draft : ''; }

  async flush() {
    clearTimeout(this.timer);
    const n = this.current;
    if (!n || this.saving !== 'editing') return;
    this.saving = 'saving';
    const body = this.draft;
    // The Read view draws from `body`; it is current the moment this runs.
    n.body = body;
    try {
      const saved: Note = await PATCH(`/api/notes/${n.id}`, { title: n.title, body });
      const row = this.items.find(x => x.id === n.id);
      if (row && row !== n) Object.assign(row, { title: saved.title, body: body.slice(0, 1500),
        char_count: body.length, updated_at: saved.updated_at });
      if (this.current?.id === n.id) this.current.updated_at = saved.updated_at;
      if (this.saving === 'saving') this.saving = 'saved';
    } catch (error: any) {
      this.saving = 'editing';
      if (error.status === 404) { app.say(String(error.message), 'amber'); this.current = null; return this.load(); }
      app.fail(error);
    }
    return undefined;
  }

  /** Claude changed the open note (3.19). Left stale, the next key typed
   *  would save the old text over what Claude wrote. */
  async changedOutside(id: number) {
    if (this.current?.id !== id || this.saving === 'editing' || this.saving === 'saving') return;
    try {
      const fresh: Note = await GET(`/api/notes/${id}`);
      // Typed in while it was on its way: the user's text stays.
      const now: string = this.saving;
      if (this.current?.id !== id || now === 'editing' || now === 'saving') return;
      this.draft = fresh.body;
      this.current = fresh;
    } catch { /* it catches up on the next open */ }
  }

  /** A todo was linked to the open note: its chips under the title. */
  async refreshLinks(id: number) {
    if (this.current?.id !== id) return;
    try {
      const fresh: Note = await GET(`/api/notes/${id}`);
      if (this.current?.id === id) this.current.todos = fresh.todos;
    } catch { /* the chips catch up on the next open */ }
  }

  async patch(fields: Partial<Note> & Record<string, any>, reload = false, target: Note | null = this.current) {
    if (!target) return;
    if (target.id === this.current?.id) await this.flush();
    try {
      const saved: Note = await PATCH(`/api/notes/${target.id}`, fields);
      if (this.current?.id === target.id) {
        this.current = { ...saved, body: this.current.body };
      }
      const row = this.items.find(x => x.id === target.id);
      if (row) Object.assign(row, { ...saved, body: saved.body.slice(0, 1500) });
      if (reload) { await this.load(); app.loadOverview(); }
    } catch (error) { app.fail(error); }
  }

  /** Text or Markdown: how the note reads. Nothing in the text changes. */
  async setFormat(markdown: boolean, n: Note | null = this.current) {
    if (!n) return;
    await this.patch({ plain: markdown ? 0 : 1 }, false, n);
    if (this.current?.id === n.id) this.mode = markdown && this.draft.trim() ? 'read' : 'edit';
    app.say(markdown ? 'Markdown: it reads rendered, and E edits it.' : 'Text: always edited, shown exactly as typed.', 'sage');
  }

  /** Pinned: on top of its folder (the list's order is the server's). */
  async togglePin(n: Note | null = this.current) {
    if (!n) return;
    await this.patch({ pinned: n.pinned ? 0 : 1 }, true, n);
  }

  async archive(n: Note | null = this.current) {
    if (!n) return;
    const archived = n.archived ? 0 : 1;
    await this.patch({ archived }, false, n);
    this.items = this.items.filter(x => x.id !== n.id);
    if (this.current?.id === n.id) this.current = null;
    app.loadOverview();
    app.say(archived ? 'Note archived.' : 'Note restored.', 'sage', () => app.openItem('note', { ...n, archived }), 'Show');
  }

  async remove(n: Note | null = this.current) {
    if (!n) return;
    const text = n.id === this.current?.id ? this.draft : n.body;
    if (text.trim() && !confirm(`Delete “${this.label(n)}”? This cannot be undone.`)) return;
    try {
      if (n.id === this.current?.id) { clearTimeout(this.timer); this.saving = ''; }
      await DELETE(`/api/notes/${n.id}`);
      this.items = this.items.filter(x => x.id !== n.id);
      this.selected.delete(n.id);
      if (this.current?.id === n.id) {
        this.current = null;
        if (this.shown.length) await this.open(this.shown[0]);
      }
      app.refreshCounts();
      app.say('Note deleted.', 'rose');
    } catch (error) { app.fail(error); }
  }

  async moveToFolder(n: Note, folderId: number) {
    if (n.id === this.current?.id) await this.flush();
    await this.patch({ folder_id: folderId }, false, n);
    this.unfold(`f${folderId}`);
    await app.loadOverview();
    await this.load();
  }

  /** Through the editor when it holds the note, so the repair is one
   *  undoable step like any other edit. */
  async fixArabic(apply: (text: string) => void) {
    const n = this.current;
    if (!n) return;
    try {
      const result = await POST('/api/arabic/fix', { text: this.draft });
      if (!result.changed) { app.say('The Arabic here already reads correctly.', 'sage'); return; }
      apply(result.text);
      await this.flush();
      app.say(`Repaired ${result.flips} reversed Arabic runs.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  /** Join the selected notes - or `ids` - into the first, in list order;
   *  the others are archived, never deleted. */
  async merge(ids: number[] = [...this.selected]) {
    if (ids.length < 2) return;
    const order = this.shown.map(n => n.id);
    ids = [...ids].sort((a, b) => order.indexOf(a) - order.indexOf(b));
    const first = this.items.find(n => n.id === ids[0]);
    if (!confirm(`Merge ${ids.length} notes into “${first ? this.label(first) : 'the first'}”? The others are archived, not deleted.`)) return;
    try {
      await this.flush();
      const result = await POST('/api/notes/merge', { ids });
      this.selected.clear();
      await this.load();
      await this.open(result.item);
      app.refreshCounts();
      app.say(`Merged ${ids.length} notes. The others are in the archive.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  /** A copy of one note in a file the user chooses - the note stays here.
   *  The open note sends what is on screen, saved or not. */
  async exportOne(n: Note | null = this.current) {
    if (!n) return;
    try {
      const open = this.current?.id === n.id;
      if (open) await this.flush();
      const result = await POST(`/api/notes/${n.id}/export`, open ? { body: this.text() } : {});
      if (result.cancelled) return;
      app.say(`Exported to ${result.path.split(/[\\/]/).pop()}.`, 'sage', () => app.reveal(result.path), 'Show file');
    } catch (error) { app.fail(error); }
  }

  /** Several notes - the selection, or a folder - each a file, in a new
   *  folder inside the one the user chooses. */
  async exportMany(what: { ids?: number[]; folder_id?: number } = { ids: [...this.selected] }) {
    try {
      await this.flush();
      const result = await POST('/api/notes/export', what);
      if (result.cancelled) return;
      const problems = result.problems?.length ? ` ${result.problems.length} could not be written.` : '';
      app.say(`Exported ${result.notes} note${result.notes === 1 ? '' : 's'}.${problems}`, problems ? 'amber' : 'sage',
        () => app.reveal(result.path), 'Show folder');
    } catch (error) { app.fail(error); }
  }

  toggleSelect(id: number) {
    if (this.selected.has(id)) this.selected.delete(id); else this.selected.add(id);
  }

  /* ── folders ──────────────────────────────────────────────────────────── */
  async createFolder() {
    const name = (this.newFolder || '').trim();
    this.newFolder = null;
    if (!name) return;
    try {
      await POST('/api/folders', { project_id: app.pid, name });
      await app.loadOverview();
    } catch (error) { app.fail(error); }
  }

  startRename(f: Folder) { this.renaming = f.id; this.renameText = f.name; }

  async renameFolder(f: Folder) {
    const name = this.renameText.trim();
    this.renaming = 0;
    if (!name || name === f.name) return;
    try { await PATCH(`/api/folders/${f.id}`, { name }); await app.loadOverview(); } catch (error) { app.fail(error); }
  }

  async deleteFolder(f: Folder) {
    const n = f.note_count || 0;
    if (!confirm(n ? `Delete the folder “${f.name}”? Its ${fmtNum(n)} note${n === 1 ? '' : 's'} move to Scratch.` : `Delete the folder “${f.name}”?`)) return;
    try {
      await DELETE(`/api/folders/${f.id}`);
      await app.loadOverview();
      await this.load();
    } catch (error) { app.fail(error); }
  }

  async dropOnFolder(noteId: number, folderId: number) {
    const n = this.items.find(x => x.id === noteId);
    if (!n || n.folder_id === folderId) return;
    await this.moveToFolder(n, folderId);
    if (this.current?.id === noteId) this.current.folder_id = folderId;
    app.say('Moved.', 'sage');
  }

  /* ── how a note reads in the list ─────────────────────────────────────── */
  /** Its own title, or *Untitled* - never its first line dressed up as one;
   *  the snippet underneath tells them apart. */
  title(n: Note) { return n.title || 'Untitled'; }
  untitled(n: Note) { return !n.title; }
  /** Where there is no snippet beside it, the first line says more. */
  label(n: Note) { return this.untitled(n) ? firstLine(n.body) || 'Untitled' : this.title(n); }

  snippet(n: Note) {
    const re = queryRegex(app.q);
    const cut = excerptWindows(n.body, re, 40);
    const text = (cut ? cut.windows[0] : n.body).replace(/[#>*`|]/g, '').replace(/\s+/g, ' ').trim();
    return markEscaped(esc(text.slice(0, 160)), re);
  }

  highlight(text: string) { return markEscaped(esc(text || ''), queryRegex(app.q)); }

  /** The Read view: Markdown rendered, with the search marked. */
  html(n: Note) { return markHtml(renderBody(n.body || ''), queryRegex(app.q)); }

  meta(n: Note) {
    const words = (this.draft.match(/\S+/g) || []).length;
    return `${fmtNum(words)} ${words === 1 ? 'word' : 'words'} · edited ${fmtDate(n.updated_at)}`;
  }

  /* ── keys: the arrows walk the list ───────────────────────────────────── */
  get rows() {
    const rows: { key: string; dir?: boolean; fold?: string; folded?: boolean; depth: number; item?: Note }[] = [];
    for (const g of this.groups) {
      if (g.head) rows.push({ key: `d:${g.key}`, dir: true, fold: g.key, folded: g.folded, depth: 0 });
      if (!g.folded) for (const n of g.items) rows.push({ key: `n:${n.id}`, item: n, depth: g.head ? 1 : 0 });
    }
    return rows;
  }

  get at() { return this.navKey || (this.current ? `n:${this.current.id}` : ''); }

  async step(key: string) {
    if ((document.activeElement as HTMLElement | null)?.closest?.('[data-nav]')) (document.activeElement as HTMLElement).blur();
    const rows = this.rows;
    if (!rows.length) return;
    const i = rows.findIndex(r => r.key === this.at);
    const row = rows[i];
    const go = async (r: (typeof rows)[number]) => {
      if (r.dir) this.navKey = r.key; else { await this.open(r.item!); this.navKey = ''; }
      await tick();
      document.querySelector(`[data-nav="${CSS.escape(r.key)}"]`)?.scrollIntoView({ block: 'nearest' });
    };
    if (key === 'ArrowDown' || key === 'ArrowUp') {
      const j = i < 0 ? (key === 'ArrowDown' ? 0 : rows.length - 1)
        : Math.max(0, Math.min(rows.length - 1, i + (key === 'ArrowDown' ? 1 : -1)));
      if (j !== i) await go(rows[j]);
    } else if (key === 'ArrowLeft' && row) {
      if (row.dir && !row.folded && !app.searching) { this.toggleFold(row.fold!); return; }
      for (let k = i - 1; k >= 0; k -= 1) if (rows[k].dir && rows[k].depth < row.depth) { await go(rows[k]); return; }
    } else if (key === 'ArrowRight' && row?.dir) {
      if (row.folded) this.toggleFold(row.fold!);
      else if (rows[i + 1] && rows[i + 1].depth > row.depth) await go(rows[i + 1]);
    } else if (key === 'Enter' && row?.dir) {
      this.toggleFold(row.fold!);
    }
  }
}

export const notes = new Notes();

/** "Put the cursor in the editor once it is there" - asked by the store,
 *  answered by the view that owns the editor. */
class EditorFocus {
  pending = $state(0);
  request() { this.pending += 1; }
}
export const editorFocus = new EditorFocus();
