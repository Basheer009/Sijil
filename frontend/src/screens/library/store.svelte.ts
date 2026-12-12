/* The Library: imported text files and folders. Not a project - nothing
 * syncs into it, and nothing here ever writes to the files it came from.
 * The user picks files or a folder, the text is copied in as it is, and the
 * user types the separator line that splits a file into sections. There is
 * no guessing beyond offering the lines that look like separators.
 *
 * The shelf (folders and files, no bodies) comes with the bootstrap; a file's
 * text is fetched when it is opened. */

import { tick } from 'svelte';
import { app } from '$lib/app.svelte';
import { DELETE, GET, PATCH, POST } from '$lib/api';
import { separatorGuesses, splitSections } from '$lib/text';

export interface LibFolder {
  id: number; parent_id: number | null; name: string; collapsed: number;
  source_path?: string; doc_count?: number;
}
export interface LibDocRow {
  id: number; folder_id: number | null; name: string; separator: string;
  source_path?: string; char_count?: number; written_at?: number; updated_at?: number;
}
export interface LibDoc extends LibDocRow {
  body: string; trail: string[]; source_exists: boolean;
}
export type LibRow =
  | { key: string; kind: 'folder'; depth: number; item: LibFolder; count: number }
  | { key: string; kind: 'doc'; depth: number; item: LibDocRow };

interface Shelf { folders: LibFolder[]; docs: LibDocRow[] }

class Library {
  folders = $state<LibFolder[]>([]);
  docs = $state<LibDocRow[]>([]);
  /** The file on screen, with its text. */
  doc = $state<LibDoc | null>(null);
  /** What is being renamed in place: `f<id>`, `d<id>`, or `head` (the
   *  file's name in the header). One at a time. */
  renaming = $state('');
  renameText = $state('');
  /** The separator box, as typed - saved on Enter or when it loses focus. */
  sepText = $state('');
  /** A folder id lit while something is dragged over it; -1 is the heading. */
  dropTarget = $state(0);

  /* Find in this file. `q` trails the header box by its debounce, so the
   * sections re-render once per pause, not once per key. */
  q = $state('');
  pos = $state(-1);
  count = $state(0);
  /** The element the sections are drawn into, and its scroller; bound by
   *  the view. Raw: an element is never proxied. */
  bodyEl = $state.raw<HTMLElement | null>(null);
  scrollEl = $state.raw<HTMLElement | null>(null);
  private marks: HTMLElement[] = [];

  /** The shelf as flat rows with a depth: a folder, then - when it is open -
   *  its subfolders and files, indented. */
  rows = $derived.by(() => {
    const rows: LibRow[] = [];
    const walk = (parent: number, depth: number) => {
      for (const f of this.folders.filter(x => (x.parent_id || 0) === parent)) {
        rows.push({ key: `f${f.id}`, kind: 'folder', depth, item: f, count: this.countIn(f.id) });
        if (!f.collapsed) walk(f.id, depth + 1);
      }
      for (const d of this.docs.filter(x => (x.folder_id || 0) === parent)) {
        rows.push({ key: `d${d.id}`, kind: 'doc', depth, item: d });
      }
    };
    walk(0, 0);
    return rows;
  });

  sections = $derived(this.doc ? splitSections(this.doc.body, this.doc.separator) as string[] : []);

  /** Lines in the file that look like separators, other than the one in use. */
  guesses = $derived(this.doc
    ? (separatorGuesses(this.doc.body) as { line: string; n: number }[]).filter(g => g.line !== this.doc!.separator)
    : []);

  setFrom(shelf: Shelf | null | undefined) {
    this.folders = shelf?.folders || [];
    this.docs = shelf?.docs || [];
  }

  async load() {
    try { this.setFrom(await GET<Shelf>('/api/library')); } catch (error) { app.fail(error); }
  }

  /** Files in a folder and everything under it. */
  countIn(folderId: number): number {
    let n = this.docs.filter(d => d.folder_id === folderId).length;
    for (const f of this.folders.filter(x => x.parent_id === folderId)) n += this.countIn(f.id);
    return n;
  }

  /** Is folder `id` the folder `top`, or somewhere inside it? */
  folderInside(id: number | null, top: number) {
    let current = id || 0;
    const seen = new Set<number>();
    while (current && !seen.has(current)) {
      if (current === top) return true;
      seen.add(current);
      current = this.folders.find(f => f.id === current)?.parent_id || 0;
    }
    return false;
  }

  toggleFolder(f: LibFolder) {
    const collapsed = f.collapsed ? 0 : 1;
    this.folders = this.folders.map(x => (x.id === f.id ? { ...x, collapsed } : x));
    PATCH(`/api/library/folders/${f.id}`, { collapsed }).catch(e => app.fail(e));
  }

  /* ── a file ───────────────────────────────────────────────────────────── */
  async open(id: number) {
    // The Library lives in the main window.
    if (app.focused) return app.openWindow(null, { open: `library:${id}:0` });
    let doc: LibDoc;
    try {
      doc = await GET<LibDoc>(`/api/library/docs/${id}`);
    } catch (error) {
      app.fail(error);
      this.load();
      return undefined;
    }
    await app.setView('library');
    this.doc = doc;
    this.sepText = doc.separator;
    this.renaming = '';
    // A file opened while another was showing keeps the view, and setView
    // only clears the box on the way in.
    app.q = '';
    this.q = '';
    this.pos = -1;
    this.count = 0;
    await tick();
    this.scrollEl?.scrollTo({ top: 0 });
    return undefined;
  }

  /** Open a file from a search, a link or another window, and find `q` in it. */
  async reveal(id: number, q = '') {
    if (app.focused) return app.openWindow(null, { open: `library:${id}:0`, ...(q ? { q } : {}) });
    await this.open(id);
    if (q && this.doc?.id === id) { app.q = q; await this.find(q); }
    return undefined;
  }

  async setSeparator(value: string) {
    const d = this.doc;
    if (!d) return;
    this.sepText = value;
    try {
      const saved = await PATCH<LibDocRow>(`/api/library/docs/${d.id}`, { separator: value });
      if (this.doc?.id !== d.id) return;
      this.doc = { ...this.doc, separator: saved.separator, updated_at: saved.updated_at };
      this.sepText = saved.separator;
      this.docs = this.docs.map(x => (x.id === d.id ? { ...x, separator: saved.separator } : x));
      await this.afterRender();
    } catch (error) { app.fail(error); }
  }

  async reloadDoc() {
    const d = this.doc;
    if (!d) return;
    try {
      const saved = await POST<LibDoc>(`/api/library/docs/${d.id}/reload`);
      // The reload answers with the row, which has no trail.
      this.doc = { ...d, ...saved, trail: d.trail, source_exists: true };
      this.sepText = this.doc.separator;
      await this.afterRender();
      app.say(`Read ${d.name} again from disk.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  async deleteDoc() {
    const d = this.doc;
    if (!d) return;
    if (!confirm(`Remove “${d.name}” from the Library?\n\nOnly Sijil's copy goes — the file on disk, if it is still there, is not touched.`)) return;
    try {
      await DELETE(`/api/library/docs/${d.id}`);
    } catch (error) { app.fail(error); return; }
    await this.leaveDoc();
    await this.load();
    app.say('Removed from the Library.', 'rose');
  }

  /** The file on screen is gone: back to the place the window was on. */
  private async leaveDoc() {
    this.doc = null;
    if (app.view === 'library') await app.go(app.pid);
  }

  /* ── importing, folders ───────────────────────────────────────────────── */
  async importInto(kind: 'files' | 'folder', folderId = 0) {
    app.closeMenu();
    try {
      // The server asks the window for files or a folder; nothing is read
      // until the user has picked.
      const result = await POST('/api/library/import', { kind, folder_id: folderId || null });
      if (result.cancelled) return;
      this.setFrom(result);
      if (result.problems?.length) app.say(result.problems.slice(0, 3).join(' '), 'rose');
      if (!result.added) return;
      if (folderId) this.expand(folderId);
      const first = kind === 'folder'
        ? this.docs.find(d => this.folderInside(d.folder_id, result.folder_id))
        : this.docs.find(d => d.id === result.doc_ids?.[0]);
      if (first) await this.open(first.id);
      app.say(`Imported ${result.added} file${result.added === 1 ? '' : 's'} into the Library.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  async newFolder(parentId = 0) {
    app.closeMenu();
    try {
      const result = await POST('/api/library/folders', { name: 'New folder', parent_id: parentId || null });
      this.setFrom(result);
      // Inside a folded folder the new row would not be drawn, and its name
      // box with it.
      if (parentId) this.expand(parentId);
      this.startRename(`f${result.id}`, 'New folder');
    } catch (error) { app.fail(error); }
  }

  /** Open a folder and every folder above it. */
  private expand(folderId: number) {
    let current = folderId;
    const seen = new Set<number>();
    while (current && !seen.has(current)) {
      seen.add(current);
      const f = this.folders.find(x => x.id === current);
      if (!f) break;
      if (f.collapsed) this.toggleFolder(f);
      current = f.parent_id || 0;
    }
  }

  async deleteFolder(f: LibFolder) {
    const n = this.countIn(f.id);
    if (!confirm(`Remove the folder “${f.name}”${n ? ` and the ${n} file${n === 1 ? '' : 's'} in it` : ''} from the Library?\n\nNothing on disk is touched.`)) return;
    try {
      this.setFrom(await DELETE<Shelf>(`/api/library/folders/${f.id}`));
    } catch (error) { app.fail(error); return; }
    if (this.doc && !this.docs.some(d => d.id === this.doc!.id)) await this.leaveDoc();
  }

  /* ── renaming in place ────────────────────────────────────────────────── */
  startRename(key: string, name: string) {
    app.closeMenu();
    this.renaming = key;
    this.renameText = name;
  }

  cancelRename() { this.renaming = ''; }

  /** Save the name being typed. Called by Enter and by the box losing focus;
   *  whichever comes second finds `renaming` already cleared and does
   *  nothing - so does a blur after Esc. */
  async finishRename(key: string) {
    if (this.renaming !== key) return;
    const name = (this.renameText || '').trim();
    this.renaming = '';
    const kind = key === 'head' ? 'd' : key[0];
    const id = key === 'head' ? this.doc?.id : Number(key.slice(1));
    if (!id) return;
    const old = kind === 'f' ? this.folders.find(f => f.id === id)?.name : (this.docs.find(d => d.id === id)?.name ?? this.doc?.name);
    if (!name || name === old) return;
    try {
      if (kind === 'f') await PATCH(`/api/library/folders/${id}`, { name });
      else await PATCH(`/api/library/docs/${id}`, { name });
    } catch (error) { app.fail(error); return; }
    if (kind === 'd' && this.doc?.id === id) this.doc = { ...this.doc, name };
    // A folder's new name is part of the open file's trail.
    if (kind === 'f' && this.doc && this.folderInside(this.doc.folder_id, id)) await this.refreshTrail();
    await this.load();
  }

  /** The open file's place on the shelf changed: its folder, or a name above it. */
  private async refreshTrail() {
    const id = this.doc?.id;
    if (!id) return;
    const fresh = await GET<LibDoc>(`/api/library/docs/${id}`).catch(() => null);
    if (fresh && this.doc?.id === id) this.doc = { ...this.doc, folder_id: fresh.folder_id, trail: fresh.trail };
  }

  /* ── dragging on the shelf ────────────────────────────────────────────── */
  dragStart(event: DragEvent, row: LibRow) {
    event.dataTransfer?.setData('text/sijil-lib', row.key);
    if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
  }

  /** Drop a file or a folder onto a folder - or onto the heading, for the top. */
  async drop(event: DragEvent, folderId: number) {
    this.dropTarget = 0;
    const key = event.dataTransfer?.getData('text/sijil-lib');
    if (!key) return;
    const id = Number(key.slice(1));
    try {
      if (key[0] === 'd') {
        await PATCH(`/api/library/docs/${id}`, { folder_id: folderId || null });
      } else if (id !== folderId) {
        // The server refuses a folder dropped inside itself, in words.
        await PATCH(`/api/library/folders/${id}`, { parent_id: folderId || null });
      }
      await this.load();
      if (folderId) this.expand(folderId);
      await this.refreshTrail();
    } catch (error) { app.fail(error); }
  }

  /* ── find in this file ────────────────────────────────────────────────── */
  async find(q: string) {
    this.q = q;
    this.pos = -1;
    await this.afterRender(true);
  }

  /** The sections were drawn again: count the marks, and with `jump`, go to
   *  the first. */
  async afterRender(jump = false) {
    await tick();
    this.refreshHits();
    if (jump && this.marks.length) this.goto(0);
  }

  /** The marks being stepped through are read back out of the page: what
   *  was drawn is what can be stepped to. */
  refreshHits() {
    const root = this.bodyEl;
    this.marks = root && this.q.trim()
      ? Array.from(root.querySelectorAll<HTMLElement>('mark.hit')).filter(el => el.getClientRects().length)
      : [];
    this.count = this.marks.length;
    if (this.pos >= this.marks.length) this.pos = -1;
    this.paint();
  }

  private paint() {
    for (const el of this.marks) el.classList.remove('is-current');
    this.marks[this.pos]?.classList.add('is-current');
  }

  step(delta: number) {
    this.refreshHits();
    if (!this.marks.length) return;
    const next = this.pos + delta;
    if (next >= this.marks.length) this.goto(0);
    else this.goto(next < 0 ? this.marks.length - 1 : next);
  }

  private goto(i: number) {
    this.pos = i;
    this.paint();
    this.marks[i]?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }
}

export const library = new Library();
