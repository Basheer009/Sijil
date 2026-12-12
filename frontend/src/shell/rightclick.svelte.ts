/* Right-clicks. Every right-click menu in the window is Sijil's own:
 *
 * - On a picture (`/api/media/…` or `/api/pad/…`), the page draws its own
 *   menu: Copy image, Copy path, Look at it, Open, Show in Explorer.
 * - Everywhere else WebView2 raises its menu, `__main__` takes a deferral and
 *   hands the items here (`window.sijilMenu`), and the page draws them. The
 *   chosen id goes back through /api/menu/pick, which runs it. A menu closed
 *   with nothing chosen must say so too, or WebView2 waits forever.
 *
 * A row in a list (a note, a todo) opens its own menu through
 * `app.openContextMenu` and stops the event, so neither of these runs. */

import { EditorView } from '@codemirror/view';
import { undo, redo, undoDepth, redoDepth } from '@codemirror/commands';
import { POST } from '$lib/api';
import { app } from '$lib/app.svelte';
import { toPng } from '$lib/text';

interface EditItem { id: number; kind: 'cmd' | 'sep'; name: string; label: string; keys?: string; enabled: boolean; cm?: 'undo' | 'redo' }

// Where the last right-click was: WebView2's menu arrives a moment after it.
let at: { x: number; y: number; view: EditorView | null } = { x: 0, y: 0, view: null };

class RightClick {
  edit = $state<{ x: number; y: number; items: EditItem[] } | null>(null);
  img = $state<{ x: number; y: number; src: string; id: number; pad: string } | null>(null);

  onContextMenu(event: MouseEvent) {
    const target = event.target as HTMLElement | null;
    const editor = target?.closest?.('.cm-editor') as HTMLElement | null;
    at = { x: event.clientX, y: event.clientY, view: editor ? EditorView.findFromDOM(editor) : null };
    const img = target?.closest?.('img');
    const src = img?.getAttribute('src') || '';
    if (!img || !/\/api\/(media|pad)\//.test(src)) return;
    event.preventDefault();
    const id = Number((src.match(/\/api\/media\/(\d+)\//) || [])[1] || 0);
    const pad = /\/api\/pad\/image/.test(src) ? new URL(src, location.origin).searchParams.get('path') || '' : '';
    this.img = { x: event.clientX, y: event.clientY, src, id, pad };
  }

  openEditMenu(items: EditItem[]) {
    if (!Array.isArray(items) || !items.length) return;
    // The browser's Undo knows nothing of the editor's history: CodeMirror's
    // own undo and redo stand in for it.
    const view = at.view;
    if (view) {
      const readOnly = view.state.readOnly;
      items = items.map(i => (i.name === 'undo' || i.name === 'redo'
        ? { ...i, cm: i.name, enabled: !readOnly && (i.name === 'undo' ? undoDepth(view.state) : redoDepth(view.state)) > 0 }
        : i));
    }
    this.edit = { x: at.x, y: at.y, items };
  }

  pickEdit(item: EditItem | null) {
    if (!this.edit) return;
    this.edit = null;
    POST('/api/menu/pick', { id: item && !item.cm ? item.id : null }).catch(() => {});
    if (item?.cm && at.view) {
      at.view.focus();
      (item.cm === 'undo' ? undo : redo)(at.view);
    }
  }

  async runImg(what: 'copy' | 'path' | 'view' | 'open' | 'reveal') {
    const m = this.img;
    this.img = null;
    if (!m) return;
    try {
      if (what === 'copy') {
        const blob = await (await fetch(m.id ? `/api/media/${m.id}/file` : m.src)).blob();
        const png = blob.type === 'image/png' ? blob : (await toPng(blob)) as Blob;
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);
        app.say('Image copied.', 'sage');
        return;
      }
      const r = await POST('/api/media/copy-path', m.id ? { id: m.id, dry: what !== 'path' } : { src: m.src, pad: m.pad, dry: what !== 'path' });
      if (what === 'path') {
        if (!r.copied) await app.copyText(r.path, 'Path copied.');
        else app.say('Path copied.', 'sage');
      } else if (what === 'reveal') app.reveal(r.path);
      else if (what === 'open' && m.id) await POST(`/api/media/${m.id}/open`, {});
      else if (what === 'view' && m.id) app.act('openMedia', m.id, [m.id]);
    } catch (error) { app.fail(error); }
  }
}

export const rightClick = new RightClick();
app.provide('openEditMenu', (items: EditItem[]) => rightClick.openEditMenu(items));

export const EDIT_ICONS: Record<string, string> = {
  cut: 'scissors', copy: 'copy', paste: 'paste', pasteAndMatchStyle: 'fileText', selectAll: 'select',
  undo: 'undo', redo: 'refresh', copyLinkLocation: 'link', addToDictionary: 'book', copyImage: 'image',
  spellcheck: 'check',
};
