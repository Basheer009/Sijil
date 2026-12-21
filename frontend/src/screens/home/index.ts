/* Home (3.18): see store.svelte.ts. A view of its own, at the top of the
 * sidebar; `D` opens it, or a project's own numbers in a project. */

import { registerView } from '$lib/registry';
import { app } from '$lib/app.svelte';
import HomeView from './HomeView.svelte';
import { home, type HomeMode } from './store.svelte';

registerView({ key: 'home', bare: true, component: HomeView });

app.provide('openHome', (mode: HomeMode | null = null) => home.open(mode));
// The old name, still asked by `?tab=dashboard` and older callers: a project
// means its own first tab, anything else Home's Activity.
app.provide('openDashboard', (place: string | number | null = null) => {
  const pid = Number(place);
  if (place !== null && place !== 'all' && pid) return app.go(pid, 'dash');
  return home.open('activity');
});

// A sync that filed something: where to pick up, and the todos, again.
app.syncHooks.push((result: any) => {
  if (app.view === 'home' && home.mode === 'home' && (result.created || result.updated)) home.load({ quiet: true });
});

