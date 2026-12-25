/* Claude projects (3.19): one page for what concerns the projects' folders -
 * which Sijil reads (`settings/Folders`), moving or copying one, cleaning up
 * after the ones that are gone (`claude/Gone`), and the projects left without
 * one. Health check is a tool of its own. See CONTRIBUTING.md. */

import { registerTool } from '$lib/registry';
import Health from './Health.svelte';
import Move from './Move.svelte';
import NoFolder from './NoFolder.svelte';

registerTool({
  key: 'projects', order: 10, icon: 'folder', label: 'Claude projects', names: 'manage management folders relocate',
  blurb: 'Which folders Sijil reads, moving or copying a project, and cleaning up after the ones that are gone.',
});
registerTool({
  key: 'move', part: 'projects', order: 12, icon: 'move', label: 'Move or copy', names: 'relocate change folder rename copy context',
  blurb: 'Claude Code files a project by where its folder is. Move the folder here and its conversations, memory and settings go with it.',
  component: Move,
});
registerTool({
  key: 'empty', part: 'projects', order: 14, icon: 'archive', label: 'Without a folder', names: 'empty projects',
  blurb: 'Projects in Sijil that no folder feeds any more. What is in them stays until you delete it.',
  component: NoFolder,
});
registerTool({
  key: 'health', order: 20, icon: 'check', label: 'Health check', names: 'problems doctor broken checkup',
  blurb: "What is wrong in Claude Code's setup: settings it cannot read, servers that cannot start, memory it does not read.",
  component: Health,
});
