/* The Scratchpad tab: registers itself with the shell. See CONTRIBUTING.md. */

import { registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Pad from './Pad.svelte';
import { pad, padFresh } from './store.svelte';

registerTab({
  key: 'pad',
  order: 60,
  icon: 'sparkle',
  label: 'Scratchpad',
  hint: "Files Claude left in this project's session scratchpads - keep the ones worth keeping",
  visible: pid => pid !== 0,
  count: () => pad.items.filter(padFresh).length || '',
  component: Pad,
  load: () => pad.load(),
  // The count sits on the tab, so a new place reads its scratchpads straight
  // away rather than when the tab is first opened.
  reset: pid => { pad.reset(); if (pid) setTimeout(() => app.tab !== 'pad' && pad.load(), 0); },
  placeholder: () => 'Filter files by name…',
  onSearch: () => { if (!pad.list.some(f => f.path === pad.sel)) pad.open(pad.list[0] || null); },
  widthControl: true,
  // No N here: Claude writes the scratchpad, not the user.
  newItem: () => app.act('newNote'),
  onKey(e, typing) {
    if (typing || e.ctrlKey || e.altKey || e.metaKey) return false;
    // The reader is read-only: the tab's keys still work while it has focus.
    // Enter opens or closes a session or a folder.
    if (e.key.startsWith('Arrow') || (e.key === 'Enter' && (pad.at.startsWith('d:') || pad.file?.kind === 'dir'))) { pad.step(e.key); return true; }
    if (e.key.toLowerCase() === 'k' && pad.file) { pad.keep(); return true; }
    return false;
  },
});
