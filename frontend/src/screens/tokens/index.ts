/* Token use (3.20) is drawn by Home and by a project's first tab, both of
 * which import it. Here: the way in for other screens, and following a sync. */

import { app } from '$lib/app.svelte';
import { tokens } from './store.svelte';

/** Every project's (`all`), or one project's. */
app.provide('openTokens', (place: number | 'all' = 'all') => {
  if (place === 'all') return app.act('openHome', 'tokens');
  tokens.inProject = true;
  return app.go(place, 'dash');
});

app.syncHooks.push((result: any) => {
  const showing = tokens.data && !tokens.loading
    && ((app.view === 'place' && app.tab === 'dash' && tokens.inProject) || (app.view === 'home' && tokens.all));
  if (showing && (result.created || result.updated)) tokens.load({ quiet: true });
});
