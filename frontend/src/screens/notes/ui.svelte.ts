/* What the note's bar, its menus and its keys share: the editor, its find
 * bar, its status line, and one way to run any tool. */

import { app } from '$lib/app.svelte';
import { firstLine } from '$lib/text';
import { FindController } from '../../editor/find-controller.svelte';
import type Editor from '../../editor/Editor.svelte';
import { notes, editorFocus } from './store.svelte';

class NoteUI {
  /** The editor component - a plain field, never reactive state. */
  editor: Editor | null = null;
  status = $state({ line: 1, col: 1, sel: 0, lines: 0 });
  find = new FindController(() => this.editor?.getView(), text => app.say(text, 'sage'));

  focusEditor(atEnd = false) { this.editor?.focus(atEnd); }

  /** Into the editor: E, a double-click, the Edit button. */
  edit() {
    if (!notes.current) return;
    notes.mode = 'edit';
    editorFocus.request();
  }

  /** Back to reading a Markdown note - Esc, or Read. */
  async read() {
    if (!notes.current || notes.current.plain) return;
    this.find.open = false;
    await notes.flush();
    notes.mode = 'read';
  }

  /** The related list: open the menu at once, fill it when the index
   *  answers - the button's box is only there while the click is. */
  async showRelated(e: MouseEvent, id: number) {
    app.openMenu('note-related', e, null);
    try {
      const data = await app.act('related', { note_id: id });
      if (app.menu?.id === 'note-related') app.menu = { ...app.menu, item: data };
    } catch (error) { app.closeMenu(); app.fail(error); }
  }

  /** A title from Claude, put in the title box where it can still change. */
  async suggestTitle() {
    const n = notes.current;
    if (!n) return;
    await notes.flush();
    app.say('Asking Claude for a title…', 'tan');
    const title = await app.act('aiTitle', n.id);
    if (!title || notes.current?.id !== n.id) return;
    notes.current.title = title;
    notes.queue();
    app.say(`Titled “${title}”.`, 'sage');
  }

  zoom(delta: number) {
    const size = delta ? Math.max(10, Math.min(24, (app.setting('scratch_font_size') || 13) + delta)) : 13;
    app.setHere('scratch_font_size', size);
  }

  /** Save now: saving is automatic, so Ctrl+S saves now and says so. */
  async saveNow() {
    if (!notes.current) return;
    notes.saving = 'editing';
    await notes.flush();
    app.say('Saved.', 'sage');
  }

  run(key: string) {
    const n = notes.current;
    if (!n) return;
    switch (key) {
      case 'find': return this.find.open ? this.find.close() : this.find.show(false);
      case 'replace': return this.find.show(true);
      case 'wrap': return app.toggleHere('note_wrap');
      case 'numbers': return app.toggleHere('note_line_numbers');
      case 'format': return notes.setFormat(!!n.plain);
      case 'pin': return notes.togglePin();
      case 'copy': return app.copyText(notes.text(), 'Note copied.');
      case 'todo': return app.sendTo('todo', { text: notes.label({ ...n, body: notes.text() }), note_id: n.id, project_id: n.project_id || 0 });
      case 'link': return app.act('linkTodo', { note_id: n.id, project_id: n.project_id || 0,
        text: firstLine(notes.text()) || notes.label(n), onLinked: () => notes.refreshLinks(n.id) });
      case 'export': return notes.exportOne();
      case 'archive': return notes.archive();
      case 'delete': return notes.remove();
      default: return undefined;
    }
  }

  /** Whether a tool is "on" - drawn lit on the bar. */
  on(key: string): boolean {
    const n = notes.current;
    if (key === 'find') return this.find.open;
    if (key === 'wrap') return !!app.setting('note_wrap');
    if (key === 'numbers') return !!app.setting('note_line_numbers');
    if (key === 'pin') return !!n?.pinned;
    if (key === 'archive') return !!n?.archived;
    if (key === 'format') return !!n && !n.plain;
    return false;
  }
}

export const noteUI = new NoteUI();
