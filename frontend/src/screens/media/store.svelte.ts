/* Media: a place's screenshots and images, and the picture viewer.
 *
 * In by paste (from any tab), by drop, from a file dialog, from the
 * screenshot inbox - or filed by the session sync, linked to the response
 * whose prompt showed it to Claude. Pictures live on disk beside the
 * database, never in SQLite; every address here is a route that serves one. */

import { DELETE, GET, PATCH, POST, qs } from '$lib/api';
import { app } from '$lib/app.svelte';
import { dayKey, dayLabel } from '$lib/render';
import { firstLine, readAsDataUrl, toPng } from '$lib/text';
import { shortPath } from '$lib/format';

export interface MediaItem {
  id: number;
  project_id: number | null;
  sha: string;
  ext: string;
  width: number;
  height: number;
  bytes: number;
  title: string;
  caption: string;
  origin: 'claude' | 'screenshot' | 'file' | 'paste' | string;
  source_path: string;
  pinned: number;
  occurred_at: number;
  created_at: number;
  updated_at: number;
  response_count?: number;
  todo_count?: number;
  /** The prompt that showed it to Claude, when one did - list rows only. */
  prompt?: string;
}

/** One picture as the viewer needs it: where it sits, and what points at it. */
export interface MediaFull extends MediaItem {
  project_name: string;
  project_color: string;
  responses: { id: number; project_id: number; prompt: string; head: string; occurred_at: number; project_name: string }[];
  todos: { id: number; project_id: number | null; text: string; done: number }[];
  notes: { id: number; project_id: number | null; title: string }[];
  path: string;
  missing: boolean;
}

/** A screenshot in the inbox: a file in the screenshot folder, not a row. */
export interface Shot {
  path: string;
  name: string;
  at: number;
  bytes: number;
  filed: { project_id: number; name: string }[];
}

export type MediaView = '' | 'claude' | 'screenshots' | 'pinned';

interface Counts { all: number; claude: number; screenshots: number; pinned: number }

/** The viewer: `ids` is the run it steps through - the grid it was opened
 *  from, or the pictures of one prompt. With `shots` it walks the inbox
 *  instead, which has no rows to load. */
interface ViewerState {
  ids: number[];
  idx: number;
  item: MediaFull | null;
  zoom: boolean;
  shots: Shot[] | null;
}

const EMPTY_COUNTS: Counts = { all: 0, claude: 0, screenshots: 0, pinned: 0 };

/* ── words ─────────────────────────────────────────────────────────────── */
export function mediaTitle(m: Partial<MediaFull> | null | undefined): string {
  if (!m) return '';
  if (m.title) return m.title;
  // Untitled and shown to Claude: what was asked about it says the most.
  const asked = firstLine(m.prompt || m.responses?.[0]?.prompt || '', 80);
  if (asked && !/^\[Image #\d+\]$/.test(asked)) return asked.replace(/\[Image #\d+\]\s*/g, '');
  if (m.origin === 'claude') return 'Shown to Claude';
  if (m.origin === 'screenshot') return 'Screenshot';
  return m.origin === 'paste' ? 'Pasted image' : 'Image';
}

export function mediaOrigin(m: Partial<MediaItem>): string {
  return ({ claude: 'Pasted into a Claude prompt', screenshot: 'From your Screenshots folder',
    file: 'Added from a file', paste: 'Pasted' } as Record<string, string>)[m.origin || ''] || '';
}

/** The line that shows a picture in any note. */
export function mediaMarkdown(m: Partial<MediaFull>): string {
  const alt = (m.title || mediaTitle(m)).replace(/[[\]]/g, '');
  return `![${alt}](media:${m.id})`;
}

export const inboxSrc = (s: Shot) => `/api/media/inbox/file?path=${encodeURIComponent(s.path)}`;

class MediaStore {
  items = $state<MediaItem[]>([]);
  counts = $state<Counts>(EMPTY_COUNTS);
  view = $state<MediaView>('');
  loading = $state(false);
  busy = $state(false);
  inbox = $state<Shot[]>([]);
  inboxFolder = $state('');
  inboxOpen = $state(true);
  inboxAll = $state(false);
  /** A file is being dragged over the tab. */
  drop = $state(false);
  mv = $state<ViewerState>({ ids: [], idx: 0, item: null, zoom: false, shots: null });

  private seq = 0;
  // dragenter and dragleave fire for every child the pointer crosses, so the
  // veil counts them rather than trusting either one.
  private dragDepth = 0;

  /* ── the grid ──────────────────────────────────────────────────────────── */
  async load(withInbox = false) {
    const pid = app.pid;
    const seq = ++this.seq;
    this.loading = true;
    try {
      const data = await GET<{ items: MediaItem[]; counts: Counts }>(
        `/api/media${qs({ project_id: pid, view: this.view, q: app.q.trim() })}`);
      // A slower answer for another place, or an older search, is dropped.
      if (seq !== this.seq || pid !== app.pid) return;
      this.items = data.items;
      this.counts = { ...EMPTY_COUNTS, ...data.counts };
    } catch (error) { app.fail(error); }
    finally { if (seq === this.seq) this.loading = false; }
    if (withInbox) await this.loadInbox();
  }

  reset() {
    this.seq += 1;
    this.items = [];
    this.counts = EMPTY_COUNTS;
    // A view the next place may not have (Pinned hides at zero) would leave
    // the grid empty with no button on screen to undo it.
    this.view = '';
    this.loading = false;
  }

  setView(view: MediaView) {
    this.view = this.view === view ? '' : view;
    return this.load();
  }

  /** By calendar day, newest first; pinned pictures on top. */
  get groups() {
    const groups = new Map<string, { key: string; label: string; hint: string; items: MediaItem[] }>();
    for (const m of this.items) {
      const key = m.pinned ? 'pinned' : dayKey(m.occurred_at);
      if (!groups.has(key)) {
        const d = m.pinned ? { label: 'Pinned', hint: '' } : dayLabel(m.occurred_at);
        groups.set(key, { key, label: d.label, hint: d.hint, items: [] });
      }
      groups.get(key)!.items.push(m);
    }
    return [...groups.values()];
  }

  /** The grid's order as it is drawn - what the viewer's arrows walk. */
  get order() { return this.groups.flatMap(g => g.items.map(m => m.id)); }

  /* ── adding ────────────────────────────────────────────────────────────── */
  /** Pictures from the page - pasted or dropped - into a place. Base64 in
   *  JSON, not multipart: every route stays a plain `def`, with no
   *  python-multipart to bundle. */
  async upload(files: Iterable<File | null>, { reveal = false, pid = app.pid }: { reveal?: boolean; pid?: number } = {}) {
    const list = [...files].filter((f): f is File => !!f && /^image\//.test(f.type));
    if (!list.length) return [];
    this.busy = true;
    const made: (MediaItem & { created: boolean })[] = [];
    try {
      for (const file of list) {
        const data = await readAsDataUrl(file);
        made.push(await POST('/api/media/upload', {
          // A pasted capture is always called image.png: that is no title.
          project_id: pid, data, name: file.name && file.name !== 'image.png' ? file.name : '',
          modified: file.lastModified || 0,
        }));
      }
    } catch (error) { app.fail(error); }
    finally { this.busy = false; }
    if (made.length) await this.afterAdded(made, reveal, pid);
    return made;
  }

  private async afterAdded(made: (MediaItem & { created: boolean })[], reveal: boolean, pid: number) {
    app.refreshCounts();
    const fresh = made.filter(m => m.created).length;
    const what = made.length === 1 ? (fresh ? 'Image added' : 'That image is already here')
      : `${fresh} image${fresh === 1 ? '' : 's'} added`;
    const last = made[made.length - 1];
    if (this.onScreen(pid)) {
      await this.load();
      app.flash(`media-${last.id}`);
      app.say(`${what}.`, 'sage');
    } else if (reveal) {
      app.say(`${what} to ${app.placeName(pid)} · Media.`, 'sage',
        () => app.openItem('media', { ...last, project_id: pid }), 'Open');
    }
  }

  /** This place's Media tab is what the window shows. */
  onScreen(pid = app.pid) { return app.view === 'place' && app.tab === 'media' && pid === app.pid; }

  /** The image on the clipboard, read in Python - the page never asks for
   *  clipboard permission, which WebView2 would ask again every launch. */
  async pasteImage() {
    try {
      const made = await POST('/api/media/clipboard', { project_id: app.pid });
      await this.afterAdded([made], true, app.pid);
    } catch (error) { app.say(String((error as Error).message || error), 'tan'); }
  }

  /** Image files into this place: picked in the window's dialog, or named
   *  (the inbox). */
  async addFiles(paths: string[] | null = null) {
    try {
      const result = await POST('/api/media/import', { project_id: app.pid, ...(paths ? { paths } : {}) });
      if (result.cancelled) return;
      if (result.problems?.length) app.say(result.problems[0], 'amber');
      app.refreshCounts();
      if (app.tab === 'media') await this.load(true);
      if (result.last_id) app.flash(`media-${result.last_id}`);
      if (!result.problems?.length) {
        app.say(result.added ? `${result.added} image${result.added === 1 ? '' : 's'} added.` : 'Already here.', 'sage');
      }
    } catch (error) { app.fail(error); }
  }

  /* Dropping files from Explorer onto the tab. */
  dragEnter(e: DragEvent) {
    if (![...(e.dataTransfer?.types || [])].includes('Files')) return;
    e.preventDefault();
    this.dragDepth += 1;
    this.drop = true;
  }

  dragLeave() {
    this.dragDepth = Math.max(0, this.dragDepth - 1);
    if (!this.dragDepth) this.drop = false;
  }

  async dropped(e: DragEvent) {
    this.dragDepth = 0;
    this.drop = false;
    const files = [...(e.dataTransfer?.files || [])];
    if (!files.length) return;
    // Taken here: the window's own drop handler checks defaultPrevented, and
    // a file nobody takes would navigate WebView2 to it.
    e.preventDefault();
    if (!files.some(f => /^image\//.test(f.type))) { app.say('Only images go in Media.', 'tan'); return; }
    await this.upload(files);
  }

  /* ── the screenshot inbox ─────────────────────────────────────────────── */
  async loadInbox() {
    try {
      const data = await GET<{ folder: string; items: Shot[] }>('/api/media/inbox');
      this.inbox = data.items;
      this.inboxFolder = data.folder;
    } catch { this.inbox = []; }
  }

  /** Filed in this place already - not offered here at all. */
  inboxHere(s: Shot) { return (s.filed || []).some(p => p.project_id === (app.pid || 0)); }

  /** What the inbox shows: screenshots no place has; with "show all", also
   *  the ones filed in another place, each saying where. The server returns
   *  every one with `filed` - deciding here is what lets the toggle work. */
  get inboxShown() {
    return this.inbox.filter(s => !this.inboxHere(s) && (this.inboxAll || !(s.filed || []).length));
  }

  get inboxElsewhere() {
    return this.inbox.filter(s => !this.inboxHere(s) && (s.filed || []).length).length;
  }

  inboxWhere(s: Shot) { return (s.filed || []).map(p => p.name).join(', '); }

  fileInbox(shots: Shot[]) { return this.addFiles(shots.map(s => s.path)); }

  /** Leave one screenshot out of the inbox for good - the file stays. */
  async skipShot(s: Shot, { quiet = false } = {}) {
    try {
      await POST('/api/media/inbox/skip', { path: s.path });
      this.inbox = this.inbox.filter(x => x.path !== s.path);
      if (!quiet) app.say('Skipped - it will not be offered again.', 'tan', () => this.unskip(s));
    } catch (error) { app.fail(error); }
  }

  private async unskip(s: Shot) {
    try {
      const fresh = await GET('/api/settings');
      const low = s.path.toLowerCase();
      await app.setSetting('screenshots_skipped', (fresh.screenshots_skipped || []).filter((p: string) => p.toLowerCase() !== low));
      await this.loadInbox();
    } catch (error) { app.fail(error); }
  }

  /** Hide what is there now; screenshots taken later still show up. */
  async clearInbox() {
    try {
      const before = Number((await GET('/api/settings')).screenshots_cleared_at || 0);
      await POST('/api/media/inbox/clear', {});
      this.inbox = [];
      // Undone by putting the old mark back; the setting hook reads the inbox.
      app.say('Inbox cleared. New screenshots will still show up.', 'tan',
        () => app.setSetting('screenshots_cleared_at', before));
    } catch (error) { app.fail(error); }
  }

  get folderLabel() {
    return app.settings.screenshots_dir || this.inboxFolder || "Windows' own Screenshots folder";
  }

  /** The folder the inbox watches, chosen in the window's folder dialog. */
  async pickFolder() {
    try {
      const r = await POST('/api/pick-folder', {});
      if (!r.path) return;
      await app.setSetting('screenshots_dir', r.path);
      app.say(`The inbox now watches ${shortPath(r.path)}.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  /* ── the viewer ───────────────────────────────────────────────────────── */
  get viewing() { return app.sheet?.kind === 'viewer'; }
  get shot() { return this.mv.shots ? this.mv.shots[this.mv.idx] || null : null; }
  get count() { return this.mv.shots ? this.mv.shots.length : this.mv.ids.length; }

  /** Open the viewer on one picture; the arrows walk `ids`. */
  async open(id: number, ids: number[] | null = null) {
    const grid = this.onScreen() && this.items.some(m => m.id === id) ? this.order : [id];
    const run = ids && ids.length ? ids : grid;
    this.mv = { ids: run, idx: Math.max(0, run.indexOf(id)), item: null, zoom: false, shots: null };
    app.openSheet('viewer');
    await this.loadItem(id);
  }

  /** The inbox in the viewer, to look before filing. */
  openShot(s: Shot) {
    const shots = this.inboxShown;
    this.mv = { ids: [], idx: Math.max(0, shots.findIndex(x => x.path === s.path)), item: null, zoom: false, shots };
    app.openSheet('viewer');
  }

  async loadItem(id: number) {
    try {
      const item = await GET<MediaFull>(`/api/media/${id}`);
      if (this.mv.ids[this.mv.idx] === id) this.mv.item = item;
    } catch (error) {
      app.fail(error);
      this.close();
    }
  }

  step(delta: number) {
    const n = this.count;
    if (n < 2) return;
    this.mv.idx = (this.mv.idx + delta + n) % n;
    this.mv.zoom = false;
    if (!this.mv.shots) this.loadItem(this.mv.ids[this.mv.idx]);
  }

  close() {
    // A title or caption being typed saves when it lets go: let go first,
    // before the panel is gone.
    const active = document.activeElement as HTMLElement | null;
    if (active?.closest?.('.viewer')) active.blur();
    app.closeSheet('viewer');
  }

  /** File the screenshot on screen, or skip it - then on to the next one, so
   *  a run of captures is gone through in one sitting. */
  async decideShot(add: boolean) {
    const s = this.shot;
    if (!s || !this.mv.shots) return;
    if (add) await this.fileInbox([s]); else await this.skipShot(s, { quiet: true });
    const shots = this.mv.shots.filter(x => x.path !== s.path);
    if (!shots.length) { this.close(); return; }
    this.mv = { ...this.mv, shots, idx: Math.min(this.mv.idx, shots.length - 1), zoom: false };
  }

  /* ── one picture ───────────────────────────────────────────────────────── */
  async patch(m: MediaItem, fields: Partial<MediaItem>) {
    try {
      const saved = await PATCH<MediaItem>(`/api/media/${m.id}`, fields);
      // A move into a place that already had it merges the two: the id that
      // comes back is the one that is left.
      if (this.mv.item?.id === m.id) {
        this.mv.item = { ...this.mv.item, ...saved };
        if (saved.id !== m.id) this.mv.ids = this.mv.ids.map(x => (x === m.id ? saved.id : x));
      }
      const moved = 'project_id' in fields && (saved.project_id || 0) !== (app.pid || 0);
      if (this.items.some(x => x.id === m.id)) {
        this.items = moved ? this.items.filter(x => x.id !== m.id)
          : this.items.map(x => (x.id === m.id ? { ...x, ...fields } : x));
      }
      if ('pinned' in fields && this.onScreen()) this.load();     // into or out of the Pinned group and count
      if ('project_id' in fields) {
        // The panel names the place it belongs to: read it again.
        if (this.viewing && this.mv.item?.id === saved.id) this.loadItem(saved.id);
        app.refreshCounts();
        const to = saved.project_id || 0;
        app.say(`Moved to ${app.placeName(to)}.`, 'sage',
          to !== app.pid ? () => this.goTo(saved.id, to) : null, 'Go there');
      }
      return saved;
    } catch (error) { app.fail(error); return null; }
  }

  /** Its place's Media tab, with the viewer on it - or that place's window. */
  async goTo(id: number, pid: number) {
    if (app.elsewhere(pid)) return app.openWindow(pid, { open: `media:${id}:${pid}` });
    this.close();
    await app.go(pid, 'media');
    await this.open(id);
  }

  saveText(field: 'title' | 'caption', value: string) {
    const m = this.mv.item;
    if (!m || (m[field] || '') === value.trim()) return;
    this.patch(m, { [field]: value });
  }

  togglePin(m: MediaItem) { return this.patch(m, { pinned: m.pinned ? 0 : 1 }); }

  move(m: MediaItem, pid: number) {
    if ((m.project_id || 0) === pid) return;
    return this.patch(m, { project_id: pid });
  }

  async remove(m: MediaItem | null) {
    if (!m) return;
    if (!confirm('Delete this image from Sijil? The original file, if there is one, stays where it is.')) return;
    try {
      await DELETE(`/api/media/${m.id}`);
      this.items = this.items.filter(x => x.id !== m.id);
      if (this.viewing && this.mv.item?.id === m.id) {
        const ids = this.mv.ids.filter(x => x !== m.id);
        if (!ids.length) this.close();
        else {
          this.mv.ids = ids;
          this.mv.idx = Math.min(this.mv.idx, ids.length - 1);
          await this.loadItem(ids[this.mv.idx]);
        }
      }
      app.refreshCounts();
      if (app.tab === 'responses' && app.view === 'place') app.tabDef?.load();   // its prompt's thumbnails
      if (this.onScreen()) this.load(true);   // the view counts, and the inbox it may rejoin
      app.say('Image deleted.', 'sage');
    } catch (error) { app.fail(error); }
  }

  /** The picture itself onto the clipboard, as PNG - ready to paste into
   *  Claude Code, a chat, or a document. */
  async copyImage(m: { id: number } | null) {
    if (!m) return;
    try {
      const blob = await (await fetch(`/api/media/${m.id}/file`)).blob();
      const png = blob.type === 'image/png' ? blob : await toPng(blob);
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': png as Blob })]);
      app.say('Image copied.', 'sage');
    } catch { app.say('Could not put the image on the clipboard.', 'rose'); }
  }

  copyMarkdown(m: Partial<MediaFull> | null) {
    if (!m) return;
    return app.copyText(mediaMarkdown(m), 'Copied - paste it into a note to show the image there.');
  }

  /** The path of the picture's file - to give to Claude Code, or anything
   *  that takes a path. The server writes the clipboard, which also serves
   *  the window's own right-click menu (`window.sijilCopyPath`, by `src`). */
  async copyPath(m: { id: number } | null, src = '') {
    try {
      const r = await POST('/api/media/copy-path', m ? { id: m.id } : { src });
      if (!r.copied) await app.copyText(r.path, 'Path copied - Claude can read the file at it.');
      else app.say('Path copied - Claude can read the file at it.', 'sage');
    } catch (error) { app.fail(error); }
  }

  async showFile(m: { id: number }) {
    try {
      const r = await POST('/api/media/copy-path', { id: m.id, dry: true });
      app.reveal(r.path);
    } catch (error) { app.fail(error); }
  }

  openFile(m: { id: number } | null) {
    if (m) POST(`/api/media/${m.id}/open`, {}).catch(error => app.fail(error));
  }

  /** A todo about this picture, linked to it. */
  async todoFrom(m: Partial<MediaFull> | null) {
    if (!m?.id) return;
    const named = mediaTitle(m);
    const text = m.caption?.trim()
      || (/^(Shown to Claude|Screenshot|Image|Pasted image)$/.test(named) ? 'Look at this screenshot' : `Look at: ${named}`);
    try {
      const todo = await POST('/api/todos', { text, project_id: m.project_id || 0, links: [{ kind: 'media', id: m.id }] });
      if (this.viewing && this.mv.item?.id === m.id) await this.loadItem(m.id);
      this.items = this.items.map(x => (x.id === m.id ? { ...x, todo_count: (x.todo_count || 0) + 1 } : x));
      app.refreshCounts();
      app.say('Todo added.', 'sage', () => { this.close(); app.openItem('todo', todo); }, 'Open');
    } catch (error) { app.fail(error); }
  }

  /** A note that shows this picture, in the picture's own place. */
  async noteFrom(m: Partial<MediaFull> | null) {
    if (!m?.id) return;
    try {
      const note = await POST('/api/notes', {
        project_id: m.project_id || 0, title: m.title || '',
        body: `${mediaMarkdown(m)}\n\n${m.caption || ''}`,
      });
      this.close();
      app.refreshCounts();
      await app.openItem('note', note);
    } catch (error) { app.fail(error); }
  }
}

export const media = new MediaStore();
