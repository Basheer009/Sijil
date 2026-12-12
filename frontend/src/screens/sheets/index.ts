/* The sheets screen: the command palette, Search Everywhere, the capture
 * sheet, What's new and the mover - the modals that belong to no one tab -
 * and the export. Registers itself with the shell; see CONTRIBUTING.md. */

import { registerSheet } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Palette from './Palette.svelte';
import Everywhere from './Everywhere.svelte';
import Capture from './Capture.svelte';
import News from './News.svelte';
import Move from './Move.svelte';
import Export from './Export.svelte';

registerSheet({ kind: 'palette', component: Palette });
registerSheet({ kind: 'everywhere', component: Everywhere });
registerSheet({ kind: 'capture', component: Capture });
registerSheet({ kind: 'news', component: News });
registerSheet({ kind: 'move', component: Move });
registerSheet({ kind: 'export', component: Export });

app.provide('move', (item: any, kind: 'response' | 'note' | 'todo' = 'response') => app.openSheet('move', { item, kind }));

/** A project - or General - as a folder of files: the sheet says what goes
 *  in (3.9). The server writes them: the webview has no download manager,
 *  so it asks the window for a folder. */
app.provide('exportHere', () => app.openSheet('export', { pid: app.view === 'library' ? 0 : app.pid }));
