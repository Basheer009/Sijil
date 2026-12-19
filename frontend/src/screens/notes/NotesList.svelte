<!--
  The notes list: one sidebar, folders as headings that fold over their own
  notes, the filter strip on top. Every note is in a folder - Scratch unless
  it was put elsewhere.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { fmtDate, dirOf } from '$lib/format';
  import { autofocus } from '$lib/dom';
  import Icon from '../../ui/Icon.svelte';
  import { notes, type Note, type NoteView } from './store.svelte';

  const views: { key: NoteView; label: string; icon?: string; sep?: boolean }[] = [
    { key: 'all', label: 'All' },
    { key: 'response', label: 'From a response', icon: 'responses' },
    { key: 'mine', label: 'Written here', icon: 'edit' },
    { key: 'archived', label: 'Archived', icon: 'archive', sep: true },
  ];

  let dropKey = $state('');

  function onRowClick(e: MouseEvent, n: Note) {
    // Ctrl+click picks notes for merging or moving together; a plain click
    // opens one and lets the picking go.
    if (e.ctrlKey || e.metaKey) { notes.toggleSelect(n.id); return; }
    notes.selected.clear();
    notes.open(n);
  }

  function onEmptyClick(e: MouseEvent) {
    if ((e.target as HTMLElement).closest('button, a, input, label, select, [data-nav]')) return;
    notes.selected.clear();
    if (notes.current) notes.close();
  }

  function dragStart(e: DragEvent, n: Note) {
    e.dataTransfer?.setData('text/sijil-note', String(n.id));
    if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move';
  }

  function drop(e: DragEvent, folderId: number | undefined) {
    dropKey = '';
    const id = Number(e.dataTransfer?.getData('text/sijil-note'));
    if (id && folderId) { e.preventDefault(); notes.dropOnFolder(id, folderId); }
  }
</script>

{#if app.settings.notes_list_collapsed}
  <div class="pane-handle">
    <button class="icon-btn" onclick={() => app.toggleSetting('notes_list_collapsed')} title="Show the note list"><Icon name="panelOpen" size={15} /></button>
    <button class="icon-btn" onclick={() => notes.create()} title="New note  (N)"><Icon name="plus" size={15} /></button>
    <button class="icon-btn" onclick={() => notes.paste()} title="A new note from the clipboard"><Icon name="paste" size={15} /></button>
  </div>
{:else}
<aside class="w-[310px] shrink-0 border-r border-line flex flex-col min-h-0 bg-surface-0">
  <div class="p-3 pb-2 flex gap-1.5">
    <button class="btn btn-accent" onclick={() => notes.create()} title="New note  (N)">
      <Icon name="plus" size={14} stroke={2.2} /> New <kbd class="bg-transparent! border-accent-on/30! text-accent-on/80! ml-1">N</kbd>
    </button>
    <span class="flex-1"></span>
    <button class="icon-btn w-8! h-8!" onclick={() => notes.paste()} title="Paste: a new note holding what is on the clipboard"><Icon name="paste" size={15} /></button>
    <button class="icon-btn w-8! h-8!" onclick={() => (notes.newFolder = '')} title="New folder"><Icon name="folderPlus" size={15} /></button>
    <button class="icon-btn w-8! h-8!" onclick={() => app.toggleSetting('notes_list_collapsed')} title="Hide the list"><Icon name="panelClose" size={15} /></button>
  </div>
  <div class="px-3 pb-2.5 flex items-center gap-2 border-b border-line">
    <div class="seg note-filter">
      {#each views as v (v.key)}
        {#if v.sep}<span class="w-px h-3.5 bg-line-2 mx-0.5 self-center"></span>{/if}
        <button class:is-on={notes.view === v.key} onclick={() => notes.setView(v.key)} title={v.label}>
          {#if v.icon}
            <span class="ico"><Icon name={v.icon} size={13} stroke={2} /></span>
          {:else}
            <span>{v.label}</span>
          {/if}
        </button>
      {/each}
    </div>
    <span class="flex-1"></span>
    <span class="text-[11.5px] text-ink-4 tabular-nums">{notes.shown.length}</span>
  </div>
  {#if app.searching}
    <div class="px-4 py-1.5 border-b border-line flex items-center gap-2 text-[11.5px] text-ink-3">
      <span>{notes.matched === 'substring' ? 'Matched inside words' : `${notes.shown.length} matching`}</span>
      <span class="flex-1"></span>
      <label class="flex items-center gap-1.5 cursor-pointer select-none" title="Search every note, in every project">
        <input type="checkbox" class="w-3 h-3" bind:checked={notes.global} onchange={() => notes.load()}> all projects
      </label>
    </div>
  {/if}
  {#if notes.selected.size}
    <div class="px-3 py-1.5 border-b border-line flex items-center gap-1.5 text-[11.5px] bg-surface-2">
      <span class="font-semibold text-ink-2">{notes.selected.size} selected</span>
      <span class="flex-1"></span>
      <button class="btn btn-sm" disabled={notes.selected.size < 2} onclick={() => notes.merge()} title="Join them into one note; the others are archived">Merge</button>
      <button class="btn btn-sm" onclick={() => notes.exportMany()} title="A copy of each, as files in a folder you choose">Export</button>
      <button class="icon-btn icon-btn-sm" onclick={() => notes.selected.clear()} title="Clear  (Esc)"><Icon name="x" size={13} /></button>
    </div>
  {/if}

  <div class="flex-1 min-h-0 overflow-y-auto thin-scroll p-2" role="presentation" onclick={onEmptyClick}>
    {#if notes.newFolder !== null}
      <input use:autofocus class="field h-7! min-h-[28px]! text-[12.5px]! mb-1.5" placeholder="Folder name"
             bind:value={notes.newFolder} onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); notes.createFolder(); } else if (e.key === 'Escape') { e.stopPropagation(); notes.newFolder = null; } }}
             onblur={() => notes.createFolder()}>
    {/if}
    {#each notes.groups as g (g.key)}
      <div class="note-group" class:is-drop={dropKey === g.key} role="group"
           ondragover={e => { if (g.folder) { e.preventDefault(); dropKey = g.key; } }}
           ondragleave={e => { if (e.target === e.currentTarget) dropKey = ''; }}
           ondrop={e => drop(e, g.folder?.id)}>
        {#if g.head}
          <div class="group relative">
            {#if !g.folder || notes.renaming !== g.folder.id}
              <button class="note-head" class:is-kb={notes.at === `d:${g.key}`} data-nav="d:{g.key}"
                      onclick={() => notes.toggleFold(g.key)} ondblclick={() => g.folder && notes.startRename(g.folder)}
                      oncontextmenu={e => g.folder && app.openContextMenu('note-folder', e, g.folder)}
                      title={g.folder ? 'Click to fold · double-click to rename · drop a note here to move it' : 'Notes from folders of other places'}>
                <span class="ico text-ink-4 fold-chev" class:is-open={!g.folded}><Icon name="chevronRight" size={11} stroke={2.4} /></span>
                <Icon name={g.folder ? (g.folded ? 'folder' : 'folderOpen') : 'inbox'} size={14} class={g.folder ? 'text-tone-amber' : 'text-ink-4'} />
                <span class="flex-1 truncate text-start">{g.label}</span>
                <span class="rail-count group-hover:invisible">{g.count || ''}</span>
              </button>
              {#if g.folder}
                <div class="absolute right-1 top-[3px] hidden group-hover:flex items-center gap-0.5">
                  <button class="icon-btn w-6! h-6!" title="New note in {g.label}" onclick={e => { e.stopPropagation(); notes.create('', g.folder!.id); }}>
                    <Icon name="plus" size={13} />
                  </button>
                  <button class="icon-btn w-6! h-6!" data-menu title="Folder…" onclick={e => { e.stopPropagation(); app.openMenu('note-folder', e, g.folder); }}>
                    <Icon name="more" size={13} />
                  </button>
                </div>
              {/if}
            {:else}
              <input use:autofocus={'select'} class="field h-7! min-h-[28px]! text-[12.5px]!" bind:value={notes.renameText}
                     onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); notes.renameFolder(g.folder!); } else if (e.key === 'Escape') { e.stopPropagation(); notes.renaming = 0; } }}
                     onblur={() => notes.renameFolder(g.folder!)}>
            {/if}
          </div>
        {/if}
        {#if !g.folded}
          <div class="flex flex-col gap-0.5" class:note-group-body={g.head}>
            {#each g.items as n (n.id)}
              <button class="list-item" class:is-active={notes.current?.id === n.id} class:is-picked={notes.selected.has(n.id)}
                      class:is-kb={notes.navKey === `n:${n.id}`} data-nav="n:{n.id}"
                      onclick={e => onRowClick(e, n)} oncontextmenu={e => app.openContextMenu('note-row', e, n)}
                      draggable="true" ondragstart={e => dragStart(e, n)}>
                <div class="flex items-center gap-1.5">
                  {#if notes.selected.has(n.id)}<Icon name="selected" size={12} stroke={2.2} class="text-accent" />{/if}
                  {#if n.pinned}<Icon name="pin" size={11} stroke={2.2} class="text-accent" />{/if}
                  <span class="list-title truncate flex-1" class:is-untitled={notes.untitled(n)} dir={dirOf(notes.title(n))}>{@html notes.highlight(notes.title(n))}</span>
                  {#if !n.plain}<span class="md-badge" title="Markdown - reads rendered">MD</span>{/if}
                </div>
                <div class="list-snippet truncate mt-0.5" dir={dirOf(n.body)}>{@html notes.snippet(n)}</div>
                <div class="list-meta mt-1 flex items-center gap-1.5">
                  <span>{fmtDate(n.updated_at)}</span>
                  {#if n.source_response_id}<span title="From a response"><Icon name="responses" size={10} /></span>{/if}
                  {#if n.author === 'claude'}<span title="Written by a Claude Code session, through Sijil's MCP server"><Icon name="claude" size={10} /></span>{/if}
                  {#if !g.head && n.folder_name}
                    <span class="inline-flex items-center gap-1"><span>·</span><Icon name="folder" size={10} /><span>{n.folder_name}</span></span>
                  {/if}
                  {#if notes.global && n.project_name}<span>· {n.project_name}</span>{/if}
                  <span class="item-num ml-auto" title="note:{n.id} - the number a Claude Code session calls it by">#{n.id}</span>
                </div>
              </button>
            {/each}
            {#if g.folder && !g.items.length}
              <div class="px-3 py-1.5 text-[11.5px] text-ink-4">Empty. Drag a note here, or press <b>+</b>.</div>
            {/if}
          </div>
        {/if}
      </div>
    {/each}
    {#if !notes.loading && !notes.shown.length && (notes.view !== 'all' || app.searching || !app.overview.folders.length)}
      <div class="empty py-14!">
        <div class="badge w-11! h-11!"><Icon name={app.searching ? 'search' : 'note'} size={20} /></div>
        <div class="text-[13px] font-semibold text-ink-1">
          {app.searching ? 'No note matches' : notes.view === 'archived' ? 'Nothing archived' : notes.view === 'all' ? 'No notes here yet' : 'No note like that'}
        </div>
        {#if !app.searching && notes.view === 'all'}
          <div class="text-[12px] leading-relaxed">Commands you run, facts you must not forget, a pasted log. Or select text in a response and choose <b>Note</b>.</div>
        {/if}
      </div>
    {/if}
  </div>
</aside>
{/if}

<style>
  .md-badge {
    font-size: 9px; font-weight: 700; letter-spacing: .04em;
    padding: 0 4px; border-radius: 4px; line-height: 14px;
    color: rgb(var(--text-4)); box-shadow: inset 0 0 0 1px rgb(var(--line-2));
  }
  :global(.list-item.is-picked) { box-shadow: inset 0 0 0 1.5px rgb(var(--accent) / .55); }
  :global(.list-item.is-kb), :global(.note-head.is-kb) { box-shadow: inset 0 0 0 1.5px rgb(var(--accent) / .45); }
</style>
