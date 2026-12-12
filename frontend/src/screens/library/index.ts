/* The Library: imported text files and folders, read in a view of their own
 * and listed in the rail. It belongs to no place, so a Library file never
 * opens in a project's window. See CONTRIBUTING.md. */

import { registerKind, registerSlot, registerView } from '$lib/registry';
import { app } from '$lib/app.svelte';
import LibraryRail from './LibraryRail.svelte';
import LibraryHeader from './LibraryHeader.svelte';
import LibraryBar from './LibraryBar.svelte';
import LibraryView from './LibraryView.svelte';
import { library } from './store.svelte';

registerSlot('rail-library', LibraryRail);

registerView({
  key: 'library',
  component: LibraryView,
  header: LibraryHeader,
  bar: LibraryBar,
  widthControl: true,
  placeholder: () => 'Find in this file…',
  onSearch: q => library.find(q),
  // Enter walks the marks; Shift+Enter walks back.
  onSearchEnter: e => library.step(e.shiftKey ? -1 : 1),
  hits: () => (library.count ? { pos: library.pos, count: library.count } : null),
  // F3 steps from anywhere, the box included: it is pressed from inside it
  // as often as from outside.
  onKey: e => {
    if (e.key !== 'F3' || !library.q.trim()) return false;
    library.step(e.shiftKey ? -1 : 1);
    return true;
  },
});

registerKind({
  kind: 'library',
  placeOf: () => null,
  reveal: (item, q) => library.reveal(item.id, q || ''),
});

app.provide('openLibDoc', (id: number) => library.open(id));
// Files or a folder into the Library - into a folder of it, or the top.
app.provide('importLibrary', (kind: 'files' | 'folder', folderId = 0) => library.importInto(kind, folderId));
app.bootHooks.push(data => library.setFrom(data.library));
// Switched off in Settings (3.8) while a Library file is open: back to the place.
app.settingHooks.push((key, value) => {
  if (key === 'show_library' && !value && app.view === 'library') app.go(app.pid);
});
