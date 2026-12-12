<!--
  The rail: places down the left. Two shapes - the full rail, and an icon
  strip (Ctrl+B) - which are different layouts, not the same one squeezed. A
  project in a window of its own has no rail: it is that project.
  Ctrl+click or a middle click opens a place in a window of its own.
  Projects can sit in groups (3.8; since 3.10 only while Settings › General
  says so): a heading that folds, takes a project dragged onto it, and has a
  menu of its own. The Library section shows only while Settings says so.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { slots } from '$lib/registry';
  import { fmtDate, initials } from '$lib/format';
  import { autofocus } from '$lib/dom';
  import type { Project, ProjectGroup } from '$lib/types';
  import Icon from '../ui/Icon.svelte';
  import Menu from '../ui/Menu.svelte';
  import MenuItem from '../ui/MenuItem.svelte';

  let filter = $state('');
  const visible = $derived.by(() => {
    const q = filter.trim().toLowerCase();
    return q ? app.projects.filter(p => p.name.toLowerCase().includes(q)) : app.projects;
  });
  const libraryRail = $derived(app.settings.show_library ? slots.get('rail-library') || [] : []);

  /* Groups (3.8): each group's projects, in the rail's order, then the
   * projects in none. A folded group still shows the project on screen, so
   * the rail never hides where you are. A filter opens every group. */
  interface Section { group: ProjectGroup | null; items: Project[]; shown: Project[]; folded: boolean }
  const sections = $derived.by((): Section[] => {
    // Groups switched off (3.10): one list in the rail's order.
    if (!app.groupsOn) return [{ group: null, items: visible, shown: visible, folded: false }];
    const known = new Set(app.groups.map(g => g.id));
    const filtering = !!filter.trim();
    const out: Section[] = app.groups.map(g => {
      const items = visible.filter(p => p.group_id === g.id);
      const folded = !filtering && app.groupFolded(g.id);
      return { group: g, items, folded, shown: folded ? items.filter(p => isHere(p.id)) : items };
    }).filter(s => !filtering || s.items.length);
    const rest = visible.filter(p => !p.group_id || !known.has(p.group_id));
    out.push({ group: null, items: rest, shown: rest, folded: false });
    return out;
  });
  const grouped = $derived(app.groupsOn && app.groups.length > 0);

  /* Dragging a project onto a group: `text/sijil-project` only, so a
   * Library row or a file from Explorer never lands here. `dropOn` is the
   * group under the pointer, 0 for "no group". */
  let dropOn = $state<number | null>(null);
  const isProjectDrag = (e: DragEvent) => !!e.dataTransfer?.types.includes('text/sijil-project');
  function dragStart(e: DragEvent, p: Project) {
    e.dataTransfer?.setData('text/sijil-project', String(p.id));
    if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move';
  }
  function over(e: DragEvent, gid: number) {
    if (!isProjectDrag(e)) return;
    e.preventDefault();
    dropOn = gid;
  }
  function drop(e: DragEvent, gid: number) {
    if (!isProjectDrag(e)) return;
    e.preventDefault();
    e.stopPropagation();
    dropOn = null;
    const pid = Number(e.dataTransfer?.getData('text/sijil-project'));
    if (pid) app.moveToGroup(pid, gid || null);
  }

  function draftKey(e: KeyboardEvent) {
    const box = e.currentTarget as HTMLInputElement;
    if (e.key === 'Enter') { e.preventDefault(); app.saveGroupDraft(box.value); }
    // Esc stops here: the window's Esc would close other things too.
    else if (e.key === 'Escape') { e.stopPropagation(); app.groupDraft = null; }
  }

  const menuGroup = $derived(app.menu?.id === 'rail-group' ? (app.menu.item as ProjectGroup) : null);
  const allFolded = $derived(app.groups.length > 0 && app.groups.every(g => app.groupFolded(g.id)));
  function foldAll(fold: boolean) {
    app.setSetting('rail_groups_folded', fold ? app.groups.map(g => String(g.id)) : []);
  }

  function openPlace(pid: number, e: MouseEvent) {
    if (e.ctrlKey) app.openWindow(pid); else app.go(pid);
  }
  function middle(pid: number, e: MouseEvent) {
    if (e.button === 1) { e.preventDefault(); app.openWindow(pid); }
  }
  const isHere = (pid: number) => app.pid === pid && app.view === 'place';
  /** A project's open Claude sessions, for its tooltip - with what follows. */
  function liveWords(open: any[]) {
    if (!open.length) return '';
    const busy = open.filter(x => x.status === 'busy').length;
    const n = open.length === 1 ? 'A Claude session is open' : `${open.length} Claude sessions are open`;
    return `${n} here${busy ? ` - ${busy === open.length && open.length === 1 ? 'working' : `${busy} working`}` : ' - waiting for you'}${String.fromCharCode(10)}`;
  }
  const away = (pid: number) => app.openPlaces.includes(pid);
</script>

{#if !app.focused}
<aside class="rail shrink-0 flex flex-col min-h-0" class:w-[60px]={app.settings.rail_collapsed} class:w-[248px]={!app.settings.rail_collapsed}>
  {#if !app.settings.rail_collapsed}
    <div class="flex-1 min-h-0 flex flex-col">
      <div class="px-4 pt-4 pb-3 flex items-center gap-2.5">
        <img src="/app/icon.png" alt="" class="app-mark w-8 h-8 shrink-0" draggable="false">
        <div class="leading-tight min-w-0">
          <div class="flex items-center gap-1.5">
            <span class="font-display text-[15px] font-bold tracking-tight">Sijil</span>
            <button class="ver-pill" onclick={() => app.openSheet('news')} title="Sijil {app.version} — what's new">
              <span>v{app.version}</span>
            </button>
          </div>
          <div class="text-[10.5px] text-ink-4 truncate">Claude's work, and yours</div>
        </div>
        <button class="icon-btn icon-btn-sm ml-auto -mr-1.5" title="Collapse the sidebar  (Ctrl+B)" onclick={() => app.toggleSetting('rail_collapsed')}>
          <Icon name="panelClose" size={15} />
        </button>
      </div>

      <div class="px-3">
        <button class="jump" onclick={() => app.openSheet('palette')}>
          <Icon name="search" size={14} />
          <span>Jump to…</span>
          <span class="ml-auto flex gap-0.5"><kbd>Ctrl</kbd><kbd>K</kbd></span>
        </button>
        <button class="jump mt-1.5" onclick={() => app.openSheet('everywhere')}>
          <Icon name="searchAll" size={14} />
          <span class="truncate">Search everywhere</span>
          <span class="ml-auto flex gap-0.5 shrink-0"><kbd>Ctrl</kbd><kbd>⇧F</kbd></span>
        </button>
      </div>

      <nav class="px-3 pt-3">
        <button class="rail-row mb-0.5" class:is-active={app.view === 'dashboard'} style="--c: var(--c-tan)"
                onclick={() => app.act('openDashboard')} title="Every project at a glance  (D)">
          <Icon name="dashboard" size={15} class="text-accent" />
          <span>Dashboard</span>
        </button>
        <div class="group relative">
          <button class="rail-row" class:is-active={isHere(0)} class:is-away={away(0)} style="--c: var(--c-sky)"
                  onclick={e => openPlace(0, e)} onauxclick={e => middle(0, e)}
                  title={away(0) ? 'General is open in its own window - click to switch to it' : 'Notes, todos and pictures that belong to no project  (Ctrl+click: a window of its own)'}>
            <Icon name="globe" size={15} class="text-tone-sky" />
            <span>General</span>
            {#if away(0)}
              <Icon name="newWindow" size={12} class="away-mark group-hover:invisible" />
            {:else}
              <span class="rail-count group-hover:invisible">{(app.general.notes + app.general.todos) || ''}</span>
            {/if}
          </button>
          <button class="icon-btn rail-win" title="Open General in a new window" onclick={e => { e.stopPropagation(); app.openWindow(0); }}>
            <Icon name="newWindow" size={13} />
          </button>
        </div>
      </nav>

      <!-- Only the project list scrolls (3.10): the heading and the filter
           stay in sight. The Library, when shown, scrolls in a block of its
           own above them, never more than a third of the rail. -->
      {#if libraryRail.length}
        <div class="lib-block shrink-0 overflow-y-auto thin-scroll px-3">
          {#each libraryRail as Section}
            <Section />
          {/each}
        </div>
      {/if}

      <div class="shrink-0 px-3">
        <div class="rail-head" class:is-drop={dropOn === 0} role="group" aria-label="Projects"
             ondragover={e => over(e, 0)} ondragleave={() => (dropOn = null)} ondrop={e => drop(e, 0)}>
          <span class="pl-[9px]">Projects</span>
          <span class="flex items-center -mr-1">
            {#if app.groupsOn}
              <button class="icon-btn icon-btn-sm" title="New group of projects" onclick={() => app.startGroup()}>
                <Icon name="layers" size={14} />
              </button>
            {/if}
            <button class="icon-btn icon-btn-sm" title="New project" onclick={() => app.openSheet('project', { project: null })}>
              <Icon name="plus" size={14} />
            </button>
          </span>
        </div>
        {#if app.projects.length > 10}
          <div class="pb-1">
            <input type="search" bind:value={filter} placeholder="Filter projects" class="field min-h-[28px]! h-7! text-[12px]!">
          </div>
        {/if}
        {#if app.groupDraft && !app.groupDraft.id}
          <div class="pb-1">
            <input class="field h-7! min-h-[28px]! text-[12.5px]!" placeholder="Name the group, then Enter"
                   value={app.groupDraft.name} use:autofocus onkeydown={draftKey} onblur={e => app.saveGroupDraft(e.currentTarget.value)}>
          </div>
        {/if}
      </div>

      <div class="flex-1 min-h-0 overflow-y-auto thin-scroll px-3 pb-3">
        {#each sections as sec (sec.group?.id ?? 0)}
          {#if sec.group}
            {@const g = sec.group}
            <div class="group relative mt-1" role="group" aria-label={g.name}
                 ondragover={e => over(e, g.id)} ondragleave={() => (dropOn = null)} ondrop={e => drop(e, g.id)}>
              {#if app.groupDraft?.id === g.id}
                <input class="field h-7! min-h-[28px]! text-[12.5px]!" value={app.groupDraft.name} use:autofocus={'select'}
                       onkeydown={draftKey} onblur={e => app.saveGroupDraft(e.currentTarget.value)}>
              {:else}
                <button class="group-row" class:is-drop={dropOn === g.id} onclick={() => app.foldGroup(g.id)}
                        ondblclick={() => app.startRenameGroup(g)}
                        oncontextmenu={e => app.openContextMenu('rail-group', e, g)}
                        title="{sec.folded ? 'Open' : 'Fold'} {g.name} - drag a project here to add it">
                  <Icon name="chevronRight" size={11} stroke={2.4} class="text-ink-4 lib-chev {sec.folded ? '' : 'is-open'}" />
                  <span class="truncate">{g.name}</span>
                  <span class="rail-count group-hover:invisible">{sec.items.length || ''}</span>
                </button>
                <button data-menu title="Group…" class="icon-btn w-6! h-6! absolute right-1 top-[2px] hidden group-hover:grid"
                        onclick={e => { e.stopPropagation(); app.openMenu('rail-group', e, g); }}>
                  <Icon name="more" size={13} />
                </button>
              {/if}
            </div>
            {#if !sec.folded && !sec.items.length}
              <div class="group-empty" class:is-drop={dropOn === g.id} role="note"
                   ondragover={e => over(e, g.id)} ondragleave={() => (dropOn = null)} ondrop={e => drop(e, g.id)}>
                Drag a project here
              </div>
            {/if}
          {:else if grouped && sec.items.length}
            <div class="group-row is-plain mt-1" class:is-drop={dropOn === 0} role="group" aria-label="Not in a group"
                 ondragover={e => over(e, 0)} ondragleave={() => (dropOn = null)} ondrop={e => drop(e, 0)}>
              <span class="w-[11px] shrink-0"></span>
              <span class="truncate">Not in a group</span>
            </div>
          {/if}
          {#each sec.shown as p (p.id)}
            {@const open = app.liveIn(p.id)}
            <div class="group relative" class:in-group={!!sec.group} draggable="true" role="listitem"
                 ondragstart={e => dragStart(e, p)} ondragend={() => (dropOn = null)}
                 ondragover={e => over(e, sec.group?.id ?? 0)} ondrop={e => drop(e, sec.group?.id ?? 0)}>
              <button class="rail-row" class:is-active={isHere(p.id)} class:is-away={away(p.id)} class:is-live={open.length > 0}
                      style="--c: var(--c-{p.color})"
                      onclick={e => openPlace(p.id, e)} onauxclick={e => middle(p.id, e)}
                      oncontextmenu={e => app.openContextMenu('project', e, p)}
                      title={liveWords(open) + (away(p.id) ? `${p.name} is open in its own window - click to switch to it` : `${p.description || p.name} - Ctrl+click opens it in a new window`)}>
                <span class="dot"></span>
                <span class="truncate">{p.name}</span>
                {#if open.length}<span class="live-dot rail-live" class:is-busy={open.some(x => x.status === 'busy')}></span>{/if}
                {#if away(p.id)}
                  <Icon name="newWindow" size={12} class="away-mark group-hover:invisible" />
                {:else}
                  <span class="rail-count group-hover:invisible">{p.response_count || ''}</span>
                {/if}
              </button>
              <button class="icon-btn rail-win" title="Open in a new window" onclick={e => { e.stopPropagation(); app.openWindow(p.id); }}>
                <Icon name="newWindow" size={13} />
              </button>
            </div>
          {/each}
        {/each}
        {#if app.booted && !app.projects.length}
          <div class="px-2 py-6 text-[12px] text-ink-4 leading-relaxed">
            No projects yet. Sync from Claude, or make one with <b>+</b>.
          </div>
        {/if}
      </div>

      <div class="border-t border-line px-3 py-2.5">
        <button class="rail-row h-8!" onclick={() => app.syncSessions()} title="Read new responses from ~/.claude/projects">
          <Icon name="refresh" size={14} class={app.syncing ? 'animate-spin' : ''} />
          <span class="text-[12.5px]">{app.syncing ? 'Syncing with Claude…' : 'Sync from Claude'}</span>
          {#if app.lastSync && !app.syncing}<span class="rail-count">{fmtDate(app.lastSync)}</span>{/if}
        </button>
        <div class="flex items-center justify-between mt-1.5 px-1">
          <button class="icon-btn" title="Docs & memory of every project  (M)" onclick={() => app.act('openMemory')}><Icon name="book" size={16} /></button>
          <button class="icon-btn" title="Claude sessions & links" onclick={() => app.act('openSessions')}><Icon name="link" size={16} /></button>
          <button class="icon-btn" title="Backup & restore" onclick={() => app.openSheet('backups')}><Icon name="database" size={16} /></button>
          <button class="icon-btn" title="Settings" onclick={() => app.openSheet('settings')}><Icon name="settings" size={16} /></button>
          <button class="icon-btn" title={app.settings.theme === 'dark' ? 'Light theme' : 'Dark theme'} onclick={() => app.toggleTheme()}>
            <Icon name={app.settings.theme === 'dark' ? 'sun' : 'moon'} size={16} />
          </button>
        </div>
      </div>
    </div>
  {:else}
    <!-- the icon strip -->
    <div class="flex-1 min-h-0 flex flex-col items-center py-3 gap-1">
      <button class="mb-0.5" title="Expand the sidebar  (Ctrl+B)" onclick={() => app.toggleSetting('rail_collapsed')}>
        <img src="/app/icon.png" alt="" class="app-mark w-8 h-8" draggable="false">
      </button>
      <button class="ver-pill text-[9px]! mb-1.5" onclick={() => app.openSheet('news')} title="Sijil {app.version} — what's new">v{app.version}</button>
      <button class="icon-btn" title="Jump to…  (Ctrl+K)" onclick={() => app.openSheet('palette')}><Icon name="search" size={16} /></button>
      <button class="icon-btn" title="Search everywhere  (Ctrl+Shift+F)" onclick={() => app.openSheet('everywhere')}><Icon name="searchAll" size={16} /></button>
      <button class="icon-btn strip-btn" class:is-active={isHere(0)} style="--c: var(--c-sky)" title="General" onclick={() => app.go(0)}>
        <Icon name="globe" size={16} class="text-tone-sky" />
      </button>
      {#if app.settings.show_library}
        <button class="icon-btn strip-btn" class:is-active={app.view === 'library'} title="Library (opens the sidebar)" onclick={() => app.toggleSetting('rail_collapsed')}>
          <Icon name="library" size={16} />
        </button>
      {/if}
      <div class="w-6 h-px bg-line my-1.5"></div>
      <div class="flex-1 min-h-0 overflow-y-auto no-scrollbar flex flex-col items-center gap-1.5 w-full py-0.5">
        {#each sections as sec, i (sec.group?.id ?? 0)}
          {#if i && sec.shown.length}<div class="w-4 h-px bg-line my-0.5 shrink-0" title={sec.group?.name || 'Not in a group'}></div>{/if}
          {#each sec.shown as p (p.id)}
            {@const open = app.liveIn(p.id)}
            <button class="rail-badge" class:is-active={isHere(p.id)} class:is-away={away(p.id)} class:is-live={open.length > 0}
                    class:is-busy={open.some(x => x.status === 'busy')} style="--c: var(--c-{p.color})"
                    title="{liveWords(open)}{p.name}{sec.group ? ` · ${sec.group.name}` : ''} - Ctrl+click opens it in a new window" onclick={e => openPlace(p.id, e)} onauxclick={e => middle(p.id, e)}>
              {initials(p.name)}
            </button>
          {/each}
        {/each}
      </div>
      <div class="w-6 h-px bg-line my-1.5"></div>
      <button class="icon-btn" title="Sync from Claude" onclick={() => app.syncSessions()}><Icon name="refresh" size={16} class={app.syncing ? 'animate-spin' : ''} /></button>
      <button class="icon-btn" title="Docs & memory of every project  (M)" onclick={() => app.act('openMemory')}><Icon name="book" size={16} /></button>
      <button class="icon-btn" title="Settings" onclick={() => app.openSheet('settings')}><Icon name="settings" size={16} /></button>
      <button class="icon-btn" title={app.settings.theme === 'dark' ? 'Light theme' : 'Dark theme'} onclick={() => app.toggleTheme()}>
        <Icon name={app.settings.theme === 'dark' ? 'sun' : 'moon'} size={16} />
      </button>
    </div>
  {/if}
</aside>
{/if}

{#if menuGroup && app.menu}
  {@const g = menuGroup}
  {@const at = app.groups.findIndex(x => x.id === g.id)}
  <Menu anchor={app.menu.anchor} width={220}>
    <MenuItem icon="edit" label="Rename" onclick={() => app.startRenameGroup(g)} />
    <MenuItem icon="plus" label="New project in it…" onclick={() => app.openSheet('project', { project: null, group: g.id })} />
    <div class="menu-sep"></div>
    <MenuItem icon="arrowUp" label="Move up" disabled={at <= 0} onclick={() => app.shiftGroup(g, -1)} />
    <MenuItem icon="arrowDown" label="Move down" disabled={at < 0 || at >= app.groups.length - 1} onclick={() => app.shiftGroup(g, 1)} />
    <MenuItem icon={allFolded ? 'unfold' : 'fold'} label={allFolded ? 'Open every group' : 'Fold every group'} onclick={() => foldAll(!allFolded)} />
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Remove the group…" danger onclick={() => app.deleteGroup(g)} />
  </Menu>
{/if}

<style>
  /* A group's heading: quieter than a project, louder than the section
     label above it. */
  .group-row {
    display: flex; align-items: center; gap: 7px;
    width: 100%; height: 28px; padding: 0 9px;
    border-radius: 8px;
    font-size: 12px; font-weight: 600; color: rgb(var(--text-3));
    text-align: start;
    transition: background-color .12s, color .12s;
  }
  button.group-row:hover { background: rgb(var(--surface-3) / .8); color: rgb(var(--text-1)); }
  .group-row.is-plain { font-weight: 500; color: rgb(var(--text-4)); }
  .group-row.is-drop, .group-empty.is-drop {
    background: rgb(var(--accent) / .16); box-shadow: inset 0 0 0 1px rgb(var(--accent) / .5);
  }
  .in-group :global(.rail-row) { padding-left: 22px; }
  /* The Library's own block: a third of the rail at most, so the projects'
     heading and filter below it are always in sight. */
  .lib-block { max-height: 34%; }
  .group-empty {
    margin: 2px 0 4px 22px; padding: 6px 9px;
    border-radius: 8px; border: 1px dashed rgb(var(--line-2));
    font-size: 11.5px; color: rgb(var(--text-4));
  }
</style>
