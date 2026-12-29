<!--
  The one search box (3.17; the palette and Search Everywhere before it).
  Ctrl+K: places and commands first, then everything written in Sijil that
  matches. Ctrl+Shift+F (`everywhere`): the same box without the first part.
  Every command goes through the shell - `app.go`, `app.act`, `app.openSheet` -
  never into another screen's code, so one whose screen offers nothing is
  simply not listed.
-->
<script lang="ts">
  import { tick } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { GET } from '$lib/api';
  import { autofocus } from '$lib/dom';
  import { dirOf, fmtDate, fmtNum, shortPath } from '$lib/format';
  import { KIND_ICON } from '$lib/icons';
  import { tabs, text, tools } from '$lib/registry';
  import { esc, evRegex, markEscaped } from '$lib/render';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { ev } from './evstore.svelte';

  let { everywhere = false }: { everywhere?: boolean } = $props();

  interface Item {
    label: string; hint?: string; icon?: string; color?: string;
    /** Other words it is found by. */
    names?: string;
    /** A project: drawn with its colour dot, and Ctrl+Enter opens its window. */
    pid?: number;
    run: () => unknown;
  }

  let input: HTMLInputElement;
  let list: HTMLDivElement;

  // A short selection on screen is what to look for - the way an editor's
  // "find" starts from the word under the cursor. Ctrl+K starts empty: it is
  // mostly a jump, and the last search is among the recent ones.
  const picked = String(window.getSelection?.() || '').trim();
  // svelte-ignore state_referenced_locally
  if (!everywhere) { ev.q = ''; ev.kind = ''; ev.run(); }
  else if (picked && picked.length < 80 && !picked.includes('\n')) ev.q = picked;
  ev.idx = 0;
  if (ev.q.trim()) ev.run();

  /* ── jumping ── */
  /** A screen's action, only when that screen offers it. */
  const offered = (name: string, item: Item): Item[] => (app.has(name) ? [item] : []);

  /** A new note from the clipboard, read by the server so the webview never
   *  asks for a clipboard permission. */
  async function pasteNote() {
    try {
      const clip = await GET('/api/clipboard');
      if (!clip.text?.trim()) { app.say('The clipboard is empty.', 'tan'); return; }
      await app.act('newNote', clip.text);
      app.say('Pasted into a new note.', 'sage');
    } catch (error) { app.fail(error); }
  }

  /** The todo composer is the Todos tab's New. */
  async function newTodo() {
    await app.setTab('todos');
    tabs.get('todos')?.newItem?.();
  }

  const actions = $derived.by((): Item[] => {
    const here = app.pid;
    const place = app.view === 'place' || app.focused;
    const dark = app.settings.theme === 'dark';
    return [
      ...offered('newNote', { label: 'New note', hint: 'N', icon: 'note', run: () => app.act('newNote') }),
      ...(tabs.has('todos') ? [{ label: 'New todo', icon: 'todo', run: newTodo }] : []),
      ...offered('newNote', { label: 'New note from the clipboard', icon: 'paste', names: 'paste', run: pasteNote }),
      { label: 'Sync from Claude', hint: 'R', icon: 'refresh', names: 'refresh', run: () => app.refreshHere() },
      ...(app.focused
        ? [{ label: 'Open the main window', icon: 'window', run: () => app.openWindow(null) }]
        : [{ label: `Open ${app.placeName(here)} in a new window`, hint: 'Ctrl+Shift+N', icon: 'newWindow', run: () => app.openWindow(here) }]),
      ...(place && here ? [{ label: `${app.placeName(here)} at a glance`, hint: 'D', icon: 'dashboard', names: 'dashboard numbers charts', run: () => app.go(here, 'dash') }] : []),
      ...(app.focused ? [] : offered('openHome', { label: 'Home', hint: 'D', icon: 'home', names: 'dashboard needs running pick up', run: () => app.act('openHome', 'home') })),
      ...(app.focused ? [] : offered('openHome', { label: 'Activity of every project', icon: 'dashboard', names: 'dashboard charts', run: () => app.act('openHome', 'activity') })),
      ...(place && here ? offered('openTokens', { label: `${app.placeName(here)}: token use`, icon: 'dashboard', names: 'tokens cost usage context', run: () => app.act('openTokens', here) }) : []),
      ...(app.focused ? [] : offered('openTokens', { label: 'Token use of every project', icon: 'dashboard', names: 'tokens cost usage context', run: () => app.act('openTokens', 'all') })),
      ...offered('newCommand', { label: 'New command', icon: 'terminal', run: () => app.act('newCommand') }),
      ...offered('pasteImage', { label: 'Add the image on the clipboard to Media', icon: 'image', names: 'picture paste', run: () => app.act('pasteImage') }),
      ...offered('addImageFiles', { label: 'Add images to Media…', icon: 'image', names: 'pictures', run: () => app.act('addImageFiles') }),
      ...offered('openTool', { label: 'Tools', icon: 'wand', run: () => app.act('openTool') }),
      ...[...tools.values()].sort((a, b) => a.order - b.order)
        .map(t => ({ label: t.label, names: t.names, hint: t.keys || 'Tools', icon: t.icon, run: () => app.act('openTool', t.key) })),
      { label: 'Settings', icon: 'settings', names: 'options preferences', run: () => app.openSheet('settings') },
      ...(app.view === 'place' && here
        ? [{ label: 'Settings: this project…', hint: app.placeName(here), icon: 'settings', run: () => app.openSheet('settings', { scope: 'place' }) }]
        : []),
      ...offered('claudeSettings', { label: 'Claude Code settings', hint: 'context, MCP servers, plugins, skills', icon: 'claude', names: 'context mcp servers plugins skills model', run: () => app.act('claudeSettings') }),
      ...offered('aiLog', { label: 'AI log', hint: 'what was sent, what came back', icon: 'history', run: () => app.act('aiLog') }),
      ...offered('mcpLog', { label: 'MCP log', hint: 'what Claude sessions asked of Sijil', icon: 'claude', run: () => app.act('mcpLog') }),
      { label: dark ? 'Light theme' : 'Dark theme', icon: dark ? 'sun' : 'moon', run: () => app.toggleTheme() },
      { label: 'Export this place…', icon: 'download', run: () => app.act('exportHere') },
      { label: 'General', hint: 'notes, todos and media of no project', icon: 'globe', run: () => app.go(0) },
      ...(app.groupsOn ? [{ label: 'New group of projects', icon: 'layers', run: () => app.startGroup() }] : []),
      ...(app.focused ? [] : [{ label: app.settings.rail_collapsed ? 'Expand the sidebar' : 'Collapse the sidebar', hint: 'Ctrl+B', icon: 'panelClose', run: () => app.toggleSetting('rail_collapsed') }]),
      { label: "What's new", hint: `v${app.version}`, icon: 'sparkle', names: 'version changelog', run: () => app.openSheet('news') },
      ...(here ? app.overview.workspaces : []).map(w => ({
        label: `Open project folder · ${shortPath(w.cwd)}`, hint: w.cwd, icon: 'folderOpen', run: () => app.reveal(w.cwd),
      })),
    ];
  });

  const places = $derived(app.projects.map((p): Item => ({
    label: p.name, color: p.color, pid: p.id,
    hint: app.elsewhere(p.id) ? (app.focused ? 'opens in its own window' : 'open in its own window') : '',
    run: () => app.go(p.id),
  })));
  /** Where work was last, newest first - not the place already on screen. */
  const recent = $derived.by(() => {
    const at = new Map(app.projects.map(p => [p.id, p.last_activity || 0]));
    return places.filter(p => !(p.pid === app.pid && app.view === 'place'))
      .sort((a, b) => at.get(b.pid!)! - at.get(a.pid!)!).slice(0, 7);
  });

  /** The tabs of the place on screen, by their names ("Sessions", "Media"),
   *  numbered as the keys 1-9 reach them. */
  const tabItems = $derived(app.tabs.map((t, i): Item => ({
    label: app.label(t), hint: `${app.placeName(app.pid)} · ${i + 1}`,
    icon: text(t.icon), run: () => app.setTab(t.key),
  })));

  function score(item: Item, needle: string) {
    const l = item.label.toLowerCase();
    if (l.startsWith(needle)) return 0;
    if (l.includes(needle)) return 1;
    if ((item.names || '').split(' ').some(n => n.startsWith(needle))) return 2;
    // A project, by letters in order: "tp a" finds "tidepool_app". A command
    // is not: with results below it, a loose match is only in the way.
    if (item.pid === undefined) return 9;
    let at = 0;
    for (const ch of needle.replace(/\s+/g, '')) { at = l.indexOf(ch, at); if (at < 0) return 9; at += 1; }
    return 3;
  }

  const typedAny = $derived(!!ev.q.trim());
  const jump = $derived.by((): Item[] => {
    if (everywhere || ev.kind) return [];
    const needle = ev.q.trim().toLowerCase();
    if (!needle) return [...recent, ...actions.slice(0, 5)];
    return [...places, ...tabItems, ...actions]
      .map(item => ({ item, s: score(item, needle) }))
      .filter(x => x.s < 9)
      .sort((a, b) => a.s - b.s)
      .slice(0, 6)
      .map(x => x.item);
  });

  /* ── what is written in Sijil ── */
  // Nothing typed: the recent searches, only a few under the jumps.
  const history = $derived(typedAny ? [] : ev.rows.slice(0, everywhere ? 12 : 3));
  const groups = $derived(typedAny ? ev.shown : []);
  const typed = $derived(ev.q.trim().length > 1);
  const found = $derived(typedAny ? ev.rows : history);
  const count = $derived(jump.length + found.length);
  /** A found row's number, after the jumps. */
  const no = (i: number) => jump.length + i;

  /** Marks for this box's own query - not the header box's. */
  function mark(t: unknown) {
    return markEscaped(esc(String(t || '')), evRegex(ev.q));
  }

  function where(it: any) {
    if (it.kind === 'file') return it.project_name || shortPath(it.group);
    return it.project_name || 'General';
  }

  async function refocus() { await tick(); input?.focus(); }

  async function scrollToOn() {
    await tick();
    list?.querySelector('.is-on')?.scrollIntoView({ block: 'nearest' });
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      ev.idx = count ? (ev.idx + step + count) % count : 0;
      scrollToOn();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const item = jump[ev.idx];
      // Ctrl+Enter on a project: open it in a window of its own.
      if (item) run(item, e.ctrlKey || e.metaKey);
      else pick(found[ev.idx - jump.length], e.shiftKey);
    } else if (e.key === 'Tab' && typed) {
      e.preventDefault();
      ev.stepKind(e.shiftKey ? -1 : 1);
    } else if (e.key === 'Delete' && !typedAny && history[ev.idx - jump.length]) {
      e.preventDefault();
      ev.forget(history[ev.idx - jump.length].q);
    }
  }

  function run(item: Item, ownWindow = false) {
    ev.settle();
    app.closeSheet('search');
    if (ownWindow && item.pid !== undefined) app.openWindow(item.pid);
    else item.run();
  }

  /** Open a result - or, from the history, run that search again. Shift on a
   *  response only peeks at it, and stays where you are. */
  function pick(row: any, peek = false) {
    if (!row) return;
    if (row.history) {
      ev.q = row.q;
      ev.idx = 0;
      refocus();
      ev.run();
      return;
    }
    const q = ev.q.trim();
    ev.settle();
    ev.remember(q);
    app.closeSheet('search');
    // Asked by its number ("note 12"): open it plainly, not searched for
    // words it need not hold.
    if (row.ref) return void app.revealItem(row, '');
    if (peek && row.kind === 'response' && app.has('peekResponse')) app.act('peekResponse', row.id);
    else app.revealItem(row, q);
  }
</script>

<Sheet width={760} top="9vh" class="max-h-[80vh]! overflow-hidden">
  <div class="flex items-center gap-3 px-4 h-14 border-b border-line shrink-0">
    <Icon name="search" size={17} class="text-ink-3" />
    <input bind:this={input} use:autofocus={'select'} class="field-bare text-[15px]" spellcheck="false" dir={dirOf(ev.q)}
           placeholder={everywhere ? 'Search everything in Sijil, in every project' : 'A project, a command, or words from anything in Sijil'}
           bind:value={ev.q} oninput={() => ev.queue()} onkeydown={onKey}>
    {#if ev.loading}<span class="spinner shrink-0"></span>{/if}
    <kbd>Esc</kbd>
  </div>

  <!-- the kinds, with what each found; Tab walks them -->
  {#if typed}
    <div class="px-3 py-2 border-b border-line flex items-center gap-1.5 flex-wrap shrink-0">
      <button class="chip {!ev.kind ? 'ev-kind-on' : 'chip-quiet'}" onclick={() => { ev.setKind(''); refocus(); }}>All</button>
      {#each ev.kinds as k (k.key)}
        <button class="chip {ev.kind === k.key ? 'ev-kind-on' : 'chip-quiet'}" disabled={!k.count && ev.kind !== k.key}
                onclick={() => { ev.setKind(k.key); refocus(); }}>
          <Icon name={KIND_ICON[k.key as keyof typeof KIND_ICON]} size={11} stroke={2} />{k.label}
          <span class="tabular-nums opacity-70">{fmtNum(k.count)}</span>
        </button>
      {/each}
    </div>
  {/if}

  <div bind:this={list} class="flex-1 min-h-0 overflow-y-auto thin-scroll p-2">
    {#if jump.length}
      <div class="mb-2">
        <div class="ev-head"><span>Go to</span></div>
        {#each jump as item, i (item.label + i)}
          <div class="palette-row" class:is-on={ev.idx === i} role="option" aria-selected={ev.idx === i} tabindex="-1"
               onmouseenter={() => (ev.idx = i)} onclick={e => run(item, e.ctrlKey)} onkeydown={() => {}}>
            {#if item.pid !== undefined}
              <span class="w-[15px] grid place-items-center shrink-0"><span class="dot" style:--c="var(--c-{item.color})"></span></span>
            {:else}
              <Icon name={item.icon || ''} size={15} class="text-ink-3" />
            {/if}
            <span class="truncate">{item.label}</span>
            <span class="hint truncate max-w-[45%]">{item.hint || ''}</span>
          </div>
        {/each}
      </div>
    {/if}

    {#if !typedAny && (history.length || everywhere)}
      <div class="ev-head">
        <span>Recent searches</span>
        <span class="flex-1"></span>
        {#if history.length}
          <button class="ev-more" onclick={() => { ev.clearHistory(); refocus(); }}>Clear</button>
        {/if}
      </div>
      {#each history as row (row.q)}
        <div class="palette-row group" class:is-on={ev.idx === no(row.i)} role="option" aria-selected={ev.idx === no(row.i)} tabindex="-1"
             onmouseenter={() => (ev.idx = no(row.i))} onclick={() => pick(row)} onkeydown={() => {}}>
          <Icon name="history" size={14} class="text-ink-4" />
          <span class="truncate" dir={dirOf(row.q)}>{row.q}</span>
          <button class="icon-btn icon-btn-sm ml-auto invisible group-hover:visible" title="Forget this search  (Delete)"
                  onclick={e => { e.stopPropagation(); ev.forget(row.q); refocus(); }}>
            <Icon name="x" size={12} stroke={2.2} />
          </button>
        </div>
      {:else}
        <div class="px-3 py-8 text-center text-[12.5px] text-ink-4 leading-relaxed">
          Searches you open something from are kept here.<br>
          Type <b>note 12</b> to open a note by its number; Settings › About says what else a search understands.
        </div>
      {/each}
    {/if}

    {#each groups as g (g.kind)}
      <div class="mb-2">
        <div class="ev-head">
          <Icon name={KIND_ICON[g.kind as keyof typeof KIND_ICON]} size={12} stroke={2} />
          <span>{g.label}</span>
          <span class="tabular-nums">{fmtNum(g.total)}</span>
          <span class="flex-1"></span>
          {#if !ev.kind && g.total > g.items.length}
            <button class="ev-more" onclick={() => { ev.setKind(g.kind); refocus(); }}>Show all {fmtNum(g.total)}</button>
          {/if}
        </div>
        {#each g.items as it (`${g.kind}:${it.id}`)}
          {@const done = it.kind === 'todo' && it.done}
          <div class="ev-row" class:is-on={ev.idx === no(it.i)} role="option" aria-selected={ev.idx === no(it.i)} tabindex="-1"
               onmouseenter={() => (ev.idx = no(it.i))} onclick={e => pick(it, e.shiftKey)} onkeydown={() => {}}>
            <div class="flex items-center gap-2 min-w-0">
              {#if it.kind === 'media'}
                <img class="ev-shot" src="/api/media/{it.id}/thumb" alt="" loading="lazy" draggable="false">
              {:else}
                <Icon name={done ? 'check' : KIND_ICON[it.kind as keyof typeof KIND_ICON]} size={14}
                      class="shrink-0 {done ? 'text-tone-sage' : 'text-ink-4'}" />
              {/if}
              <span class="ev-title truncate" class:done-title={done} dir={dirOf(it.title)}>{@html mark(it.title)}</span>
              {#if it.archived}<span class="chip chip-quiet h-[18px]! text-[10px]!">archived</span>{/if}
              <span class="flex-1"></span>
              <span class="ev-where" style:--c="var(--c-{it.project_color || (it.project_id ? 'tan' : 'sky')})">
                {#if it.kind !== 'file'}<span class="dot"></span>{/if}
                <span class="truncate">{where(it)}</span>
              </span>
              {#if it.kind === 'note' || it.kind === 'todo'}<span class="item-num" title="{it.kind}:{it.id}">#{it.id}</span>{/if}
              <span class="text-[10.5px] text-ink-4 tabular-nums whitespace-nowrap w-[64px] text-end">{it.at ? fmtDate(it.at) : ''}</span>
            </div>
            {#if it.snippet}
              <div class="ev-snippet" dir={dirOf(it.snippet)}>{@html mark(it.snippet)}</div>
            {/if}
          </div>
        {/each}
      </div>
    {/each}

    {#if typed && ev.loading && !groups.length}
      <div class="px-3 py-10 flex items-center justify-center gap-2.5 text-[12.5px] text-ink-3">
        <span class="spinner"></span>Searching…
      </div>
    {:else if typed && !ev.loading && !groups.length}
      <div class="px-3 py-10 text-center">
        <div class="text-[13.5px] font-semibold text-ink-1">Nothing written in Sijil matches</div>
        <div class="text-[12px] text-ink-4 mt-1">Fewer words find more. "Quotes" keep a phrase together, and -word leaves it out.</div>
      </div>
    {/if}
  </div>

  <div class="px-4 h-9 border-t border-line flex items-center gap-3 text-[11px] text-ink-4 shrink-0">
    <span><kbd>↑</kbd><kbd>↓</kbd> move</span>
    <span><kbd>↵</kbd> open</span>
    {#if jump[ev.idx]?.pid !== undefined}<span><kbd>Ctrl</kbd><kbd>↵</kbd> in its own window</span>{/if}
    {#if typed && app.has('peekResponse')}<span><kbd>Shift</kbd><kbd>↵</kbd> peek at a session turn</span>{/if}
    {#if typed}<span><kbd>Tab</kbd> kind</span>{/if}
    <span class="flex-1"></span>
    {#if app.focused}<span class="truncate">Other projects open in their own window</span>{/if}
  </div>
</Sheet>

<style>
  .done-title { text-decoration: line-through; opacity: .6; }
</style>
