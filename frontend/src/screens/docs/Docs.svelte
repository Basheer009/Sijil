<!--
  The Docs tab. Read from disk on every open, never stored: these files
  belong to the project and to Claude, and change underneath us. A
  project's docs and Claude's memory of it are one tab, two lists.
-->
<script lang="ts">
  import { untrack } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { fmtDate } from '$lib/format';
  import { esc, markEscaped, queryRegex } from '$lib/render';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { docs } from './files.svelte';
  import { copyFrom, intoNote, openInApp } from './actions';
  import type { DocFile } from './types';

  const collapsed = $derived(!!app.settings.files_list_collapsed);
  const rows = $derived(docs.rows);
  const list = $derived(docs.list);
  const isDocs = $derived(docs.kind === 'docs' && !!app.pid);
  const navAt = $derived(docs.navAt);

  // The marks are new elements whenever the file or the query changes:
  // count them again (and go to the first, after a search).
  $effect(() => {
    void docs.html;
    untrack(() => docs.refreshHits());
  });

  const line = (text: string) => markEscaped(esc(text), queryRegex(app.q));

  // What a right-click was on, held here rather than read back from
  // `app.menu`: a menu item closes the menu before it runs, and by then
  // `app.menu` is null.
  let clicked = $state.raw<any>(null);

  /** A doc file is read from disk by the server, as it is now. */
  function askDoc(path: string) {
    app.act('aiAsk', { doc_path: path, project_id: app.pid, label: path.split(/[\\/]/).pop() });
  }
  function rightClick(e: MouseEvent, id: 'doc-row' | 'doc-dir', item: unknown) {
    clicked = item;
    app.openContextMenu(id, e, item);
  }
</script>

<div class="flex-1 min-h-0 flex">
  {#if !collapsed}
    <div class="w-[300px] shrink-0 border-r border-line flex flex-col min-h-0 bg-surface-0">
      <div class="px-3 h-11 flex items-center gap-2 border-b border-line shrink-0">
        {#if app.pid}
          <!-- A project's docs and Claude's memory of it: one tab, two lists. -->
          <div class="seg p-[2px]!">
            <button class:is-on={docs.kind === 'docs'} onclick={() => docs.setKind('docs')} title="The markdown in the project's folder">
              <Icon name="book" size={13} />Docs{#if docs.filesOf('docs').length}<span class="n">{docs.filesOf('docs').length}</span>{/if}
            </button>
            <button class:is-on={docs.kind === 'memory'} onclick={() => docs.setKind('memory')} title="Claude's memory of this project: its CLAUDE.md files and memory notes">
              <Icon name="brain" size={13} />Memory{#if docs.filesOf('memory').length}<span class="n">{docs.filesOf('memory').length}</span>{/if}
            </button>
          </div>
        {:else}
          <span class="flex items-center gap-2 pl-1"><span class="text-[13px] font-semibold">Global memory</span>
            <span class="text-[11.5px] text-ink-4">{list.length}</span></span>
        {/if}
        {#if docs.loading}<span class="spinner"></span>{/if}
        <span class="flex-1"></span>
        {#if rows.some(r => r.dir) && !app.searching}
          <button class="icon-btn icon-btn-sm" onclick={() => docs.foldAll()}
                  title={docs.allFolded ? 'Unfold every folder' : 'Fold every folder'}><Icon name={docs.allFolded ? 'unfold' : 'fold'} size={13} /></button>
        {/if}
        <button class="icon-btn icon-btn-sm" onclick={() => docs.loadFiles()} title="Read the folder again"><Icon name="refresh" size={13} /></button>
        <button class="icon-btn icon-btn-sm -mr-1" onclick={() => app.toggleSetting('files_list_collapsed')} title="Hide the list"><Icon name="panelClose" size={14} /></button>
      </div>

      <div class="flex-1 min-h-0 overflow-y-auto thin-scroll p-2">
        <!-- One flat run of rows - folders and files, each with its depth - so
             a tree of any depth needs no recursive component. -->
        <div class="flex flex-col gap-0.5">
          {#each rows as row (row.key)}
            <div class="doc-row" style:--depth={row.depth}>
              {#if row.dir}
                <button class="note-head doc-dir" class:is-kb={navAt === row.key} data-nav={row.key}
                        onclick={() => docs.toggleFold(row.fold)} oncontextmenu={e => rightClick(e, 'doc-dir', row)}
                        title={row.folded ? 'Unfold' : 'Fold'}>
                  <Icon name="chevronRight" size={11} stroke={2.4} class="text-ink-4 fold-chev {row.folded ? '' : 'is-open'}" />
                  <Icon name={row.folded ? 'folder' : 'folderOpen'} size={14} class="text-tone-amber" />
                  <span class="flex-1 truncate text-start mono-name">{row.name}</span>
                  <span class="rail-count">{row.count}</span>
                </button>
              {:else}
                <button class="list-item py-2!" class:is-active={docs.file?.path === row.file.path} data-nav={row.key}
                        onclick={() => docs.openFile(row.file)} oncontextmenu={e => rightClick(e, 'doc-row', row.file)}
                        title={row.file.path}>
                  <div class="flex items-center gap-2">
                    <Icon name={row.file.kind === 'note' || row.file.kind === 'index' ? 'brain' : 'file'} size={13} class="text-ink-4" />
                    <span class="text-[12.5px] font-medium truncate text-ink-1">{docs.name(row.file)}</span>
                    {#if row.file.hits}<span class="ml-auto chip chip-quiet">{row.file.hits}</span>{/if}
                  </div>
                  {#if row.file.lines?.length}
                    <div class="mt-1 flex flex-col gap-0.5">
                      {#each row.file.lines.slice(0, 2) as ln, i (i)}
                        <div class="text-[11px] text-ink-3 truncate">{@html line(ln)}</div>
                      {/each}
                    </div>
                  {/if}
                </button>
              {/if}
            </div>
          {/each}
        </div>

        {#if !docs.loading && !list.length}
          <div class="empty py-12!">
            <div class="badge w-11! h-11!"><Icon name={app.searching ? 'search' : isDocs ? 'book' : 'brain'} size={20} /></div>
            <div class="text-[13px] font-semibold text-ink-1">
              {app.searching ? 'Nothing matches' : !docs.linked ? 'No folder linked yet' : isDocs ? 'No markdown in this project' : 'Claude keeps nothing here yet'}
            </div>
            {#if !app.searching}
              <div class="text-[12px] leading-relaxed px-2">
                {!docs.linked ? 'Link this project to its Claude Code folder, and its README, docs and CLAUDE.md show up here.'
                  : isDocs ? 'README, docs/ and other .md files in the project folder show up here.'
                    : 'CLAUDE.md files and the notes in Claude\'s memory folder show up here.'}
              </div>
            {/if}
            {#if !docs.linked && !app.searching}
              <button class="btn mt-1" onclick={() => app.act('openSessions', 'project')}>Link a Claude folder</button>
            {/if}
          </div>
        {/if}
      </div>
    </div>
  {:else}
    <div class="pane-handle">
      <button class="icon-btn" onclick={() => app.toggleSetting('files_list_collapsed')} title="Show the file list"><Icon name="panelOpen" size={15} /></button>
    </div>
  {/if}

  <div class="flex-1 min-w-0 flex flex-col min-h-0 bg-surface-1">
    {#if docs.file}
      {@const file = docs.file}
      <div class="px-6 h-11 flex items-center gap-2 border-b border-line shrink-0">
        <span class="mono text-[11.5px] text-ink-3 truncate flex-1" title={file.path}>{file.path}</span>
        <span class="text-[11px] text-ink-4 whitespace-nowrap">edited {fmtDate(file.updated_at)}</span>
        {#if app.settings.ai_enabled}
          <button class="btn btn-sm" onclick={() => askDoc(file.path)} title="Ask AI about this file - a summary, what it is for, anything"><Icon name="chat" size={13} />Ask</button>
        {/if}
        <button class="btn btn-sm" onclick={() => app.copyText(file.text)}><Icon name="copy" size={13} />Copy</button>
        <button class="btn btn-sm" onclick={() => openInApp(file.path)} title="Open in the app Windows uses for it"><Icon name="external" size={13} />Open</button>
        <button class="btn btn-sm" onclick={() => app.reveal(file.path)} title="Show in Explorer"><Icon name="folderOpen" size={13} />Show</button>
      </div>
      <!-- `data-doc-path`: a passage selected here knows which file it came
           from when it is sent to a note. -->
      <div bind:this={docs.bodyEl} class="flex-1 min-h-0 overflow-y-auto thin-scroll px-10 py-7"
           data-doc-path={file.path} data-pid={app.pid}>
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <div class="prose read-col mx-auto" onclick={copyFrom}>{@html docs.html}</div>
      </div>
    {:else}
      <div class="empty flex-1">
        <div class="badge"><Icon name={isDocs ? 'book' : 'brain'} size={24} /></div>
        <div class="text-[15px] font-semibold text-ink-1">Pick a file to read</div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">
          {isDocs ? 'The markdown this project keeps about itself, read from its folder.'
            : 'What Claude loads into every session here: the CLAUDE.md files, and the notes it keeps in its memory folder.'}
        </div>
      </div>
    {/if}
  </div>
</div>

{#if app.menu?.id === 'doc-row'}
  {@const f = clicked as DocFile}
  <Menu anchor={app.menu.anchor} width={230}>
    <MenuItem icon="eye" label="Read it here" disabled={docs.file?.path === f.path} onclick={() => docs.openFile(f)} />
    <MenuItem icon="external" label="Open in its app" onclick={() => openInApp(f.path)} />
    <MenuItem icon="folderOpen" label="Show in Explorer" onclick={() => app.reveal(f.path)} />
    <MenuItem icon="copy" label="Copy path" onclick={() => app.copyText(f.path, 'Path copied.')} />
    <div class="menu-sep"></div>
    <MenuItem icon="note" label="Copy into a new note" onclick={() => intoNote(f)} />
    {#if app.settings.ai_enabled}
      <MenuItem icon="chat" label="Ask AI about it…" onclick={() => askDoc(f.path)} />
    {/if}
  </Menu>
{/if}

{#if app.menu?.id === 'doc-dir'}
  {@const row = clicked}
  <Menu anchor={app.menu.anchor} width={210}>
    <MenuItem icon={row.folded ? 'unfold' : 'fold'} label={row.folded ? 'Unfold' : 'Fold'} disabled={app.searching}
              onclick={() => docs.toggleFold(row.fold)} />
    <MenuItem icon="folderOpen" label="Show in Explorer" disabled={!row.path} title={row.path} onclick={() => app.reveal(row.path)} />
  </Menu>
{/if}
