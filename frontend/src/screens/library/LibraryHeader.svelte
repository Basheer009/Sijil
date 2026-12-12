<!--
  A Library file's header: its name (double-click renames), where it sits on
  the shelf, its size and age, and whether the file it came from is still on
  disk. The separator is `LibraryBar`, in the header's second row.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import { dirOf, fmtChars, fmtDate } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { library } from './store.svelte';

  const doc = $derived(library.doc);

  function renameKey(e: KeyboardEvent) {
    if (e.key === 'Enter') { e.preventDefault(); library.finishRename('head'); }
    else if (e.key === 'Escape') { e.stopPropagation(); library.cancelRename(); }
  }
</script>

{#if doc}
  <div class="flex items-start gap-3.5 min-w-0 flex-1">
    <div class="w-10 h-10 rounded-xl grid place-items-center shrink-0 mt-0.5 lib-badge">
      <Icon name="fileText" size={19} />
    </div>
    <div class="min-w-0 flex-1">
      {#if library.renaming === 'head'}
        <input class="doc-title text-[21px]! leading-7!" bind:value={library.renameText} use:autofocus={'select'}
               onkeydown={renameKey} onblur={() => library.finishRename('head')} aria-label="File name">
      {:else}
        <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
        <h1 class="font-display text-[21px] leading-7 font-bold tracking-tight truncate cursor-text" dir={dirOf(doc.name)}
            title="Double-click to rename" ondblclick={() => library.startRename('head', doc.name)}>{doc.name}</h1>
      {/if}
      <p class="text-[12.5px] text-ink-3 truncate mt-0.5 flex items-center gap-1.5">
        <Icon name="library" size={12} class="text-ink-4" />
        <span class="truncate">{['Library', ...(doc.trail || [])].join(' / ')}</span>
        <span class="text-ink-4">·</span>
        <span class="whitespace-nowrap">{fmtChars(doc.char_count)} chars</span>
        {#if doc.written_at}<span class="text-ink-4 whitespace-nowrap">· written {fmtDate(doc.written_at)}</span>{/if}
        {#if doc.source_path && !doc.source_exists}
          <span class="text-ink-4 whitespace-nowrap" title="The file it was imported from is no longer there. Sijil's copy is unaffected.">· original moved or deleted</span>
        {/if}
      </p>
    </div>
    <div class="flex items-center gap-1.5 shrink-0">
      {#if doc.source_exists}
        <button class="btn" onclick={() => library.reloadDoc()} title="Read the original file again">
          <Icon name="refresh" size={14} /> Reload
        </button>
        <button class="btn" onclick={() => app.reveal(doc.source_path)} title="Show the original file in Explorer">
          <Icon name="folderOpen" size={14} /> Show file
        </button>
      {/if}
      <button class="icon-btn" data-menu onclick={e => app.openMenu('lib-doc', e)} title="More">
        <Icon name="more" size={17} />
      </button>
    </div>
  </div>
{/if}

{#if app.menu?.id === 'lib-doc' && doc}
  <Menu anchor={app.menu.anchor} width={230}>
    <MenuItem icon="copy" label="Copy the whole file" onclick={() => app.copyText(doc.body, 'File copied.')} />
    <MenuItem icon="note" label="Copy into a note" onclick={() => app.sendTo('note', { text: doc.body, project_id: 0 })} />
    <MenuItem icon="edit" label="Rename" onclick={() => library.startRename('head', doc.name)} />
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Remove from the Library" danger onclick={() => library.deleteDoc()} />
  </Menu>
{/if}
