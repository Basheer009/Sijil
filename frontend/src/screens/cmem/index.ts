/* The claude-mem tab: registers itself with the shell. See CONTRIBUTING.md.
 *
 * Only while claude-mem's database exists, and never in General: claude-mem files by the folder
 * Claude ran in, and General has none. */

import { registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Cmem from './Cmem.svelte';
import { cmem } from './store.svelte';

registerTab({
  key: 'cmem', order: 70, icon: 'brain', label: 'claude-mem',
  hint: "What claude-mem's observer noted in this project's sessions - read from its own database",
  visible: pid => pid !== 0 && app.claudeMemAvailable,
  count: () => cmem.count,
  component: Cmem,
  load: () => cmem.load(),
  reset: () => cmem.reset(),
  placeholder: () => 'Search what claude-mem noted…',
  onSearch: () => cmem.load(),
  widthControl: true,
});
