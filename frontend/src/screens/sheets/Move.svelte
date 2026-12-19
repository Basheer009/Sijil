<!--
  Move a response, a note or a todo to another project - or a note to another
  folder of its own place, first in the list. A note or a todo can also go to
  General (id 0); a response belongs to the project whose session
  wrote it, so it only moves between projects.
-->
<script lang="ts">
  import { tick } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { PATCH } from '$lib/api';
  import { autofocus } from '$lib/dom';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  type Kind = 'response' | 'note' | 'todo';
  let { item, kind = 'response' }: { item: any; kind?: Kind } = $props();

  let q = $state('');
  let idx = $state(0);
  let list: HTMLDivElement;

  interface Target { id: number; name: string; color?: string; folder?: boolean }
  const targets = $derived.by((): Target[] => {
    const needle = q.trim().toLowerCase();
    const here = item?.project_id || 0;
    // The shell knows the folders of the place on screen, and only those.
    const folders = kind === 'note' && here === (app.pid || 0)
      ? app.overview.folders.filter(f => f.id !== item.folder_id).map(f => ({ id: f.id, name: f.name, folder: true })) : [];
    const general = kind !== 'response' && here ? [{ id: 0, name: 'General', color: 'tan' }] : [];
    const places: Target[] = [...general, ...app.projects.filter(p => !p.archived)].filter(p => p.id !== here);
    return [...folders, ...places].filter(t => !needle || t.name.toLowerCase().includes(needle));
  });

  const ROUTE: Record<Kind, string> = { response: 'responses', note: 'notes', todo: 'todos' };

  async function moveTo(project: Target | undefined) {
    if (!project) return;
    // Read the props before closing: the shell spreads them from `app.sheet`,
    // which closing empties.
    const it = item;
    const k = kind;
    app.closeSheet('move');
    if (project.folder) { await app.act('noteToFolder', it, project.id); app.say(`Moved to ${project.name}.`, 'sage'); return; }
    try {
      // A note being typed in saves first, or the move would race the save.
      if (k === 'note') await app.leave();
      await PATCH(`/api/${ROUTE[k]}/${it.id}`, { project_id: k === 'response' ? project.id : (project.id || null) });
      app.refreshCounts();
      // The tab on screen drops what has gone - or, from a list of every
      // project, shows where it went.
      if (app.view === 'place') await app.tabDef?.load();
      app.say(`Moved to ${project.name}.`, 'sage',
        k === 'response' ? () => app.go(project.id, 'responses')
          : () => app.openItem(k, { ...it, project_id: project.id }), 'Go there');
    } catch (error) { app.fail(error); }
  }

  async function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown') { e.preventDefault(); idx = Math.min(targets.length - 1, idx + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); idx = Math.max(0, idx - 1); }
    else if (e.key === 'Enter') { e.preventDefault(); moveTo(targets[idx]); return; }
    else return;
    await tick();
    list?.querySelector('.is-active')?.scrollIntoView({ block: 'nearest' });
  }
</script>

<Sheet width={440} top="16vh" class="overflow-hidden">
  <div class="flex items-center gap-3 px-4 h-12 border-b border-line shrink-0">
    <Icon name="move" size={15} class="text-ink-3" />
    <input use:autofocus class="field-bare text-[14px]" placeholder={kind === 'note' ? 'Move to which folder or project?' : 'Move to which project?'}
           bind:value={q} oninput={() => (idx = 0)} onkeydown={onKey}>
  </div>
  <div bind:this={list} class="p-2 max-h-[46vh] overflow-y-auto thin-scroll">
    {#each targets as p, i (`${p.folder ? 'f' : 'p'}${p.id}`)}
      <button class="rail-row" class:is-active={idx === i} style:--c="var(--c-{p.color})"
              onmouseenter={() => (idx = i)} onclick={() => moveTo(p)}>
        {#if p.folder}<Icon name="folder" size={13} class="text-ink-4" />{:else}<span class="dot"></span>{/if}<span class="truncate">{p.name}</span>
      </button>
    {:else}
      <div class="px-3 py-5 text-center text-[12.5px] text-ink-4">Nothing by that name.</div>
    {/each}
  </div>
</Sheet>
