<!--
  The command palette (Ctrl+K): jump to a place, a tab or a Library file, or
  run a command. Every command goes through the shell - `app.go`, `app.act`,
  `app.openSheet` - never into another screen's code, so a command whose
  screen offers nothing yet is simply not listed.
-->
<script lang="ts">
  import { tick } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { GET } from '$lib/api';
  import { autofocus } from '$lib/dom';
  import { fmtNum, shortPath } from '$lib/format';
  import { tabs, text } from '$lib/registry';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  interface Item {
    label: string; hint?: string; icon?: string; color?: string;
    /** A project: drawn with its colour dot, and Ctrl+Enter opens its window. */
    pid?: number;
    run: () => unknown;
  }

  let q = $state('');
  let idx = $state(0);
  let list: HTMLDivElement;
  // Library files are listed once something is typed. Asked for when the
  // palette opens: the Library may have changed since the launch.
  let libDocs = $state<{ id: number; name: string }[]>([]);
  GET('/api/library').then(r => { libDocs = r.docs || []; }).catch(() => {});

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
    // The Library belongs to no place; the Dashboard to the one it shows.
    const here = app.view === 'library' ? null : app.pid;
    const place = app.view === 'place' || app.focused;
    const dark = app.settings.theme === 'dark';
    return [
      { label: 'Search everywhere', hint: 'Ctrl+Shift+F', icon: 'searchAll', run: () => app.openSheet('everywhere') },
      ...(app.focused
        ? [{ label: 'Open the main window', icon: 'window', run: () => app.openWindow(null) }]
        : here === null ? []
          : [{ label: `Open ${app.placeName(here)} in a new window`, hint: 'Ctrl+Shift+N', icon: 'newWindow', run: () => app.openWindow(here) }]),
      ...offered('newNote', { label: 'New note', hint: 'N', icon: 'note', run: () => app.act('newNote') }),
      ...(tabs.has('todos') ? [{ label: 'New todo', icon: 'todo', run: newTodo }] : []),
      ...offered('newCommand', { label: 'New command', icon: 'terminal', run: () => app.act('newCommand') }),
      ...offered('newNote', { label: 'New note from the clipboard', icon: 'paste', run: pasteNote }),
      ...(place ? offered('openDashboard', { label: `Dashboard of ${app.placeName(app.pid)}`, hint: 'D', icon: 'dashboard', run: () => app.act('openDashboard', app.pid) }) : []),
      ...(app.focused ? [] : offered('openDashboard', { label: 'Dashboard - every project', hint: 'Ctrl+D', icon: 'dashboard', run: () => app.act('openDashboard', 'all') })),
      ...offered('pasteImage', { label: 'Add the image on the clipboard to Media', icon: 'image', run: () => app.act('pasteImage') }),
      ...offered('addImageFiles', { label: 'Add images to Media…', icon: 'image', run: () => app.act('addImageFiles') }),
      ...(app.settings.ai_enabled ? offered('aiDigest', { label: 'What did I do today?', hint: 'AI', icon: 'sparkle', run: () => app.act('aiDigest') }) : []),
      ...offered('aiLog', { label: 'AI log - what was sent, what came back', icon: 'history', run: () => app.act('aiLog') }),
      ...offered('mcpLog', { label: 'MCP log - what Claude sessions asked of Sijil', icon: 'claude', run: () => app.act('mcpLog') }),
      { label: 'Sync from Claude', hint: 'R', icon: 'refresh', run: () => app.refreshHere() },
      ...offered('openSessions', { label: 'Claude sessions & links', icon: 'link', run: () => app.act('openSessions') }),
      ...offered('openMemory', { label: 'Docs & memory', hint: 'M', icon: 'book', run: () => app.act('openMemory') }),
      ...offered('claudeSettings', { label: 'Claude Code settings - context, MCP servers, plugins, skills', icon: 'claude', run: () => app.act('claudeSettings') }),
      { label: 'Backup & restore', icon: 'database', run: () => app.openSheet('backups') },
      { label: 'Settings', icon: 'settings', run: () => app.openSheet('settings') },
      ...(app.view === 'place' && app.pid
        ? [{ label: 'Settings: this project…', hint: app.placeName(app.pid), icon: 'settings', run: () => app.openSheet('settings', { scope: 'place' }) }]
        : []),
      { label: dark ? 'Light theme' : 'Dark theme', icon: dark ? 'sun' : 'moon', run: () => app.toggleTheme() },
      { label: 'Export this place…', icon: 'download', run: () => app.act('exportHere') },
      { label: 'New project', icon: 'plus', run: () => app.openSheet('project', { project: null }) },
      { label: 'General', hint: 'notes, todos and media of no project', icon: 'globe', run: () => app.go(0) },
      ...(app.settings.show_library ? [
        ...offered('importLibrary', { label: 'Import files into the Library', icon: 'upload', run: () => app.act('importLibrary', 'files') }),
        ...offered('importLibrary', { label: 'Import a folder into the Library', icon: 'library', run: () => app.act('importLibrary', 'folder') }),
      ] : []),
      ...(app.groupsOn ? [{ label: 'New group of projects', icon: 'layers', run: () => app.startGroup() }] : []),
      { label: app.settings.rail_collapsed ? 'Expand the sidebar' : 'Collapse the sidebar', hint: 'Ctrl+B', icon: 'panelClose', run: () => app.toggleSetting('rail_collapsed') },
      { label: "What's new", hint: `v${app.version}`, icon: 'sparkle', run: () => app.openSheet('news') },
      ...(app.pid ? app.overview.workspaces : []).map(w => ({
        label: `Open project folder · ${shortPath(w.cwd)}`, hint: w.cwd, icon: 'folderOpen', run: () => app.reveal(w.cwd),
      })),
    ];
  });

  const places = $derived(app.projects.map((p): Item => ({
    label: p.name, color: p.color, pid: p.id,
    hint: app.elsewhere(p.id) ? (app.focused ? 'opens in its own window' : 'open in its own window')
      : `${fmtNum(p.response_count)} responses`,
    run: () => app.go(p.id),
  })));

  /** The tabs of the place on screen, by their names ("Sessions", "Media"),
   *  numbered as the keys 1-7 reach them. */
  const tabItems = $derived(app.view === 'library' ? [] : app.tabs.map((t, i): Item => ({
    label: app.label(t), hint: `${app.placeName(app.pid)} · ${i + 1}`,
    icon: text(t.icon), run: () => app.setTab(t.key),
  })));

  function score(label: string, needle: string) {
    const l = label.toLowerCase();
    if (l.startsWith(needle)) return 0;
    if (l.includes(needle)) return 1;
    // Letters in order, anywhere: "tp a" finds "tidepool_app".
    let at = 0;
    for (const ch of needle.replace(/\s+/g, '')) { at = l.indexOf(ch, at); if (at < 0) return 9; at += 1; }
    return 2;
  }

  const items = $derived.by((): Item[] => {
    const needle = q.trim().toLowerCase();
    if (!needle) return [...actions.slice(0, 10), ...places.slice(0, 8)];
    // Tabs and Library files only once something is typed: seventy files
    // would bury every command.
    const lib = (app.settings.show_library ? libDocs : []).map((d): Item => ({ label: d.name, hint: 'Library', icon: 'fileText', run: () => app.act('openLibDoc', d.id) }));
    return [...places, ...tabItems, ...lib, ...actions]
      .map(item => ({ item, s: score(item.label, needle) }))
      .filter(x => x.s < 9)
      .sort((a, b) => a.s - b.s)
      .slice(0, 14)
      .map(x => x.item);
  });

  async function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown') { e.preventDefault(); idx = Math.min(items.length - 1, idx + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); idx = Math.max(0, idx - 1); }
    else if (e.key === 'Enter') {
      e.preventDefault();
      const item = items[idx];
      // Ctrl+Enter on a project: open it in a window of its own.
      if ((e.ctrlKey || e.metaKey) && item?.pid !== undefined) { app.closeSheet('palette'); app.openWindow(item.pid); }
      else run(item);
      return;
    } else return;
    await tick();
    list?.querySelector('.is-on')?.scrollIntoView({ block: 'nearest' });
  }

  function run(item: Item | undefined) {
    if (!item) return;
    app.closeSheet('palette');
    item.run();
  }
</script>

<Sheet width={600} top="14vh" class="overflow-hidden">
  <div class="flex items-center gap-3 px-4 h-14 border-b border-line shrink-0">
    <Icon name="search" size={17} class="text-ink-3" />
    <input use:autofocus class="field-bare text-[15px]" placeholder="Jump to a project, or type a command…"
           bind:value={q} oninput={() => (idx = 0)} onkeydown={onKey}>
    <kbd>Esc</kbd>
  </div>
  <div bind:this={list} class="p-2 max-h-[52vh] overflow-y-auto thin-scroll">
    {#each items as item, i (item.label + i)}
      <div class="palette-row" class:is-on={idx === i} role="option" aria-selected={idx === i} tabindex="-1"
           onmouseenter={() => (idx = i)} onclick={() => run(item)} onkeydown={() => {}}>
        {#if item.pid !== undefined}
          <span class="dot" style:--c="var(--c-{item.color})"></span>
        {:else}
          <Icon name={item.icon || ''} size={15} class="text-ink-3" />
        {/if}
        <span class="truncate">{item.label}</span>
        <span class="hint truncate max-w-[45%]">{item.hint || ''}</span>
      </div>
    {:else}
      <div class="px-3 py-6 text-center text-[12.5px] text-ink-4">Nothing by that name.</div>
    {/each}
  </div>
</Sheet>
