/* The keyboard, window-wide. The order is the design:
 *
 * 1. Esc closes the topmost thing: a right-click menu, the menu, the sheet,
 *    then whatever the tab has open (its find bar, an edit, a selection).
 * 2. Keys that work from anywhere, even from inside a box: Ctrl+K, Ctrl+B,
 *    Ctrl+D, Ctrl+Shift+F, Ctrl+Tab, Ctrl+Shift+N.
 * 3. With a sheet open, the sheet has the keys.
 * 4. The tab (or view) on screen: its editor's Ctrl+F, Ctrl+S, the arrows...
 * 5. Ctrl+F (the header box), F3, then single letters - never while typing.
 *
 * WebView2 has no find bar of its own, so Ctrl+F is ours to take. */

import { app } from '$lib/app.svelte';
import { sheets, views } from '$lib/registry';
import { inEditorEl, isTextBox, isTyping } from '$lib/dom';
import { rightClick } from './rightclick.svelte';

function screenKey(e: KeyboardEvent, typing: boolean): boolean {
  const def = app.view === 'place' ? app.tabDef : views.get(app.view);
  return !!def?.onKey?.(e, typing);
}

export function onKey(e: KeyboardEvent) {
  const typing = isTyping(e);
  const key = e.key.toLowerCase();
  const ctrl = e.ctrlKey || e.metaKey;
  // An editor that took the key (Tab, Ctrl+D, Alt+Up) has handled it.
  if (e.defaultPrevented && e.key !== 'Escape') return;

  if (e.key === 'Escape') {
    if (rightClick.edit) { e.preventDefault(); rightClick.pickEdit(null); return; }
    if (rightClick.img) { rightClick.img = null; return; }
    if (app.menu) { app.closeMenu(); return; }
    if (app.sheet) {
      const def = sheets.get(app.sheet.kind);
      if (def?.onEscape?.()) return;
      app.closeSheet();
      return;
    }
    if (window.getSelection()?.toString() && !typing && !inEditorEl(e)) {
      window.getSelection()?.removeAllRanges();
    }
    screenKey(e, typing);
    return;
  }

  if (ctrl && key === 'k' && !e.shiftKey) { e.preventDefault(); app.openSheet('palette'); return; }
  if (ctrl && key === 'b' && !e.shiftKey) { e.preventDefault(); app.toggleSetting('rail_collapsed'); return; }
  // Ctrl+D is every project's dashboard - but not in the editor, where it
  // duplicates a line.
  if (ctrl && key === 'd' && !e.shiftKey && !typing && !inEditorEl(e)) {
    e.preventDefault(); if (!app.anyModal) app.act('openDashboard', 'all'); return;
  }
  if (ctrl && e.shiftKey && key === 'f') {
    e.preventDefault();
    if (app.sheet?.kind !== 'everywhere') app.openSheet('everywhere');
    return;
  }
  if (e.ctrlKey && e.key === 'Tab') {
    e.preventDefault();
    if (!app.anyModal) app.cycleTab(e.shiftKey ? -1 : 1);
    return;
  }
  if (ctrl && e.shiftKey && key === 'n' && !app.anyModal) {
    e.preventDefault();
    if (app.focused) app.openWindow(null);
    else if (app.view === 'place') app.openWindow(app.pid);
    return;
  }

  // Ctrl+A outside a text box or an editor selected the whole window - rail,
  // tabs and all, and from a sheet (3.16) everything behind it too - which is
  // never what is wanted.
  if (ctrl && key === 'a' && !isTextBox(e.target) && !inEditorEl(e)) { e.preventDefault(); return; }

  if (app.anyModal) return;

  if (screenKey(e, typing)) { e.preventDefault(); return; }

  if (ctrl && key === 'f' && !e.shiftKey) { e.preventDefault(); app.focusSearch(); return; }
  if (typing || e.ctrlKey || e.altKey || e.metaKey) return;
  if (inEditorEl(e) && !(e.target as HTMLElement).closest('.cm-readonly')) return;

  if (e.key === '/') { e.preventDefault(); app.focusSearch(); }
  else if (key === 'n') {
    e.preventDefault();
    const def = app.view === 'place' ? app.tabDef : null;
    if (def?.newItem) def.newItem(); else app.act('newNote');
  }
  else if (key === 'r') { e.preventDefault(); app.refreshHere(); }
  else if (key === 'm') { e.preventDefault(); app.act('openMemory'); }
  else if (key === 'd') { e.preventDefault(); app.act('openDashboard', app.focused || app.view === 'place' ? app.pid : null); }
  else if (/^[1-9]$/.test(e.key)) {
    const tab = app.tabs[Number(e.key) - 1];
    if (tab) { e.preventDefault(); app.setTab(tab.key); }
  }
}
