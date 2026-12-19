<!--
  A project's name, colour and group - new (`project: null`) or one that
  exists. One that has a description, from before 3.17, still shows it here. A new one opens on Notes: it has no sessions until a Claude
  folder is linked to it.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { PATCH, POST } from '$lib/api';
  import { autofocus } from '$lib/dom';
  import type { Project } from '$lib/types';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  let { project = null, group = 0 }: { project?: Project | null; group?: number } = $props();

  // A copy, edited here and sent on Save - the rail keeps the old name until then.
  // svelte-ignore state_referenced_locally
  const start = project;
  let name = $state(start?.name || '');
  let description = $state(start?.description || '');
  let color = $state(start?.color || app.nextColor());
  // svelte-ignore state_referenced_locally
  let groupId = $state(String(start ? start.group_id || 0 : group || 0));
  let busy = $state(false);

  async function save() {
    if (!name.trim()) { app.say('Give it a name first.', 'rose'); return; }
    busy = true;
    try {
      const data = { name: name.trim(), description: description.trim(), color, group_id: Number(groupId) || 0 };
      if (start) {
        await PATCH(`/api/projects/${start.id}`, data);
        app.closeSheet('project');
        await app.refreshProjects();
        await app.loadOverview();
      } else {
        const saved = await POST<Project>('/api/projects', data);
        if (data.group_id) await PATCH(`/api/projects/${saved.id}`, { group_id: data.group_id });
        app.closeSheet('project');
        await app.refreshProjects();
        await app.go(saved.id, 'notes');
      }
      app.say('Saved.', 'sage');
    } catch (error) { app.fail(error); } finally { busy = false; }
  }

  async function remove() {
    if (!start) return;
    // The rail's copy carries the counts the confirm names.
    const full = app.projects.find(p => p.id === start.id) || start;
    try {
      if (await app.deleteProject(full)) app.closeSheet('project');
    } catch (error) { app.fail(error); }
  }
</script>

<Sheet width={460}>
  <div class="p-6">
    <h2 class="font-display text-[17px] font-bold mb-4">{start ? 'Edit project' : 'New project'}</h2>
    <label class="label" for="project-name">Name</label>
    <input id="project-name" class="field" bind:value={name} use:autofocus={'select'}
           onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); save(); } }}>
    {#if start?.description}
      <label class="label mt-4" for="project-desc">Description</label>
      <input id="project-desc" class="field" bind:value={description}
             onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); save(); } }}>
    {/if}
    {#if app.groupsOn && app.groups.length}
      <label class="label mt-4" for="project-group">Group</label>
      <select id="project-group" class="field" bind:value={groupId}>
        <option value="0">No group</option>
        {#each app.groups as g (g.id)}<option value={String(g.id)}>{g.name}</option>{/each}
      </select>
    {/if}
    <div class="label mt-4">Colour</div>
    <div class="grid grid-cols-9 gap-2.5 w-max" role="radiogroup" aria-label="Colour">
      {#each app.colors as c (c)}
        <button class="swatch" class:on={color === c} style="--c: var(--c-{c})" title={c} aria-label={c}
                role="radio" aria-checked={color === c} onclick={() => (color = c)}>
          {#if color === c}<Icon name="check" size={13} stroke={2.6} />{/if}
        </button>
      {/each}
    </div>
    <div class="flex items-center gap-2 mt-6">
      {#if start}
        <button class="btn btn-danger" onclick={remove}><Icon name="trash" size={13} />Delete</button>
      {/if}
      <span class="flex-1"></span>
      <button class="btn btn-ghost" onclick={() => app.closeSheet('project')}>Cancel</button>
      <button class="btn btn-accent" disabled={!!busy} onclick={save}>{start ? 'Save' : 'Create'}</button>
    </div>
  </div>
</Sheet>

<style>
  .swatch {
    width: 28px; height: 28px; border-radius: 99px;
    display: grid; place-items: center;
    background: rgb(var(--c));
    color: rgb(var(--surface-0));
    opacity: .8;
    transition: opacity .12s, box-shadow .12s;
  }
  .swatch:hover { opacity: 1; }
  .swatch.on { opacity: 1; box-shadow: 0 0 0 2px rgb(var(--surface-1)), 0 0 0 4px rgb(var(--text-2)); }
</style>
