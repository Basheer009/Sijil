<!--
  The Library's part of the rail: imported files and folders, not a project.
  A folder folds; a file opens in the Library view. Drag a file or a folder
  onto a folder to move it, onto the heading to bring it to the top.
  Double-click renames in place.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { library, type LibRow } from './store.svelte';

  function click(row: LibRow) {
    if (row.kind === 'folder') library.toggleFolder(row.item);
    else library.open(row.item.id);
  }

  function over(e: DragEvent, row: LibRow) {
    // Only Sijil's own rows move here; a file from Explorer is the window's.
    if (!e.dataTransfer?.types.includes('text/sijil-lib')) return;
    e.preventDefault();
    if (row.kind === 'folder') library.dropTarget = row.item.id;
  }

  function drop(e: DragEvent, row: LibRow) {
    if (!e.dataTransfer?.types.includes('text/sijil-lib')) return;
    e.preventDefault();
    e.stopPropagation();
    library.drop(e, row.kind === 'folder' ? row.item.id : (row.item.folder_id || 0));
  }

  function renameKey(e: KeyboardEvent, key: string) {
    if (e.key === 'Enter') { e.preventDefault(); library.finishRename(key); }
    // Esc stops here: the window's Esc would close other things too.
    else if (e.key === 'Escape') { e.stopPropagation(); library.cancelRename(); }
  }

  const isOpen = (row: LibRow) => row.kind === 'doc' && app.view === 'library' && library.doc?.id === row.item.id;
</script>

<div class="rail-head" class:is-drop={library.dropTarget === -1} role="group" aria-label="Library"
     ondragover={e => { if (e.dataTransfer?.types.includes('text/sijil-lib')) { e.preventDefault(); library.dropTarget = -1; } }}
     ondragleave={() => (library.dropTarget = 0)}
     ondrop={e => { if (e.dataTransfer?.types.includes('text/sijil-lib')) { e.preventDefault(); library.drop(e, 0); } }}>
  <span class="pl-[9px]">Library</span>
  <button class="icon-btn icon-btn-sm -mr-1" data-menu title="Import files or a folder" onclick={e => app.openMenu('lib-add', e)}>
    <Icon name="plus" size={14} />
  </button>
</div>

{#each library.rows as row (row.key)}
  <div class="group relative" draggable={library.renaming !== row.key} role="listitem"
       ondragstart={e => library.dragStart(e, row)} ondragover={e => over(e, row)}
       ondragleave={() => (library.dropTarget = 0)} ondrop={e => drop(e, row)}>
    {#if library.renaming === row.key}
      <input class="field h-7! min-h-[28px]! text-[12.5px]!" bind:value={library.renameText} use:autofocus={'select'}
             onkeydown={e => renameKey(e, row.key)} onblur={() => library.finishRename(row.key)}>
    {:else}
      <button class="rail-row lib-row" style="padding-left: {9 + row.depth * 14}px"
              class:is-active={isOpen(row)} class:is-drop={row.kind === 'folder' && library.dropTarget === row.item.id}
              onclick={() => click(row)} ondblclick={() => library.startRename(row.key, row.item.name)}
              title={row.item.source_path || row.item.name}>
        {#if row.kind === 'folder'}
          <Icon name="chevronRight" size={11} stroke={2.4} class="text-ink-4 lib-chev {row.item.collapsed ? '' : 'is-open'}" />
          <Icon name={row.item.collapsed ? 'folder' : 'folderOpen'} size={14} class="text-tone-amber" />
        {:else}
          <span class="w-[11px] shrink-0"></span>
          <Icon name="fileText" size={14} class="text-ink-4" />
        {/if}
        <span class="truncate">{row.item.name}</span>
        {#if row.kind === 'folder'}<span class="rail-count group-hover:invisible">{row.count || ''}</span>{/if}
      </button>
      {#if row.kind === 'folder'}
        <button data-menu title="Folder…" class="icon-btn w-6! h-6! absolute right-1 top-[2px] hidden group-hover:grid"
                onclick={e => { e.stopPropagation(); app.openMenu('lib-folder', e, row.item); }}>
          <Icon name="more" size={13} />
        </button>
      {/if}
    {/if}
  </div>
{/each}

{#if app.booted && !library.rows.length}
  <button class="w-full text-start px-[9px] py-1 text-[11.5px] text-ink-4 hover:text-ink-2 leading-relaxed"
          onclick={() => library.importInto('folder')}>Import text files or a whole folder to read them here.</button>
{/if}

{#if app.menu?.id === 'lib-add'}
  <Menu anchor={app.menu.anchor} width={220}>
    <MenuItem icon="upload" label="Import files…" onclick={() => library.importInto('files')} />
    <MenuItem icon="folderOpen" label="Import a folder…" onclick={() => library.importInto('folder')} />
    <div class="menu-sep"></div>
    <MenuItem icon="folderPlus" label="New empty folder" onclick={() => library.newFolder()} />
  </Menu>
{/if}

{#if app.menu?.id === 'lib-folder'}
  {@const f = app.menu.item}
  <Menu anchor={app.menu.anchor} width={230}>
    <MenuItem icon="upload" label="Import files here…" onclick={() => library.importInto('files', f.id)} />
    <MenuItem icon="folderOpen" label="Import a folder here…" onclick={() => library.importInto('folder', f.id)} />
    <MenuItem icon="folderPlus" label="New folder inside" onclick={() => library.newFolder(f.id)} />
    <MenuItem icon="edit" label="Rename" onclick={() => library.startRename(`f${f.id}`, f.name)} />
    {#if f.source_path}
      <MenuItem icon="folderOpen" label="Open the original folder" title={f.source_path} onclick={() => app.reveal(f.source_path)} />
    {/if}
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Remove from the Library" danger onclick={() => library.deleteFolder(f)} />
  </Menu>
{/if}
