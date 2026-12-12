/* The Notes tab: registers itself with the shell. See CONTRIBUTING.md. */

import { registerKind, registerSheet, registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Notes from './Notes.svelte';
import ToolbarSheet from './ToolbarSheet.svelte';
import { notes, editorFocus } from './store.svelte';
import { noteUI } from './ui.svelte';

function onKey(e: KeyboardEvent, typing: boolean): boolean {
  const key = e.key.toLowerCase();
  const ctrl = e.ctrlKey || e.metaKey;
  const editing = notes.editing;

  if (e.key === 'Escape') {
    if (noteUI.find.escape()) return true;
    if (notes.selected.size) { notes.selected.clear(); return true; }
    if (notes.current && !notes.current.plain && notes.mode === 'edit') { noteUI.read(); (document.activeElement as HTMLElement)?.blur?.(); return true; }
    if ((document.activeElement as HTMLElement)?.closest?.('.cm-editor')) { notes.flush(); (document.activeElement as HTMLElement).blur(); return true; }
    return false;
  }
  // The editor's keys, from inside it or anywhere on the tab.
  if (editing) {
    if (ctrl && key === 'f' && !e.shiftKey) { noteUI.find.show(false); return true; }
    if (ctrl && key === 'h') { noteUI.find.show(true); return true; }
    if (noteUI.find.open && (e.key === 'F3' || (ctrl && key === 'g' && e.shiftKey))) { noteUI.find.step(e.shiftKey ? -1 : 1); return true; }
    if (ctrl && key === 'g') { noteUI.find.showGoto(); return true; }
    if (e.altKey && key === 'z') { app.toggleHere('note_wrap'); return true; }
    if (ctrl && (e.key === '=' || e.key === '+')) { noteUI.zoom(1); return true; }
    if (ctrl && e.key === '-') { noteUI.zoom(-1); return true; }
    if (ctrl && e.key === '0') { noteUI.zoom(0); return true; }
  }
  if (ctrl && key === 's' && notes.current) {
    if (e.shiftKey) notes.exportOne(); else noteUI.saveNow();
    return true;
  }
  if (typing || ctrl || e.altKey) return false;
  if ((e.target as HTMLElement)?.closest?.('.cm-editor')) return false;
  // The arrows walk the list; Enter folds a folder the keys are on.
  if (e.key.startsWith('Arrow') || (e.key === 'Enter' && notes.at.startsWith('d:'))) { notes.step(e.key); return true; }
  if (key === 'e' && notes.current) { noteUI.edit(); return true; }
  return false;
}

// A Claude Code session wrote a note here (3.11): the list follows.
app.changedHooks.push(c => {
  if (c.kind === 'note' && app.view === 'place' && app.tab === 'notes' && (app.pid || 0) === (c.project_id || 0)) notes.load();
});

registerTab({
  key: 'notes',
  order: 30,
  icon: 'note',
  label: 'Notes',
  hint: 'Your notes - text or Markdown, in folders',
  count: () => app.overview.summary.notes,
  component: Notes,
  load: () => notes.load(),
  reset: () => notes.reset(),
  leave: () => notes.flush(),
  placeholder: () => `Search notes in ${app.pid ? app.project?.name || '' : 'General'}…`,
  onSearch: () => notes.load(),
  onKey,
  newItem: () => notes.create(),
  widthControl: true,
});

registerKind({
  kind: 'note',
  async reveal(item, q = '') {
    await app.go(item.project_id || 0, 'notes');
    if (item.archived && notes.view !== 'archived') { notes.view = 'archived'; notes.current = null; await notes.load(); }
    if (q) { app.q = q; await notes.load(); }
    await notes.open({ id: item.id });
  },
});

registerSheet({ kind: 'note-toolbar', component: ToolbarSheet });

app.provide('newNote', (body = '', folderId: number | null = null, format: 'text' | 'markdown' | '' = '') => notes.create(body, folderId, format));
app.provide('customizeNoteToolbar', () => app.openSheet('note-toolbar'));
// After a capture (or anything that opened a note to write in it): the
// cursor goes in its text.
app.provide('focusNoteEditor', () => { notes.mode = 'edit'; editorFocus.request(); });
// A setting changed in another window or in Settings: the open editor
// re-reads wrap, numbers and size from `app.setting`, so nothing to do here
// but keep a Markdown note's mode sensible if its format changed elsewhere.
app.settingHooks.push(key => { if (key === 'note_format') { /* applies to new notes only */ } });
