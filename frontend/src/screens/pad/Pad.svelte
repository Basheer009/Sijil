<!--
  The Scratchpad tab: each session's scratchpad as a tree - its top-level
  files, and any folder opened to any depth - and the one picked: text in a
  read-only editor (coloured by its language), a picture, a folder's
  contents, or a card for anything Sijil does not read in place.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { fmtBytes, fmtDate, fmtFull, fmtNum, dirOf } from '$lib/format';
  import { renderBody } from '$lib/render';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import Editor from '../../editor/Editor.svelte';
  import { langOf } from '../../editor/languages';
  import { pad, padFresh, tallyLabel, type PadFile, type PadGroup } from './store.svelte';

  const f = $derived(pad.file);
  const lang = $derived(f ? langOf(f.name) : null);
  const inside = $derived(f?.kind === 'dir' ? pad.contents(f) : undefined);
  const tops = $derived(pad.items.filter(x => !x.deep).length);

  function onEmptyClick(e: MouseEvent) {
    if ((e.target as HTMLElement).closest('button, a, input, label, select, [data-nav]')) return;
    if (pad.sel) pad.open(null);
  }

  /** The chevron opens and closes; the rest of the row picks. */
  function rowClick(e: MouseEvent, x: PadFile) {
    if (x.kind === 'dir' && (e.target as HTMLElement).closest('.twist')) pad.toggle(x);
    else pad.click(x);
  }

  /** One of a folder's things picked from its card: shown in the list too. */
  async function pick(dir: PadFile, x: PadFile) {
    await pad.expand(dir);
    await pad.open(x);
    document.querySelector(`[data-nav="${CSS.escape(`p:${x.path}`)}"]`)?.scrollIntoView({ block: 'nearest' });
  }

  function insideLabel(items: PadFile[], total: number) {
    if (total > items.length) return `${fmtNum(total)} things`;
    const dirs = items.filter(x => x.kind === 'dir').length;
    const files = items.length - dirs;
    if (!items.length) return 'Nothing';
    return [files && `${fmtNum(files)} file${files === 1 ? '' : 's'}`, dirs && `${fmtNum(dirs)} folder${dirs === 1 ? '' : 's'}`].filter(Boolean).join(', ');
  }
</script>

<div class="flex-1 min-h-0 flex">
  <aside class="w-[330px] shrink-0 border-r border-line flex flex-col min-h-0 bg-surface-0">
    <div class="p-3 pb-2.5 flex items-center gap-2 border-b border-line">
      <div class="seg">
        <button class:is-on={pad.view === 'all'} onclick={() => (pad.view = 'all')}>All <span class="n">{pad.counts.fresh + pad.counts.kept}</span></button>
        <button class:is-on={pad.view === 'kept'} onclick={() => (pad.view = 'kept')}><Icon name="check" size={12} stroke={2.4} />Kept <span class="n">{pad.counts.kept}</span></button>
      </div>
      <span class="flex-1"></span>
      {#if pad.counts.skipped}
        <label class="flex items-center gap-1.5 text-[11.5px] text-ink-3 cursor-pointer select-none" title="Show the files you skipped">
          <input type="checkbox" class="w-3 h-3" bind:checked={pad.skipped}> skipped {pad.counts.skipped}
        </label>
      {/if}
      {#if pad.groups.length > 1}
        <button class="icon-btn w-7! h-7!" onclick={() => pad.foldAll()} title={pad.allFolded ? 'Open every session' : 'Fold every session'}>
          <Icon name={pad.allFolded ? 'chevronDown' : 'chevronUp'} size={14} /></button>
      {/if}
      <button class="icon-btn w-7! h-7!" onclick={() => pad.load()} title="Look again"><Icon name="refresh" size={14} class={pad.loading ? 'animate-spin' : ''} /></button>
    </div>
    <div class="flex-1 min-h-0 overflow-y-auto thin-scroll p-2" role="presentation" onclick={onEmptyClick}>
      {#each pad.groups as g (g.key)}
        <div class="mb-1">
          <div class="group relative">
            <button class="note-head h-auto! min-h-[30px] py-1!" class:is-kb={pad.at === `d:${g.key}`} data-nav="d:{g.key}" onclick={() => pad.toggleFold(g.key)}
                    oncontextmenu={e => app.openContextMenu('pad-group', e, g)} title="Session {g.key} - click to fold">
              <span class="ico text-ink-4 fold-chev" class:is-open={!g.folded}><Icon name="chevronRight" size={11} stroke={2.4} /></span>
              <Icon name={g.folded ? 'folder' : 'folderOpen'} size={14} class="text-tone-amber shrink-0" />
              <span class="flex-1 min-w-0 text-start">
                <span class="block truncate">{g.title}</span>
                <span class="block text-[10.5px] font-normal text-ink-4 truncate tabular-nums" title="Newest file changed {fmtFull(g.at)} - sessions are listed newest first">
                  {fmtDate(g.at)} · {fmtNum(g.items.length)} at the top{g.fresh ? ` · ${g.fresh} new` : ''}{g.kept ? ` · ${g.kept} kept` : ''}
                </span>
                {#if pad.tallies[g.key] && pad.view === 'all'}
                  <span class="block text-[10.5px] font-normal text-ink-4 truncate tabular-nums">{tallyLabel(pad.tallies[g.key])}</span>
                {/if}
              </span>
            </button>
            <div class="absolute right-1 top-[6px] hidden group-hover:flex items-center gap-0.5 bg-surface-0 rounded-md">
              {#if pad.keepable(g).length}
                <button class="icon-btn w-6! h-6!" title="Keep everything in this session - every file and folder, every level - copied into Sijil" onclick={e => { e.stopPropagation(); pad.keepGroup(g); }}>
                  <Icon name="check" size={13} stroke={2.4} class="text-tone-sage" /></button>
              {/if}
              {#if g.fresh}
                <button class="icon-btn w-6! h-6!" title="Skip every new file in this session" onclick={e => { e.stopPropagation(); pad.skipGroup(g); }}>
                  <Icon name="x" size={12} stroke={2.2} /></button>
              {/if}
            </div>
          </div>
          {#if !g.folded}
            <!-- One flat run of rows, each with its depth; the guide lines
                 are drawn by the row from its depth. -->
            <div class="flex flex-col">
              {#each pad.nodes(g) as n (n.key)}
                {#if n.type === 'item'}
                  {@const x = n.item!}
                  {@const where = n.depth === 1 ? pad.where(x) : ''}
                  <button class="node" class:is-active={pad.sel === x.path} class:is-dir={x.kind === 'dir'} class:is-skipped={x.state === 'skipped'}
                          style:--depth={n.depth} onclick={e => rowClick(e, x)} oncontextmenu={e => app.openContextMenu('pad-file', e, x)}
                          data-nav={n.key} title={x.path}>
                    <span class="twist">
                      {#if x.kind === 'dir'}<span class="fold-chev" class:is-open={pad.isOpen(x)}><Icon name="chevronRight" size={11} stroke={2.4} /></span>{/if}
                    </span>
                    {#if x.kind === 'image'}
                      <img class="thumb" src={pad.url(x)} alt="" loading="lazy" draggable="false">
                    {:else}
                      <span class="glyph" class:text-tone-amber={x.kind === 'dir'}><Icon name={pad.icon(x)} size={13} /></span>
                    {/if}
                    <span class="name">{x.name}</span>
                    {#if where}<span class="where" title="Kept from {where}/ - its folder is gone">{where}/</span>{/if}
                    {#if x.state === 'kept'}
                      <span class="shrink-0" title={x.gone ? 'Kept - the original is gone, Sijil has the copy' : 'Kept'}><Icon name="check" size={12} stroke={2.6} class="text-tone-sage" /></span>
                    {/if}
                    {#if padFresh(x)}<span class="pad-new" title="New - not kept or skipped yet"></span>{/if}
                    <span class="size">{pad.meta(x)}</span>
                  </button>
                {:else if n.type === 'more'}
                  <button class="node is-more" style:--depth={n.depth} onclick={() => pad.loadMore(n.dir!)}
                          title="This folder is big - Sijil read the first part of it">
                    <span class="twist"></span><Icon name="chevronDown" size={12} />
                    <span class="name">Show {fmtNum(Math.min(n.more!, 5000))} more{n.more! > 5000 ? ` of ${fmtNum(n.more!)}` : ''}</span>
                  </button>
                {:else}
                  <div class="node is-note" class:is-error={n.type === 'error'} style:--depth={n.depth}>
                    <span class="twist"></span>
                    {#if n.type === 'loading'}<span class="spinner w-3! h-3!"></span>Reading…
                    {:else if n.type === 'empty'}Empty folder
                    {:else}<span class="truncate" title={n.text}>{n.text}</span>{/if}
                  </div>
                {/if}
              {/each}
            </div>
          {/if}
        </div>
      {/each}
      {#if !pad.loading && !pad.list.length}
        <div class="empty py-14!">
          <div class="badge w-11! h-11!"><Icon name="sparkle" size={20} /></div>
          <div class="text-[13px] font-semibold text-ink-1">{pad.view === 'kept' ? 'Nothing kept yet' : 'Nothing in the scratchpads'}</div>
          <div class="text-[12px] leading-relaxed px-3">Files Claude writes in this project's session scratchpads - reports, scripts, screenshots - show up here. Windows clears them in time; keep the ones worth keeping.</div>
        </div>
      {/if}
    </div>
    {#if tops || pad.counts.fresh}
      <div class="px-2 h-10 border-t border-line flex items-center gap-2">
        <span class="text-[11px] text-ink-4 pl-1 truncate tabular-nums" title="What Claude left at the top of these scratchpads, and everything below">
          {fmtNum(tops)} at the top{pad.total ? ` · ${tallyLabel(pad.total)}` : ''}</span>
        <span class="flex-1"></span>
        {#if pad.counts.fresh}
          <button class="btn btn-ghost btn-sm text-ink-4! shrink-0" onclick={() => pad.skipAll()} title="Stop offering every new file - they are left where they are">Skip {pad.counts.fresh} new</button>
        {/if}
      </div>
    {/if}
  </aside>

  <div class="flex-1 min-w-0 flex flex-col min-h-0 bg-surface-1">
    {#if f}
      <div class="h-11 px-3 flex items-center gap-1.5 border-b border-line shrink-0">
        <Icon name={pad.icon(f)} size={15} class="shrink-0 {f.kind === 'dir' ? 'text-tone-amber' : 'text-ink-4'}" />
        <span class="font-semibold mono text-[13px] truncate shrink-0 max-w-[45%]">{f.name}</span>
        {#if f.kind === 'text' && lang?.label}<span class="chip chip-quiet h-[20px]! shrink-0">{lang.label}</span>{/if}
        <span class="text-[11.5px] text-ink-4 truncate" title="Changed {fmtFull(f.mtime)}">
          {fmtDate(f.mtime)}{f.kind === 'dir' ? '' : ` · ${fmtBytes(f.bytes)}`}{pad.where(f) ? ` · in ${pad.where(f)}/` : ''}{f.session_title ? ` · ${f.session_title}` : ''}
        </span>
        <span class="flex-1"></span>
        {#if f.kind === 'dir' || f.kind === 'file'}
          <button class="btn btn-sm" onclick={() => pad.openOutside()} title={f.kind === 'dir' ? 'Open the folder in Explorer' : 'Open it in the app Windows uses for it'}>
            <Icon name="external" size={13} />Open</button>
        {/if}
        {#if f.state !== 'kept'}
          <button class="btn btn-accent btn-sm" onclick={() => pad.keep()}
                  title={f.kind === 'dir' ? 'Copy the folder - everything in it, every level - into Sijil  (K)' : 'Copy it, as it is, into Sijil - it stays here after Windows clears the scratchpad  (K)'}>
            <Icon name="check" size={13} stroke={2.4} />{f.kind === 'dir' ? 'Keep all of it' : 'Keep'}</button>
        {:else if f.kind === 'dir' && !f.gone}
          <button class="btn btn-sm" onclick={() => pad.keep()} title="Copy over what changed in the folder since it was kept  (K)">
            <Icon name="refresh" size={13} />Update copy</button>
        {/if}
        {#if f.state === 'kept'}
          <span class="chip h-[24px]!" style="--c: var(--c-sage)" title={f.gone ? "The original is gone; this is Sijil's copy" : 'Sijil has its own copy'}>
            <Icon name="check" size={12} stroke={2.4} />Kept</span>
        {/if}
        {#if padFresh(f)}
          <button class="btn btn-sm" onclick={() => pad.skip()} title="Stop offering it - the file is left alone"><Icon name="x" size={12} stroke={2.2} />Skip</button>
        {/if}
        <span class="w-px h-4 bg-line mx-0.5"></span>
        {#if pad.isMarkdown}
          <div class="seg p-[2px]!">
            <button class:is-on={!pad.mdSource} onclick={() => (pad.mdSource = false)}><Icon name="eye" size={13} />Read</button>
            <button class:is-on={pad.mdSource} onclick={() => (pad.mdSource = true)}><Icon name="code" size={13} />Source</button>
          </div>
        {/if}
        {#if f.kind === 'text'}
          <button class="icon-btn" onclick={() => app.copyText(pad.text, 'File copied.')} title="Copy the text"><Icon name="copy" size={15} /></button>
        {/if}
        <button class="icon-btn" onclick={() => pad.copyPath()} title="Copy its path - Sijil's copy once kept"><Icon name="file" size={15} /></button>
        <button class="icon-btn" onclick={() => pad.reveal()} title="Show it in Explorer"><Icon name="folderOpen" size={15} /></button>
        <button class="icon-btn" data-menu onclick={e => app.openMenu('pad-file', e, f)} title="More"><Icon name="more" size={16} /></button>
      </div>
    {/if}

    {#if f?.kind === 'text'}
      {#if pad.isMarkdown && !pad.mdSource}
        <div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
          <div class="prose read-col mx-auto px-8 py-6" dir={dirOf(pad.text.slice(0, 600))}>{@html renderBody(pad.text)}</div>
        </div>
      {:else}
        <Editor docKey="pad:{f.path}" text={pad.text} readOnly lineNumbers lang={lang?.key || 'text'}
                wrap={!!app.setting('note_wrap')} fontSize={app.setting('scratch_font_size') || 13} class="flex-1 min-h-0 pad-editor" />
      {/if}
    {:else if f?.kind === 'image'}
      <div class="flex-1 min-h-0 relative">
        <img class="absolute inset-0 m-auto max-w-[calc(100%-48px)] max-h-[calc(100%-48px)] object-contain rounded-lg shadow-lg" src={pad.url(f)} alt="">
      </div>
    {:else if f?.kind === 'dir'}
      <!-- A folder: what it holds, and how much is below it. -->
      <div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
        <div class="read-col mx-auto px-8 py-6 flex flex-col gap-4">
          <div class="facts">
            <div class="fact">
              <div class="label">Inside</div>
              <div class="v">{inside && !inside.loading ? insideLabel(inside.items, inside.total) : '…'}</div>
            </div>
            <div class="fact">
              <div class="label">In all, every level</div>
              <div class="v">{pad.dirTally.path === f.path && pad.dirTally.t ? tallyLabel(pad.dirTally.t, '') : 'Counting…'}</div>
            </div>
            <div class="fact">
              <div class="label">Size</div>
              <div class="v">{pad.dirTally.path === f.path && pad.dirTally.t ? `${fmtBytes(pad.dirTally.t.bytes)}${pad.dirTally.t.capped ? '+' : ''}` : '…'}</div>
            </div>
          </div>
          {#if f.link}
            <div class="text-[12px] text-ink-3">A link Claude made to another folder. Sijil opens it only while it leads somewhere inside the scratchpads.</div>
          {/if}
          {#if inside?.error}
            <div class="text-[12.5px] text-tone-rose">{inside.error}</div>
          {:else if inside && inside.items.length}
            <div class="table">
              {#each inside.items.slice(0, 200) as x (x.path)}
                <button class="trow" onclick={() => pick(f, x)} ondblclick={() => x.kind === 'dir' && pad.click(x)}
                        oncontextmenu={e => app.openContextMenu('pad-file', e, x)} title={x.kind === 'dir' ? 'Click to show it in the list, double-click to go in' : x.name}>
                  {#if x.kind === 'image'}
                    <img class="thumb" src={pad.url(x)} alt="" loading="lazy" draggable="false">
                  {:else}
                    <span class="glyph" class:text-tone-amber={x.kind === 'dir'}><Icon name={pad.icon(x)} size={13} /></span>
                  {/if}
                  <span class="name">{x.name}</span>
                  {#if x.state === 'kept'}<Icon name="check" size={12} stroke={2.6} class="text-tone-sage shrink-0" />{/if}
                  <span class="size w-[70px]">{x.kind === 'dir' ? (pad.meta(x) ? `${pad.meta(x)} inside` : 'folder') : fmtBytes(x.bytes)}</span>
                  <span class="size w-[96px]">{fmtDate(x.mtime)}</span>
                </button>
              {/each}
              {#if inside.total > 200}
                <div class="px-3 py-2 text-[11.5px] text-ink-4">and {fmtNum(inside.total - 200)} more - open the folder in the list to see them all.</div>
              {/if}
            </div>
          {:else if inside && !inside.loading}
            <div class="text-[12.5px] text-ink-4">An empty folder.</div>
          {/if}
        </div>
      </div>
    {:else if f}
      <!-- Anything Sijil does not read in place: a spreadsheet, an archive.
           Named, sized, and opened in its own app. -->
      <div class="empty flex-1">
        <div class="badge"><Icon name={pad.icon(f)} size={24} /></div>
        <div class="text-[15px] font-semibold text-ink-1 mono">{f.name}</div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">{pad.note(f)}</div>
        <div class="flex gap-2 mt-1">
          <button class="btn btn-accent" onclick={() => pad.openOutside()}><Icon name="external" size={14} />Open</button>
          <button class="btn" onclick={() => pad.reveal()}><Icon name="folderOpen" size={14} />Show in Explorer</button>
        </div>
      </div>
    {:else}
      <div class="empty flex-1">
        <div class="badge"><Icon name="sparkle" size={24} /></div>
        <div class="text-[15px] font-semibold text-ink-1">Claude's scratchpad</div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">Pick a file to read it. <kbd>↑</kbd> <kbd>↓</kbd> step through them, <kbd>→</kbd> opens a folder, <kbd>K</kbd> keeps a file or a whole folder.</div>
      </div>
    {/if}
  </div>
</div>

{#if app.menu?.id === 'pad-file'}
  {@const x = app.menu.item as PadFile}
  <Menu anchor={app.menu.anchor} width={240}>
    {#if x.kind === 'dir'}
      <MenuItem icon={pad.isOpen(x) ? 'collapse' : 'expand'} label={pad.isOpen(x) ? 'Close in the list' : 'Open in the list'} onclick={() => pad.toggle(x)} />
    {/if}
    {#if x.kind !== 'text' && x.kind !== 'image'}
      <MenuItem icon="external" label={x.kind === 'dir' ? 'Open in Explorer' : 'Open in its app'} onclick={() => pad.openOutside(x)} />
    {/if}
    {#if x.state !== 'kept'}<MenuItem icon="check" label={x.kind === 'dir' ? 'Keep all of it' : 'Keep'} keys="K" onclick={() => pad.keep(x)} />
    {:else if x.kind === 'dir' && !x.gone}<MenuItem icon="refresh" label="Update Sijil's copy" onclick={() => pad.keep(x)} />{/if}
    {#if padFresh(x)}<MenuItem icon="x" label="Skip" onclick={() => pad.skip(x)} />{/if}
    {#if x.kind === 'text'}<MenuItem icon="note" label="Copy into a note" onclick={() => pad.toNote(x)} />{/if}
    {#if x.kind === 'image'}<MenuItem icon="image" label="Add to Media" onclick={() => pad.toMedia(x)} />{/if}
    <MenuItem icon="file" label="Copy path" onclick={() => pad.copyPath(x)} />
    {#if x.kind !== 'dir'}<MenuItem icon="folderOpen" label="Show in Explorer" onclick={() => pad.reveal(x)} />{/if}
    {#if x.state}
      <div class="menu-sep"></div>
      <MenuItem icon={x.state === 'kept' ? 'trash' : 'refresh'} danger={x.state === 'kept'}
                label={x.state === 'kept' ? "Remove Sijil's copy" : 'Offer it again'} onclick={() => pad.undo(x)} />
    {/if}
  </Menu>
{/if}

{#if app.menu?.id === 'pad-group'}
  {@const g = app.menu.item as PadGroup}
  <Menu anchor={app.menu.anchor} width={230}>
    <MenuItem icon="check" label="Keep everything in it" disabled={!pad.keepable(g).length} onclick={() => pad.keepGroup(g)} />
    <MenuItem icon="x" label="Skip all new" disabled={!g.fresh} onclick={() => pad.skipGroup(g)} />
    <div class="menu-sep"></div>
    {#if pad.padDir(g)}<MenuItem icon="folderOpen" label="Open in Explorer" onclick={() => app.reveal(pad.padDir(g))} />{/if}
    <MenuItem icon={g.folded ? 'unfold' : 'fold'} label={g.folded ? 'Unfold' : 'Fold'} onclick={() => pad.toggleFold(g.key)} />
  </Menu>
{/if}

<style>
  /* A row of the tree. Its indent is its depth; the guide lines - one per
     level above it, under each parent's chevron - are its own background, so
     a flat run of rows draws an unbroken tree. 13px is the centre of the
     session heading's chevron; each level is 16px. */
  .node {
    position: relative; display: flex; align-items: center; gap: 6px;
    width: 100%; height: 26px; padding-inline: calc(6px + var(--depth) * 16px) 8px;
    border-radius: 6px; text-align: start; font-size: 12px; color: rgb(var(--text-2));
    cursor: pointer; user-select: none;
    transition: background-color .1s, color .1s;
  }
  .node::before {
    content: ''; position: absolute; inset-block: 0; inset-inline-start: 0; width: calc(var(--depth) * 16px);
    background: repeating-linear-gradient(to right, transparent 0 13px, rgb(var(--line)) 13px 14px, transparent 14px 16px);
    pointer-events: none;
  }
  .node:hover { background: rgb(var(--surface-2)); color: rgb(var(--text-1)); }
  .node.is-active { background: rgb(var(--surface-3)); color: rgb(var(--text-1)); }
  .node.is-active .name { font-weight: 600; }
  .node.is-skipped { opacity: .55; }
  .node.is-dir .name { color: rgb(var(--text-1)); }
  .node.is-note { cursor: default; color: rgb(var(--text-4)); font-style: italic; font-size: 11.5px; }
  .node.is-note:hover { background: none; }
  .node.is-error { color: rgb(var(--c-rose)); font-style: normal; }
  .node.is-more { color: rgb(var(--accent)); font-size: 11.5px; font-weight: 600; }
  .twist { width: 14px; flex-shrink: 0; display: inline-flex; justify-content: center; color: rgb(var(--text-4)); }
  .node.is-dir .twist:hover { color: rgb(var(--text-1)); }
  .glyph { width: 16px; flex-shrink: 0; display: inline-flex; justify-content: center; color: rgb(var(--text-4)); }
  .thumb { width: 16px; height: 16px; object-fit: cover; border-radius: 3px; flex-shrink: 0; background: rgb(var(--surface-3)); }
  .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    font-family: Consolas, 'Cascadia Mono', monospace; font-size: 12px; }
  .where { flex-shrink: 1; min-width: 0; max-width: 40%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    font-family: Consolas, 'Cascadia Mono', monospace; font-size: 10.5px; color: rgb(var(--text-4)); direction: rtl; text-align: start; }
  .size { flex-shrink: 0; font-size: 10.5px; color: rgb(var(--text-4)); font-variant-numeric: tabular-nums; text-align: end; }

  /* A folder's card. */
  .facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
  .fact { padding: 10px 12px; border-radius: 10px; background: rgb(var(--surface-0)); border: 1px solid rgb(var(--line)); min-width: 0; }
  .fact .v { margin-top: 3px; font-size: 13px; font-weight: 600; color: rgb(var(--text-1)); font-variant-numeric: tabular-nums;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .table { display: flex; flex-direction: column; border: 1px solid rgb(var(--line)); border-radius: 10px; overflow: hidden; background: rgb(var(--surface-0)); }
  .trow { display: flex; align-items: center; gap: 8px; height: 30px; padding: 0 12px; text-align: start; font-size: 12px;
    color: rgb(var(--text-2)); transition: background-color .1s; }
  .trow + .trow { border-top: 1px solid rgb(var(--line) / .6); }
  .trow:hover { background: rgb(var(--surface-2)); color: rgb(var(--text-1)); }
</style>
