<!--
  The header: a place (a project, or General) with its tabs. One search box
  serves whatever is on screen.
-->
<script lang="ts">
  import { liveSentence } from '$lib/live';
  import { app } from '$lib/app.svelte';
  import { PATCH } from '$lib/api';
  import { views, text } from '$lib/registry';
  import { fmtDate, fmtNum, initials } from '$lib/format';
  import Icon from '../ui/Icon.svelte';
  import Menu from '../ui/Menu.svelte';
  import MenuItem from '../ui/MenuItem.svelte';

  const hits = $derived(app.searching ? app.screen?.hits?.() ?? null : null);
  const width = $derived(app.setting('read_width'));
  const color = $derived(app.pid ? (app.project?.color || 'tan') : 'sky');
  let searchTimer: ReturnType<typeof setTimeout> | undefined;

  // The place's colour, for everything that marks where you are: this
  // header's band and wash, the active tab, the active row in a list
  // (`--place` in app.css). Before 3.2 it was one dot in the rail.
  $effect(() => {
    const c = app.view === 'place' ? color : 'tan';
    document.documentElement.style.setProperty('--place', `var(--c-${c})`);
  });
  let tabBar: HTMLDivElement | undefined = $state();

  // The bar scrolls when it is too narrow: Ctrl+Tab or a number key must
  // not land on a tab scrolled out of sight.
  $effect(() => {
    void app.tab; void app.tabs.length;
    tabBar?.querySelector('.tab.is-active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  });
  // Which ends have tabs past them, faded so a cut label does not look broken.
  let cutStart = $state(false), cutEnd = $state(false);
  function measureTabs() {
    if (!tabBar) return;
    cutStart = tabBar.scrollLeft > 1;
    cutEnd = tabBar.scrollLeft + tabBar.clientWidth < tabBar.scrollWidth - 1;
  }
  $effect(() => {
    if (!tabBar) return;
    void app.tabs.length;
    // The tabs too: a count arriving widens one without resizing the bar.
    const ro = new ResizeObserver(measureTabs);
    for (const el of [tabBar, ...tabBar.children]) ro.observe(el);
    return () => ro.disconnect();
  });

  /* A project the user had renamed keeps its name when its folder moves;
   * the new folder name is offered here, once (sessions.follow_moves). */
  const moveOffer = $derived(app.pid ? (app.settings.folder_moves || {})[String(app.pid)] || '' : '');

  async function settleMove(rename: boolean) {
    const name = moveOffer;
    const rest = { ...(app.settings.folder_moves || {}) };
    delete rest[String(app.pid)];
    try {
      if (rename) await PATCH(`/api/projects/${app.pid}`, { name });
      await app.setSetting('folder_moves', rest);
      if (rename) { await app.refreshProjects(); await app.loadOverview(); app.say(`Renamed to ${name}.`, 'sage'); }
    } catch (error) { app.fail(error); }
  }

  function onInput() {
    clearTimeout(searchTimer);
    // Busy from the first key, not from the end of the pause.
    app.searchBusy = true;
    searchTimer = setTimeout(() => app.onSearchInput(), 260);
  }

  function onSearchKey(e: KeyboardEvent) {
    // Enter walks the hits rather than submitting anything: the list is
    // already live, and stepping through matches is all Enter could mean.
    if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); app.screen?.onSearchEnter?.(e); }
    else if (e.key === 'Escape') {
      e.stopPropagation();
      if (app.q) app.clearSearch(); else (e.currentTarget as HTMLInputElement).blur();
    }
  }

  // Claude sessions open in this project now (3.14), from the app's poll.
  const live = $derived(app.liveIn(app.pid));
  const liveBusy = $derived(live.filter(x => x.status === 'busy').length);
  const liveAsks = $derived(live.filter(x => x.status === 'waiting').length);
  const liveTitle = $derived([
    ...live.map(x => `${x.title || x.name || 'A session'} - ${liveSentence(x).toLowerCase()}`),
    live.length === 1 && live[0].turns ? 'Click: its turns here' : 'Click: the Dashboard lists them',
  ].join(String.fromCharCode(10)));
  function openLive() {
    const one = live.length === 1 ? live[0] : null;
    if (one?.turns && app.has('showSession')) return app.act('showSession', one.project_id, one.session_id);
    return app.setTab('dash');
  }
</script>

<header class="place-head px-7 pt-5 border-b border-line shrink-0">
  <div class="flex items-start gap-3.5">
    {#if app.view === 'place'}
      <div class="flex items-start gap-3.5 min-w-0 flex-1">
        <div class="w-10 h-10 rounded-xl grid place-items-center shrink-0 mt-0.5"
             style="--c: var(--c-{color}); background: rgb(var(--c) / .14); color: rgb(var(--c)); box-shadow: inset 0 0 0 1px rgb(var(--c) / .3)">
          {#if app.pid}
            <span class="font-display text-[15px] font-bold tracking-tight">{initials(app.project?.name)}</span>
          {:else}
            <Icon name="globe" size={19} />
          {/if}
        </div>
        <div class="min-w-0 flex-1">
          <div class="flex items-center gap-2.5 min-w-0">
            <h1 class="font-display text-[21px] leading-7 font-bold tracking-tight truncate">{app.pid ? (app.project?.name || '') : 'General'}</h1>
            {#if live.length}
              <!-- Claude sessions open in this project now (3.14) -->
              <button class="live-chip shrink-0" class:is-busy={liveBusy > 0 && !liveAsks} class:is-asks={liveAsks > 0} onclick={openLive}
                      title={liveTitle}>
                <span class="live-dot" class:is-busy={liveBusy > 0 && !liveAsks} class:is-asks={liveAsks > 0}></span>
                {live.length === 1 ? 'Claude is open' : `${live.length} Claude sessions open`}{liveAsks ? (live.length === 1 ? ' · needs you' : ` · ${liveAsks} need${liveAsks === 1 ? 's' : ''} you`) : liveBusy ? (live.length === 1 ? ' · working' : ` · ${liveBusy} working`) : ''}
              </button>
            {/if}
          </div>
          <p class="text-[12.5px] text-ink-3 truncate mt-0.5">
            {#if app.pid}
              <span>{fmtNum(app.overview.summary.responses)} responses</span>
              {#if app.overview.summary.last_activity}<span> · last from Claude {fmtDate(app.overview.summary.last_activity)}</span>{/if}
              <!-- Where its sessions come from, read from the links each time: a
                   sentence stored once went stale when the folder moved. One
                   folder is named in full; several by their names. -->
              {#if app.overview.workspaces.length === 1}
                {@const w = app.overview.workspaces[0]}
                <span class="text-ink-4">{' · '}Claude Code sessions from <button class="hover:text-ink-2 hover:underline underline-offset-2" title="Open {w.cwd}" onclick={() => app.reveal(w.cwd)}>{w.cwd}</button></span>
              {:else}
                {#each app.overview.workspaces as w (w.cwd)}
                  <span class="text-ink-4">{' · '}<button class="hover:text-ink-2 hover:underline underline-offset-2" title="Open {w.cwd}" onclick={() => app.reveal(w.cwd)}>{w.label}</button></span>
                {/each}
              {/if}
              {#if app.project?.description}<span class="text-ink-4">{' · '}{app.project.description}</span>{/if}
            {:else}
              <span>Notes, todos and pictures that belong to no project — and Claude's global memory.</span>
            {/if}
          </p>
          {#if moveOffer}
            <div class="move-offer">
              <Icon name="folderOpen" size={13} />
              <span>Its folder is called <b>{moveOffer}</b> now.</span>
              <button class="btn btn-sm" onclick={() => settleMove(true)}>Rename to {moveOffer}</button>
              <button class="btn btn-sm btn-ghost" onclick={() => settleMove(false)}>Keep {app.project?.name}</button>
            </div>
          {/if}
        </div>
        <div class="flex items-center gap-1.5 shrink-0">
          {#if app.focused}
            <!-- No rail in a project window, so its way out is up here. -->
            <div class="flex items-center gap-1 mr-1">
              <button class="icon-btn" title="Search or jump to  (Ctrl+K)" onclick={() => app.openSheet('search')}><Icon name="searchAll" size={16} /></button>
              <button class="icon-btn" title="Open the main window  (Ctrl+Shift+N)" onclick={() => app.openWindow(null)}><Icon name="window" size={16} /></button>
              <span class="w-px h-4 bg-line mx-1"></span>
            </div>
          {/if}
          <!-- Live sync reads new turns on its own (3.18): the button is for
               whoever switched it off. R still reads at once. -->
          {#if !app.settings.live_sync}
            <button class="btn" onclick={() => app.refreshHere()} disabled={app.syncing}
                    title={app.pid ? 'Read new responses for this project  (R)' : 'Sync every Claude folder  (R)'}>
              <Icon name="refresh" size={14} class={app.syncSpins ? 'animate-spin' : ''} />
              <span>{app.pid ? 'Refresh' : 'Sync all'}</span>
            </button>
          {/if}
          <!-- Out of the More menu: a place's own settings
               are reached often enough to be a button. -->
          <button class="icon-btn" onclick={() => app.openSheet('settings', { scope: app.pid ? 'place' : 'all' })}
                  title={app.pid ? 'This project’s settings' : 'Settings'}>
            <Icon name="settings" size={16} />
          </button>
          <button class="icon-btn" data-menu onclick={e => { app.loadClaudeLaunch(); app.openMenu('head', e); }} title="More">
            <Icon name="more" size={17} />
          </button>
        </div>
      </div>
    {/if}
  </div>

  <div class="flex items-end gap-4 mt-3">
    {#if app.view === 'place'}
      <div class="tabs -mb-[2px]" class:cut-start={cutStart} class:cut-end={cutEnd} bind:this={tabBar} onscroll={measureTabs}>
        {#each app.tabs as t, i (t.key)}
          {@const n = t.count?.()}
          <button class="tab" class:is-active={app.tab === t.key} onclick={() => app.setTab(t.key)} title="{text(t.hint)}  ({i + 1})">
            <Icon name={text(t.icon)} size={15} />
            {#if text(t.label)}<span>{text(t.label)}</span>{/if}
            {#if n}<span class="tab-count">{typeof n === 'number' ? fmtNum(n) : n}</span>{/if}
          </button>
        {/each}
      </div>
    {/if}
    <div class="flex-1"></div>
    {#if app.screen?.widthControl}
      <button class="icon-btn mb-2 shrink-0" data-menu class:is-on={app.menu?.id === 'width'}
              onclick={e => app.openMenu('width', e)} title="Reading width: {app.widthLabel(width)}">
        <Icon name="width" size={16} />
      </button>
    {/if}
    <div class="relative w-[260px] min-w-[170px] mb-2 shrink-[8]" class:invisible={app.view === 'place' && !!app.tabDef?.noSearch}>
      <Icon name="search" size={14} class="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-4 pointer-events-none" />
      <input bind:this={app.searchEl} type="search" bind:value={app.q} oninput={onInput} onkeydown={onSearchKey}
             placeholder={app.searchPlaceholder} class="field h-8! min-h-[32px]! pl-8! pr-20! text-[12.5px]!"
             title="Search this tab  (Ctrl+F) - Ctrl+Shift+F searches everywhere">
      <div class="absolute right-2 top-1/2 -translate-y-1/2 flex items-center gap-1">
        {#if app.searchBusy}
          <span class="spinner spinner-sm" title="Searching…" aria-label="Searching"></span>
        {:else if hits && hits.count}
          <span class="text-[10.5px] tabular-nums text-ink-4">{hits.pos < 0 ? '–' : hits.pos + 1}/{fmtNum(hits.count)}</span>
        {/if}
        {#if !app.q}
          <kbd class="text-[9.5px]!">/</kbd>
        {:else}
          <button onclick={() => app.clearSearch()} class="icon-btn w-5! h-5!" title="Clear (Esc)"><Icon name="x" size={12} stroke={2.4} /></button>
        {/if}
      </div>
    </div>
  </div>
</header>

{#if app.menu?.id === 'width'}
  <Menu anchor={app.menu.anchor} width={240}>
    <div class="px-1 pb-1">
      <div class="px-2 pt-1 pb-2 flex items-center justify-between text-[11.5px] text-ink-3">
        <span class="font-semibold">Reading width</span><span class="tabular-nums">{app.widthLabel(width)}</span>
      </div>
      {#each app.widthPresets as w (w.px)}
        <MenuItem checked={width === w.px} label={w.label} keys={w.px ? `${w.px}px` : ''} keep onclick={() => app.setHere('read_width', w.px)} />
      {/each}
      <div class="px-2 pt-2">
        <input type="range" min="640" max="2000" step="20" class="w-full" title="Drag to set your own width"
               value={width || 2000} oninput={e => app.previewWidth(e.currentTarget.value)}
               onchange={e => { const v = Number(e.currentTarget.value); app.setHere('read_width', v >= 2000 ? 0 : v); }}>
      </div>
    </div>
  </Menu>
{/if}

{#if app.menu?.id === 'head-claude'}
  {@const cl = app.claudeLaunch}
  <Menu anchor={app.menu.anchor} width={290}>
    <div class="px-2 pt-1 pb-1 label mb-0!">Open Claude with</div>
    {#each cl?.models || [] as m (m.model)}
      <MenuItem icon="claude" label={m.label} title="claude --model {m.model} - used for {m.turns} turn{m.turns === 1 ? '' : 's'} here in the last 60 days"
                onclick={() => app.openClaude({ model: m.model })} />
    {/each}
    {#each cl?.launchers || [] as line (line)}
      <MenuItem icon="terminal" label="claude {line}" title="Yours, from Settings › Sessions" onclick={() => app.openClaude({ args: line })} />
    {/each}
  </Menu>
{/if}

{#if app.menu?.id === 'head'}
  {@const cl = app.claudeLaunch}
  <Menu anchor={app.menu.anchor} width={290}>
    <!-- Claude Code in this place's folder (3.8): plain `claude` - named
         with the model Claude Code's settings give it there - the last
         session again, the other models this project used lately, and the
         user's own ways (Settings › Claude sessions). -->
    {#if !cl || cl.installed}
      <MenuItem icon="claude" label="Open Claude" title={cl ? `claude, in ${cl.folder}` : ''}
                keys={cl?.configured.label ? `${cl.configured.label}${cl.configured.custom ? ' ·  custom' : ''}` : ''}
                onclick={() => app.openClaude()} />
      <MenuItem icon="history" label="Continue the last session" title="claude --continue: this folder's most recent conversation"
                onclick={() => app.openClaude({ continue: true })} />
      {#if cl?.models.length || cl?.launchers.length}
        <MenuItem icon="claude" label="Open Claude with…" title="Another model, or your own options" onclick={() => app.subMenu('head-claude')} />
      {/if}
      {#if cl && app.pid && !cl.has_folder}
        <div class="px-2.5 pb-1 text-[11.5px] text-ink-4">No Claude folder is linked: it opens in your home folder.</div>
      {/if}
    {:else}
      <MenuItem icon="claude" label="Claude Code is not installed" disabled onclick={() => {}} />
    {/if}
    <div class="menu-sep"></div>
    {#each app.overview.workspaces as w (w.cwd)}
      <MenuItem icon="folderOpen" title={w.cwd} disabled={!w.exists}
                label={app.overview.workspaces.length > 1 ? `Open folder · ${w.label}` : 'Open project folder'} onclick={() => app.reveal(w.cwd)} />
    {/each}
    {#if app.overview.workspaces.length}<div class="menu-sep"></div>{/if}
    {#if !app.focused}
      <MenuItem icon="newWindow" label="Open in a new window" keys="Ctrl+Shift+N" onclick={() => app.openWindow(app.pid)} />
    {:else}
      <MenuItem icon="window" label="Open the main window" onclick={() => app.openWindow(null)} />
    {/if}
    {#if app.pid && app.project}
      <MenuItem icon="edit" label="Edit project…" onclick={() => app.openSheet('project', { project: app.project })} />
    {/if}
    <MenuItem icon="download" label={app.pid ? 'Export this project…' : 'Export General…'} title="Notes, sessions, todos, commands and pictures, as files to open anywhere" onclick={() => app.act('exportHere')} />
    <MenuItem icon="link" label="This project's Claude folders…" onclick={() => app.act('openSessions', 'project')} />
  </Menu>
{/if}

<style>
  .move-offer {
    display: inline-flex; align-items: center; gap: 8px;
    margin-top: 6px; padding: 4px 6px 4px 10px;
    border-radius: 9px;
    font-size: 12px; color: rgb(var(--text-2));
    background: rgb(var(--surface-2));
    border: 1px solid rgb(var(--line-2));
  }
</style>
