/* Claude Code's own settings (3.15; sections of Settings since 3.16): what it
 * is set to everywhere and in each project, its MCP servers, plugins, skills
 * and agents, what changed, and the folders it still remembers that are gone.
 * See CONTRIBUTING.md. */

import { registerSettingsPanel } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Panel from './Panel.svelte';
import { conf, type Section } from './store.svelte';

const GROUP = 'Claude Code';
const panels: { key: Section; label: string; icon: string; blurb: string; here: string }[] = [
  { key: 'settings', label: 'Model & behaviour', icon: 'claude', blurb: "Claude Code's own settings, for every project that does not have its own.", here: "Claude Code's own settings, where this project differs. The rest is the same as everywhere." },
  { key: 'mcp', label: 'MCP servers', icon: 'link', blurb: 'The tools every project gets, and where each is switched off.', here: 'The tools a session here starts with. One switched off is not connected, and takes none of the context.' },
  { key: 'plugins', label: 'Plugins', icon: 'layers', blurb: 'On or off for every project that does not say otherwise.', here: 'On or off in this project only.' },
  { key: 'skills', label: 'Skills & agents', icon: 'wand', blurb: 'Claude reads the description of each at the start of a session.', here: 'Claude reads the description of each at the start of a session here.' },
  { key: 'changes', label: 'What changed', icon: 'history', blurb: "In Claude Code's settings, in any project, whoever changed it: you, Sijil or Claude Code itself.", here: "In Claude Code's settings here, whoever changed it: you, Sijil or Claude Code itself." },
  { key: 'gone', label: 'Clean up', icon: 'broom', blurb: 'Folders that were moved or deleted, and what is still kept about each: look inside, then choose what goes.', here: '' },
];
for (const p of panels) {
  registerSettingsPanel({ ...p, key: `claude-${p.key}`, group: GROUP, component: Panel, props: { section: p.key }, perProject: p.key !== 'gone' });
}

/** `place`: open on the project on screen. */
app.provide('claudeSettings', (place = true, section: Section = 'settings') => {
  app.openSheet('settings', { scope: place && app.pid ? 'place' : 'all', section: `claude-${section}` });
});

/** Settings was opened: the files are read again, never yesterday's answer. */
app.provide('claudeSettingsFresh', () => conf.forget());
