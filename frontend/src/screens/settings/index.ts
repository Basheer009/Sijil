/* Settings, projects, backups and Claude sessions: the sheets that look after
 * the notebook itself rather than anything in it. See CONTRIBUTING.md. */

import { registerSheet, registerSlot } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Settings from './Settings.svelte';
import ProjectSheet from './ProjectSheet.svelte';
import Backups from './Backups.svelte';
import Sessions from './Sessions.svelte';
import McpLog from './McpLog.svelte';
import ProjectMenu from './ProjectMenu.svelte';
import { sessions } from './survey.svelte';

registerSheet({ kind: 'settings', component: Settings });
registerSheet({ kind: 'project', component: ProjectSheet });
registerSheet({ kind: 'backups', component: Backups });
registerSheet({ kind: 'sessions', component: Sessions });
registerSheet({ kind: 'mcp-log', component: McpLog });

// The rail's right-click on a project.
registerSlot('overlay', ProjectMenu);

/** `'project'` opens on the folders that feed the place on screen; anything
 *  else on every folder. */
/** What Claude Code sessions asked of Sijil through SijilMCP (3.12). */
app.provide('mcpLog', () => app.openSheet('mcp-log'));

app.provide('openSessions', (scope: 'all' | 'project' = 'all') => app.openSheet('sessions', { scope }));

// A sync files what the survey counted as waiting: count again, if anyone is
// looking - otherwise the next opening of the sheet can wait for its own.
app.syncHooks.push(() => {
  if (app.sheet?.kind === 'sessions') sessions.load();
  else sessions.survey = null;
});
