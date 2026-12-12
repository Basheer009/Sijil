/* The Dashboard: a read-only page over every project, General or one. A view
 * of its own with its own head (`bare`). See CONTRIBUTING.md. */

import { registerView } from '$lib/registry';
import { app } from '$lib/app.svelte';
import DashboardView from './DashboardView.svelte';
import { dashboard } from './store.svelte';

registerView({ key: 'dashboard', bare: true, component: DashboardView });

// `place`: 'all', a project id, 0 for General, or null for the one shown last.
app.provide('openDashboard', (place: string | number | null = null) => dashboard.open(place));

// A sync that filed something while the page is up: the numbers follow.
app.syncHooks.push((result: any) => {
  if (app.view === 'dashboard' && !dashboard.loading && (result.created || result.updated || result.images)) {
    dashboard.load({ quiet: true });
  }
});
