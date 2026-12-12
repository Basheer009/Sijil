<!--
  Docs & memory of every project: places on the left, the files of the one
  picked in the middle - a project's own files and Claude's memory of it
  apart - and the file on the right. One search box across all of them.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { mem } from './memory.svelte';
  import { copyFrom, intoNote, openInApp } from './actions';
  import type { DocFile } from './types';

  // Held here, not read back from `app.menu`: an item closes the menu first.
  let clicked = $state.raw<DocFile | null>(null);
</script>

<Sheet width={1180} class="h-[86vh] overflow-hidden" bodyClass="flex overflow-hidden!">
  {#snippet head()}
    <Icon name="book" size={18} class="text-accent" />
    <h2 class="font-display text-[16px] font-bold">Docs &amp; memory</h2>
    <div class="relative flex-1 max-w-[420px] ml-3">
      <Icon name="search" size={13} class="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-4 pointer-events-none" />
      <input type="search" class="field h-8! min-h-[32px]! pl-8! text-[12.5px]!" placeholder="Search every doc and memory file…"
             bind:value={mem.filter} oninput={() => mem.onFilter()} use:autofocus>
    </div>
    {#if mem.searching}<span class="spinner"></span>{/if}
    <span class="flex-1"></span>
    <button class="btn btn-sm" onclick={() => mem.load()}><Icon name="refresh" size={13} />Reload</button>
  {/snippet}

  <!-- places -->
  <div class="w-[220px] shrink-0 border-r border-line overflow-y-auto thin-scroll p-2 bg-surface-0">
    {#each mem.groups as g (g.name)}
      <button class="folder-row h-auto! py-1.5!" class:is-active={mem.current?.name === g.name}
              onclick={() => { mem.group = g.name; mem.file = null; }} title={g.name}>
        <Icon name={g.name === 'Global' ? 'globe' : g.project_id ? 'folder' : 'brain'} size={14}
              class="shrink-0 {g.name === 'Global' ? 'text-tone-rose' : g.project_id ? 'text-accent' : 'text-ink-4'}" />
        <span class="flex-1 min-w-0 text-start">
          <span class="block truncate">{mem.groupLabel(g)}</span>
          <span class="block text-[10.5px] text-ink-4 truncate">{g.hits ? `${g.hits} match${g.hits === 1 ? "" : "es"}` : `${g.docs} docs · ${g.notes} memory`}</span>
        </span>
      </button>
    {/each}
    {#if mem.results && !mem.groups.length}
      <div class="px-2 py-6 text-[12px] text-ink-4 text-center">Nothing matches</div>
    {/if}
  </div>

  <!-- files, grouped by where they live -->
  <div class="w-[300px] shrink-0 border-r border-line overflow-y-auto thin-scroll p-2">
    {#if mem.current}
      <div class="px-2 pt-1 pb-1 text-[11px] text-ink-4 mono truncate" title={mem.current.name}>{mem.current.name}</div>
    {/if}
    {#each mem.sections as sec (sec.key)}
      <div>
        <div class="section-head">
          <Icon name={sec.icon} size={12} /><span>{sec.label}</span>
          <span class="ml-auto font-medium normal-case tracking-normal">{sec.count}</span>
        </div>
        {#each sec.groups as grp (sec.key + grp.folder)}
          <div>
            {#if grp.folder}<div class="folder-sub">{grp.folder}/</div>{/if}
            {#each grp.files as f (f.path)}
              <button class="list-item py-2!" class:is-active={mem.file?.path === f.path} onclick={() => mem.openFile(f)}
                      oncontextmenu={e => { clicked = f; app.openContextMenu('memory-row', e, f); }} title={f.path}>
                <div class="flex items-center gap-2">
                  <Icon name={f.kind === 'index' ? 'brain' : 'file'} size={13} class="text-ink-4" />
                  <span class="text-[12.5px] font-medium truncate text-ink-1">{mem.fileName(f)}</span>
                  {#if f.hits}<span class="ml-auto chip chip-quiet">{f.hits}</span>{/if}
                </div>
                {#if f.lines?.length}
                  <div class="mt-1 flex flex-col gap-0.5">
                    {#each f.lines.slice(0, 2) as ln, i (i)}
                      <div class="text-[11px] text-ink-3 truncate">{@html mem.line(ln)}</div>
                    {/each}
                  </div>
                {/if}
              </button>
            {/each}
          </div>
        {/each}
      </div>
    {/each}
    {#if mem.busy && !mem.survey}
      <div class="py-10 grid place-items-center"><span class="spinner"></span></div>
    {/if}
  </div>

  <!-- reader -->
  <div class="flex-1 min-w-0 flex flex-col bg-surface-1">
    {#if mem.file}
      {@const file = mem.file}
      <div class="px-6 h-11 flex items-center gap-2 border-b border-line shrink-0">
        <span class="mono text-[11.5px] text-ink-3 truncate flex-1" title={file.path}>{file.path}</span>
        <button class="btn btn-sm" onclick={() => app.copyText(file.text)}><Icon name="copy" size={13} />Copy</button>
        <button class="btn btn-sm" onclick={() => openInApp(file.path)} title="Open in the app Windows uses for it"><Icon name="external" size={13} />Open</button>
        <button class="btn btn-sm" onclick={() => app.reveal(file.path)} title="Show in Explorer"><Icon name="folderOpen" size={13} />Show</button>
      </div>
      <div bind:this={mem.bodyEl} class="flex-1 min-h-0 overflow-y-auto thin-scroll px-8 py-6" data-doc-path={file.path}>
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <div class="prose max-w-[760px]" onclick={copyFrom}>{@html mem.html}</div>
      </div>
    {:else}
      <div class="empty flex-1">
        <div class="badge"><Icon name="book" size={24} /></div>
        <div class="text-[14px] font-semibold text-ink-1">Pick a file to read</div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">Project files are the markdown in each project's folder. Claude memory is what Claude keeps about it under <span class="mono">~/.claude</span>. Read from disk, never stored here.</div>
      </div>
    {/if}
  </div>
</Sheet>

{#if app.menu?.id === 'memory-row' && clicked}
  {@const f = clicked}
  <!-- Over the sheet: a menu sits under the scrim otherwise. -->
  <Menu anchor={app.menu.anchor} width={220} class="z-[75]">
    <MenuItem icon="external" label="Open in its app" onclick={() => openInApp(f.path)} />
    <MenuItem icon="folderOpen" label="Show in Explorer" onclick={() => app.reveal(f.path)} />
    <MenuItem icon="copy" label="Copy path" onclick={() => app.copyText(f.path, 'Path copied.')} />
    <div class="menu-sep"></div>
    <MenuItem icon="note" label="Copy into a new note" onclick={() => { app.closeSheet(); intoNote(f); }} />
  </Menu>
{/if}
