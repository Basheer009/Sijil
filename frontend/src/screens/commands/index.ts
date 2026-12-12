/* The Commands tab: commands and files the user runs for a place, each with
 * the folder it runs in; plus suggestions read from the project's own files.
 * Registers itself with the shell (CONTRIBUTING.md); nothing in the shell knows
 * this screen by name. */

import { registerKind, registerSheet, registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Commands from './Commands.svelte';
import CommandForm from './CommandForm.svelte';
import AiPick from './AiPick.svelte';
import { commands, type Command, type Shell } from './store.svelte';

registerTab({
  key: 'commands', order: 45, icon: 'terminal', label: 'Commands',
  hint: 'Commands and scripts you run here',
  count: () => app.overview.summary.commands,
  component: Commands,
  load: () => commands.load(),
  reset: () => commands.reset(),
  placeholder: () => 'Filter commands…',
  // Client-side: a place has a handful of commands, not thousands.
  onSearch: () => {},
  newItem: () => commands.newCommand(),
});

registerKind({ kind: 'command', reveal: item => commands.reveal(item) });

registerSheet({ kind: 'command-edit', component: CommandForm });
registerSheet({ kind: 'commands-ai', component: AiPick });

// `over` prefills the form.
app.provide('newCommand', (over: Partial<Command> = {}) => commands.newCommand(over));
// A command Claude ran, saved straight into "From sessions" (3.5): History's
// steps and *Only the commands*, and the Dashboard's most repeated.
app.provide('saveCommand', (over: { body: string; title?: string; shell?: Shell; project_id: number; cwd?: string }) =>
  commands.saveFromSession(over));
