/* Tools (3.17): the jobs done now and then - the folders Sijil reads, the
 * docs of every project, cleaning up, backups, a newer version. Each screen
 * brings its own with `registerTool`; this one lists them. A tool either
 * opens its sheet (`run`) or shows here, in the page (`component`). */

import { registerTool, registerView, tools } from '$lib/registry';
import { app } from '$lib/app.svelte';
import ToolsView from './ToolsView.svelte';
import Version from './Version.svelte';
import { shelf } from './store.svelte';

registerView({ key: 'tools', bare: true, component: ToolsView });

/** The list of tools, or one of them by its key. */
app.provide('openTool', (key = '', given: Record<string, any> = {}) => {
  let tool = tools.get(key);
  if (tool?.run) return tool.run();
  // A page of parts opens on its first.
  if (tool && !tool.component) tool = [...tools.values()].filter(t => t.part === key).sort((a, b) => a.order - b.order)[0];
  shelf.key = tool?.key || '';
  shelf.given = given;
  return app.setView('tools');
});

registerTool({
  key: 'updates', order: 60, icon: 'download', label: 'New version of Sijil', names: 'update upgrade check',
  blurb: () => (app.update.version ? `Sijil ${app.update.version} is out. You are on ${app.version}.` : `You are on ${app.version}. Look whether there is a newer one.`),
  component: Version,
});
