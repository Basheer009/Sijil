<!--
  The Media tab: pictures pasted from any tab, dropped from Explorer, taken
  from the screenshot inbox - or filed by the sync beside the response whose
  prompt showed them to Claude.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import type { Anchor } from '$lib/types';
  import { dirOf, fmtDate, shortPath } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { media, mediaTitle, inboxSrc, type MediaItem, type MediaView } from './store.svelte';

  const groups = $derived(media.groups);
  const shown = $derived(media.inboxShown);
  const elsewhere = $derived(media.inboxElsewhere);
  const tile = $derived(['s', 'm', 'l'].includes(app.settings.media_tile) ? app.settings.media_tile : 'm');

  const VIEWS: { key: MediaView; label: string; icon: string; title: string }[] = [
    { key: 'claude', label: 'Shown to Claude', icon: 'responses', title: 'Images you pasted into a Claude Code prompt - each opens the answer it got' },
    { key: 'screenshots', label: 'Screenshots', icon: 'camera', title: 'Taken from your Screenshots folder' },
    { key: 'pinned', label: 'Pinned', icon: 'pin', title: 'Pinned to the top of Media' },
  ];

  /* What a tile's menu is about, held in plain variables. A menu row closes
   * the menu before it runs, and a `{@const m = app.menu.item}` read inside
   * the handler after that is recomputed from a menu that is now null. */
  let target: MediaItem = $state.raw(null as unknown as MediaItem);
  let targetAt = $state.raw<Anchor>({ left: 0, right: 0, top: 0, bottom: 0 });

  function tileMenu(e: MouseEvent, m: MediaItem) {
    target = m;
    app.openContextMenu('media-tile', e, m);
    targetAt = app.menu!.anchor;
  }

  /** "Move to…" opens a second menu where the first one was. */
  function openMove() {
    app.menu = { id: 'media-move', anchor: targetAt, item: target };
  }

  // The places a picture can go: General, then every project.
  const places = $derived([{ id: 0, name: 'General', color: 'tan' }, ...app.projects]);
</script>

<!-- A drop on the tab is ours: `dropped` prevents the default, so the
     window's own drop handler leaves it alone. -->
<div class="flex-1 min-h-0 flex flex-col relative" role="region" aria-label="Media"
     ondragenter={e => media.dragEnter(e)}
     ondragover={e => { if ([...(e.dataTransfer?.types || [])].includes('Files')) e.preventDefault(); }}
     ondragleave={() => media.dragLeave()}
     ondrop={e => media.dropped(e)}>
  <div class="px-6 h-12 flex items-center gap-2 border-b border-line shrink-0">
    <div class="seg p-[2px]!">
      <button class:is-on={!media.view} onclick={() => { media.view = ''; media.load(); }}>
        All{#if media.counts.all}<span class="n">{media.counts.all}</span>{/if}</button>
      {#each VIEWS as v (v.key)}
        {#if v.key !== 'pinned' || media.counts.pinned || media.view === 'pinned'}
          <button class:is-on={media.view === v.key} title={v.title} onclick={() => media.setView(v.key)}>
            <Icon name={v.icon} size={13} />{v.label}{#if media.counts[v.key]}<span class="n">{media.counts[v.key]}</span>{/if}</button>
        {/if}
      {/each}
    </div>
    {#if media.loading || media.busy}<span class="spinner"></span>{/if}
    <span class="flex-1"></span>
    <div class="seg p-[2px]!" title="Tile size">
      {#each ['s', 'm', 'l'] as z (z)}
        <button class:is-on={tile === z} onclick={() => app.setSetting('media_tile', z)}>{z.toUpperCase()}</button>
      {/each}
    </div>
    <button class="btn btn-sm" onclick={() => media.pasteImage()} title="Add the image on the clipboard - or just press Ctrl+V anywhere">
      <Icon name="paste" size={14} />Paste</button>
    <button class="btn btn-sm" onclick={() => media.addFiles()}><Icon name="plus" size={14} />Add images…</button>
    <button class="icon-btn" data-menu title="The screenshot folder" onclick={e => app.openMenu('media-more', e)}>
      <Icon name="more" size={16} /></button>
  </div>

  <div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
    <!-- New screenshots, waiting: what Win+Shift+S saved since the inbox was
         last cleared, that no place has yet. -->
    {#if (shown.length || elsewhere) && !app.searching}
      <div class="inbox">
        <div class="flex items-center gap-2" class:mb-2.5={media.inboxOpen}>
          <button class="flex items-center gap-1.5 text-[12.5px] font-semibold text-ink-2 hover:text-ink-1"
                  onclick={() => (media.inboxOpen = !media.inboxOpen)}>
            <Icon name="chevronRight" size={11} stroke={2.4} class="fold-chev {media.inboxOpen ? 'is-open' : ''}" />
            <Icon name="camera" size={14} class="text-accent" />
            <span>{shown.length} new screenshot{shown.length === 1 ? '' : 's'}</span>
          </button>
          <button class="text-[11.5px] text-ink-4 hover:text-ink-2 truncate mono min-w-0" data-menu
                  title="Images in this folder from the last 14 days that no project has yet. Click to choose another folder."
                  onclick={e => app.openMenu('media-more', e)}>{shortPath(media.inboxFolder)}</button>
          {#if elsewhere}
            <button class="chip chip-quiet shrink-0" onclick={() => (media.inboxAll = !media.inboxAll)}
                    title={media.inboxAll ? 'Hide the ones already filed in another project' : 'Show the ones already filed in another project too'}>
              {media.inboxAll ? `Hide ${elsewhere} filed elsewhere` : `+ ${elsewhere} filed elsewhere`}</button>
          {/if}
          <span class="flex-1"></span>
          {#if shown.length}
            <button class="btn btn-sm btn-accent shrink-0" onclick={() => media.fileInbox(shown)}>Add all to {app.placeName(app.pid)}</button>
          {/if}
          <button class="btn btn-sm btn-ghost shrink-0" onclick={() => media.clearInbox()} title="Hide these; new screenshots still show up">Clear</button>
        </div>
        {#if media.inboxOpen}
          <div class="inbox-row thin-scroll">
            {#each shown as s (s.path)}
              <div class="inbox-shot group" class:is-filed={s.filed?.length} role="button" tabindex="0" title={s.name}
                   onclick={() => media.openShot(s)} onkeydown={e => { if (e.key === 'Enter') media.openShot(s); }}>
                <img src={inboxSrc(s)} alt="" loading="lazy" draggable="false">
                <div class="inbox-meta">
                  {#if s.filed?.length}<span class="inbox-where">In {media.inboxWhere(s)}</span>{:else}<span>{fmtDate(s.at)}</span>{/if}
                </div>
                <button class="inbox-add" onclick={e => { e.stopPropagation(); media.fileInbox([s]); }}>
                  <Icon name="plus" size={13} stroke={2.4} />Add</button>
              </div>
            {/each}
            {#if !shown.length}
              <div class="text-[12px] text-ink-4 px-1 py-2">Every new screenshot is filed somewhere already.</div>
            {/if}
          </div>
        {/if}
      </div>
    {/if}

    <div class="px-6 pb-16" class:pt-2={media.inbox.length && !app.searching} class:pt-5={!(media.inbox.length && !app.searching)}>
      {#each groups as g (g.key)}
        <div class="mb-6">
          <div class="flex items-baseline gap-2 mb-2.5">
            {#if g.key === 'pinned'}<Icon name="pin" size={13} stroke={2.2} class="text-accent self-center" />{/if}
            <span class="text-[13px] font-semibold text-ink-1">{g.label}</span>
            <span class="text-[11.5px] text-ink-4">{g.hint}</span>
            <span class="text-[11.5px] text-ink-4 tabular-nums">· {g.items.length}</span>
          </div>
          <div class="media-grid size-{tile}">
            {#each g.items as m (m.id)}
              {@const title = mediaTitle(m)}
              <button class="tile" id="media-{m.id}" title={title} class:is-menu={app.menu?.id?.startsWith('media-') && app.menu.item?.id === m.id}
                      onclick={() => media.open(m.id)}
                      oncontextmenu={e => tileMenu(e, m)}>
                <div class="tile-img"><img src="/api/media/{m.id}/thumb" alt="" loading="lazy" draggable="false"></div>
                <div class="tile-foot">
                  <span class="truncate" dir={dirOf(title)}>{title}</span>
                  <span class="flex-1"></span>
                  {#if m.response_count}
                    <span class="tile-badge" title="Shown to Claude - opens the answer"><Icon name="responses" size={11} />{m.response_count}</span>
                  {/if}
                  {#if m.todo_count}
                    <span class="tile-badge" title="Linked todos"><Icon name="todo" size={11} />{m.todo_count}</span>
                  {/if}
                  {#if m.pinned}<Icon name="pin" size={11} stroke={2.2} class="text-accent" />{/if}
                </div>
              </button>
            {/each}
          </div>
        </div>
      {/each}

      {#if !media.loading && !media.items.length}
        <div class="empty py-16!">
          <div class="badge"><Icon name={app.searching ? 'search' : 'image'} size={24} /></div>
          <div class="text-[15px] font-semibold text-ink-1">
            {app.searching ? 'No image matches' : media.view ? 'Nothing in this view' : `Screenshots and images for ${app.placeName(app.pid)}`}
          </div>
          {#if !app.searching && !media.view}
            <div class="media-ways">
              <div><kbd>Ctrl</kbd>+<kbd>V</kbd><span>Paste a screenshot - from any tab</span></div>
              <div><Icon name="upload" size={15} /><span>Drop image files here</span></div>
              <div><Icon name="responses" size={15} /><span>Images you paste into Claude Code land here, linked to the answer</span></div>
            </div>
          {/if}
        </div>
      {/if}
    </div>
  </div>

  {#if media.drop}
    <div class="drop-veil">
      <div class="drop-card">
        <Icon name="upload" size={26} class="text-accent" />
        <div class="text-[15px] font-semibold text-ink-1">Drop to add to {app.placeName(app.pid)}</div>
      </div>
    </div>
  {/if}
</div>

<!-- A tile's own right-click menu: everything the viewer offers, without
     opening it. -->
{#if app.menu?.id === 'media-tile'}
  {@const m = target}
  <Menu anchor={targetAt} width={232}>
    <MenuItem icon="eye" label="Look at it" onclick={() => media.open(m.id)} />
    <div class="menu-sep"></div>
    <MenuItem icon="copy" label="Copy image" onclick={() => media.copyImage(m)} />
    <MenuItem icon="code" label="Copy as markdown" title="The line that shows this image in any note" onclick={() => media.copyMarkdown(m)} />
    <MenuItem icon="file" label="Copy path" title="The stored file's path - give it to Claude Code to read" onclick={() => media.copyPath(m)} />
    <div class="menu-sep"></div>
    <MenuItem icon="external" label="Open" onclick={() => media.openFile(m)} />
    <MenuItem icon="folderOpen" label="Show in Explorer" onclick={() => media.showFile(m)} />
    <div class="menu-sep"></div>
    <MenuItem icon="note" label="Make a note with it" onclick={() => media.noteFrom(m)} />
    <MenuItem icon="todo" label="Make a todo about it" onclick={() => media.todoFrom(m)} />
    <MenuItem icon="pin" label={m.pinned ? 'Unpin' : 'Pin to the top'} onclick={() => media.togglePin(m)} />
    <MenuItem icon="move" label="Move to…" onclick={openMove} />
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Delete" danger onclick={() => media.remove(m)} />
  </Menu>
{/if}

{#if app.menu?.id === 'media-move'}
  {@const m = target}
  <Menu anchor={targetAt} width={232}>
    <div class="px-3 pt-1.5 pb-1 text-[11px] font-semibold uppercase tracking-wide text-ink-4">Move to</div>
    {#each places as p (p.id)}
      {@const here = (m.project_id || 0) === p.id}
      <MenuItem disabled={here} onclick={() => media.move(m, p.id)}>
        <span class="dot" style="--c: var(--c-{p.color || 'tan'})"></span>
        <span class="truncate">{p.name}</span>
        {#if here}<span class="menu-key">here</span>{/if}
      </MenuItem>
    {/each}
  </Menu>
{/if}

{#if app.menu?.id === 'media-more'}
  <Menu anchor={app.menu?.anchor ?? targetAt} width={300}>
    <div class="px-3 pt-1.5 pb-2">
      <div class="text-[11px] font-semibold uppercase tracking-wide text-ink-4">Screenshots folder</div>
      <div class="mono text-[11.5px] text-ink-2 truncate mt-1" title={media.folderLabel}>{media.folderLabel}</div>
      <div class="text-[11.5px] text-ink-4 mt-1 leading-snug">The inbox offers images saved here in the last 14 days.</div>
    </div>
    <div class="menu-sep"></div>
    <MenuItem icon="folder" label="Choose another folder…" onclick={() => media.pickFolder()} />
    {#if app.settings.screenshots_dir}
      <MenuItem icon="undo" label="Back to Windows' Screenshots folder" onclick={() => app.setSetting('screenshots_dir', '')} />
    {/if}
    {#if media.inboxFolder}
      <MenuItem icon="folderOpen" label="Show it in Explorer" onclick={() => app.reveal(media.inboxFolder)} />
    {/if}
  </Menu>
{/if}

<style>
  /* The tile a right-click menu is about keeps its hover ring while the
     menu is open: the pointer has moved off it onto the menu. */
  .tile.is-menu { border-color: rgb(var(--accent) / .55); }
  /* A tall capture overflowed its tile and sat on the title (v2 too): an
     auto-sized grid row gives `max-height: 100%` nothing to resolve
     against. A fixed track does. */
  .tile-img { grid-template: minmax(0, 1fr) / minmax(0, 1fr); overflow: hidden; }
</style>
