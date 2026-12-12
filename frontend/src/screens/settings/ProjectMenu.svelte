<!--
  A project's right-click menu in the rail (`app.openContextMenu('project',
  e, project)`): everything that can be done to a project without opening it
  first - and the things that need it open, which open it first.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import type { Project } from '$lib/types';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';

  const p = $derived(app.menu?.id === 'project' ? (app.menu.item as Project) : null);
  // In its own window it is opened there, not here.
  const away = $derived(!!p && app.elsewhere(p.id));

  /** A row's action, with the project read before the menu closes: the
   *  menu's item is gone once it has. `keep` on each row leaves the closing
   *  to this. */
  function run(fn: (p: Project) => unknown) {
    return () => {
      const it = p;
      app.closeMenu();
      if (it) fn(it);
    };
  }

  /** This project's settings and folders belong to the place on screen, so
   *  go there first - unless it has a window, where they would be wrong. */
  async function there(id: number, then: () => unknown) {
    if (app.elsewhere(id)) { app.openWindow(id); return; }
    if (app.pid !== id || app.view !== 'place') await app.go(id);
    then();
  }
</script>

{#if p && app.menu}
  <Menu anchor={app.menu.anchor} width={232}>
    <MenuItem keep icon={away ? 'newWindow' : 'open'} label={away ? 'Switch to its window' : 'Open'} onclick={run(x => app.go(x.id))} />
    {#if !away}
      <MenuItem keep icon="newWindow" label="Open in a new window" keys="Ctrl+click" onclick={run(x => app.openWindow(x.id))} />
    {/if}
    <div class="menu-sep"></div>
    <MenuItem keep icon="edit" label="Edit project…" onclick={run(x => app.openSheet('project', { project: x }))} />
    <MenuItem keep icon="settings" label="This project’s settings…" onclick={run(x => there(x.id, () => app.openSheet('settings', { scope: 'place' })))} />
    <MenuItem keep icon="link" label="Claude folders…" onclick={run(x => there(x.id, () => app.act('openSessions', 'project')))} />
    <MenuItem keep icon="claude" label="Open Claude in its folder" onclick={run(x => app.openClaude({ pid: x.id }))} />
    <div class="menu-sep"></div>
    {#if app.groupsOn}
      <!-- Groups (3.8): the project's own, ticked; one click moves it. -->
      <div class="menu-label">Group</div>
      {#each app.groups as g (g.id)}
        <MenuItem keep checked={p.group_id === g.id} label={g.name} onclick={run(x => app.moveToGroup(x.id, x.group_id === g.id ? null : g.id))} />
      {/each}
      {#if p.group_id}
        <MenuItem keep icon="x" label="Out of its group" onclick={run(x => app.moveToGroup(x.id, null))} />
      {/if}
      <MenuItem keep icon="layers" label="New group…" onclick={run(x => app.startGroup([x.id]))} />
      <div class="menu-sep"></div>
    {/if}
    <MenuItem keep icon="trash" label="Delete project…" danger onclick={run(x => app.deleteProject(x).catch(e => app.fail(e)))} />
  </Menu>
{/if}
