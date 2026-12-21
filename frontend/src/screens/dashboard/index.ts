/* A project's numbers and charts (3.18): its first tab, an icon with no
 * word - the Dashboard's place picker went, and General, which is no
 * project, has none. Every project's charts are Home's Activity. */

import { registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import DashboardView from './DashboardView.svelte';
import { dashboard } from './store.svelte';

registerTab({
  key: 'dash', order: 5, icon: 'dashboard', label: '', hint: 'This project at a glance  (D)',
  visible: pid => pid !== 0,
  noSearch: true,
  component: DashboardView,
  load: () => dashboard.show(app.pid),
});

// A sync that filed something while the numbers are up: they follow.
app.syncHooks.push((result: any) => {
  const showing = (app.view === 'place' && app.tab === 'dash') || (app.view === 'home' && dashboard.all);
  if (showing && !dashboard.loading && (result.created || result.updated || result.images)) {
    dashboard.load({ quiet: true });
  }
});
