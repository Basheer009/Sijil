/* Sessions - the tab v2 called Responses and v3 History, until 3.16: what it
 * lists is Claude Code's sessions, a card to a turn. The key stays
 * `responses` (`last_tab`, `tab_by_place` and `project_tab` hold it) and the
 * kind stays `response`. */

import { registerKind, registerSheet, registerSlot, registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Feed from './Feed.svelte';
import Peek from './Peek.svelte';
import Tagger from './Tagger.svelte';
import Selpop from './Selpop.svelte';
import { history, type Response } from './store.svelte';

registerTab({
  key: 'responses', order: 10, icon: 'responses', label: 'Sessions',
  hint: 'Your Claude Code sessions: what you asked and what Claude answered',
  // A response belongs to the project whose session wrote it: General has none.
  visible: pid => pid !== 0,
  count: () => app.overview.summary.responses,
  component: Feed,
  // Back on the tab, or new turns from a sync: the same place in the feed
  // (3.9), not its top.
  load: () => history.enter(),
  leave: () => history.remember(),
  reset: () => history.reset(),
  placeholder: () => `Search sessions in ${app.project?.name || ''}…`,
  onSearch: () => history.reload(!!app.q.trim() && !!app.settings.search_expand),
  // Enter walks the hits; Shift+Enter walks back.
  onSearchEnter: e => history.gotoHit(e.shiftKey ? -1 : 1),
  hits: () => (history.searching && !history.commandsOnly ? { pos: history.pos, count: history.count } : null),
  widthControl: true,
  onKey: (e) => {
    const ctrl = e.ctrlKey || e.metaKey;
    if (e.key === 'Escape') {
      if (!history.selected.size) return false;
      history.clearSelection();
      return true;
    }
    // F3 and Ctrl+G step through the hits from anywhere, the search box
    // included; Shift steps back.
    if (e.key === 'F3' || (ctrl && e.key.toLowerCase() === 'g')) {
      history.gotoHit(e.shiftKey ? -1 : 1);
      return true;
    }
    return false;
  },
});

registerKind({ kind: 'response', reveal: (item, q = '') => history.reveal(item, q) });
registerSheet({ kind: 'peek', component: Peek });
registerSheet({ kind: 'tagger', component: Tagger });
registerSlot('overlay', Selpop);

app.provide('peekResponse', (id: number) => history.openPeek(id));
app.provide('editTags', (response: Response) => app.openSheet('tagger', { response }));
// One Claude session's turns, in its project's History (3.6: the
// Dashboard's open sessions).
app.provide('showSession', async (pid: number, sessionId: string) => {
  await app.go(pid, 'responses');
  if (app.pid === pid) await history.showSession(sessionId);
});

app.settingHooks.push((key) => {
  // A project's own value arrives as `place_overrides`.
  if ((key === 'entries_expanded' || key === 'place_overrides')
      && !!app.setting('entries_expanded') !== history.expandAll) history.setExpandAll(!!app.setting('entries_expanded'));
  // Fewer or more commands hidden (3.6).
  if (key === 'hidden_commands') history.hiddenChanged();
});

// Something made from a response counts on its card and in its peek.
app.capturedHooks.push((_result, from) => history.captured(from.response_id));
