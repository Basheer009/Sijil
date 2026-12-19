/* The Docs tab and the Docs & memory sheet: registers itself with the shell.
 * See CONTRIBUTING.md.
 *
 * Docs and Memory are one tab since 2.3, key `docs`. In a project it holds
 * two lists - the project's own markdown and Claude's memory of it - behind
 * a switch; in General only the memory side, so there the tab is "Memory". */

import { registerKind, registerSheet, registerTab, registerTool } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Docs from './Docs.svelte';
import MemorySheet from './MemorySheet.svelte';
import { docs } from './files.svelte';
import { mem } from './memory.svelte';
import type { DocFile, Side } from './types';

registerTab({
  key: 'docs', order: 20,
  icon: () => (app.pid ? 'book' : 'brain'),
  label: () => (app.pid ? 'Docs' : 'Memory'),
  hint: () => (app.pid ? "The project's own markdown, and Claude's memory of it"
    : "Claude's global memory: ~/.claude/CLAUDE.md and the shared memory folder"),
  count: () => docs.count,
  component: Docs,
  load: () => docs.load(),
  reset: pid => docs.reset(pid),
  placeholder: () => (app.pid ? 'Search docs and memory…' : "Search Claude's memory…"),
  onSearch: () => docs.loadFiles(),
  onSearchEnter: e => docs.step(e.shiftKey ? -1 : 1),
  hits: () => docs.hits,
  widthControl: true,
  onKey: (e, typing) => {
    // F3 / Ctrl+G walk the search's marks, from the box or from anywhere.
    if (e.key === 'F3' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'g')) {
      if (!app.searching) return false;
      docs.step(e.shiftKey ? -1 : 1);
      return true;
    }
    if (typing || e.ctrlKey || e.altKey || e.metaKey) return false;
    // The arrows walk the tree; Enter folds the folder they are on.
    if (e.key.startsWith('Arrow') || e.key === 'Enter') return docs.navKey(e.key);
    return false;
  },
});

/* A project doc or a memory file found by a search elsewhere: the Docs &
 * memory sheet, searching for the same words, with the file open. The sheet
 * spans every project, so it opens in whichever window asked. */
registerKind({ kind: 'file', placeOf: () => null, reveal: (item, q) => mem.reveal(item as DocFile, q || '') });

registerSheet({ kind: 'memory', component: MemorySheet });

app.provide('openMemory', () => mem.open());
registerTool({
  key: 'docs', order: 20, icon: 'book', label: 'Docs & memory of every project', keys: 'M',
  blurb: 'Every markdown file and everything Claude remembers, in one list to search and read.', run: () => mem.open(),
});
app.provide('setDocsSide', (side: Side) => docs.setKind(side === 'memory' ? 'memory' : 'docs'));
