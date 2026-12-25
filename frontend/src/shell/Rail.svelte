<!--
  The rail: places down the left. Two shapes - the full rail, and an icon
  strip (Ctrl+B) - which are different layouts, not the same one squeezed. A
  project in a window of its own has no rail: it is that project.
  Ctrl+click or a middle click opens a place in a window of its own.
  Since 3.17 the projects sort themselves: the ones with Claude open, the ones
  worked in this week, and the rest behind one row. Whoever made groups of
  their own (3.8; Settings › General) sees those instead.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { slots } from '$lib/registry';
  import { fmtDate, initials } from '$lib/format';
  import { autofocus } from '$lib/dom';
  import type { Project, ProjectGroup } from '$lib/types';
  import { liveSentence, liveWord, mostUrgent } from '$lib/live';
  import Icon from '../ui/Icon.svelte';
  import Menu from '../ui/Menu.svelte';
  import MenuItem from '../ui/MenuItem.svelte';

  interface Section { key: string; group: ProjectGroup | null; label: string; items: Project[]; shown: Project[]; folded: boolean; toggle?: () => void }
  const WEEK = 7 * 86400;
  /** Up to this many projects fit in sight: no need to fold any away. */
  const FEW = 12;

  /* The user's groups (3.8): each group's projects, in the rail's order, then
   * the projects in none. A folded one still shows the project on screen, so
   * the rail never hides where you are. */
  function ownGroups(): Section[] {
    const known = new Set(app.groups.map(g => g.id));
    const out: Section[] = app.groups.map(g => {
      const items = app.projects.filter(p => p.group_id === g.id);
      const folded = app.groupFolded(g.id);
      return { key: `g${g.id}`, group: g, label: g.name, items, folded, shown: folded ? items.filter(p => isHere(p.id)) : items };
    });
    const rest = app.projects.filter(p => !p.group_id || !known.has(p.group_id));
    out.push({ key: 'rest', group: null, label: app.groups.length ? 'Not in a group' : 'Projects', items: rest, shown: rest, folded: false });
    return out;
  }

  const sections = $derived.by((): Section[] => {
    if (app.groupsOn) return ownGroups();
    const since = Date.now() / 1000 - WEEK;
    const open = app.projects.filter(p => app.liveIn(p.id).length);
    const others = app.projects.filter(p => !open.includes(p));
    const few = app.projects.length <= FEW;
    const week = few ? [] : others.filter(p => (p.last_activity || 0) > since);
    const rest = others.filter(p => !week.includes(p));
    const folded = !few && !app.settings.rail_all_open;
    const plain = (key: string, label: string, items: Project[]): Section => ({ key, group: null, label, items, shown: items, folded: false });
    return [
      ...(open.length ? [plain('open', 'Claude is open', open)] : []),
      ...(week.length ? [plain('week', 'This week', week)] : []),
      { ...plain('rest', open.length || week.length ? 'Other projects' : 'Projects', rest), folded,
        shown: folded ? rest.filter(p => isHere(p.id)) : rest,
        toggle: few ? undefined : () => app.toggleSetting('rail_all_open') },
    ];
  });

  const openNow = $derived(sections.find(s => s.key === 'open'));

  /* Dragging a project onto a group: `text/sijil-project` only, so a
   * file from Explorer never lands here. `dropOn` is the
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
    const nl = String.fromCharCode(10);
    if (open.length === 1) return `A Claude session is open here - ${liveSentence(open[0]).toLowerCase()}${nl}`;
    return `${open.length} Claude sessions are open here:${nl}${open.map(x => `  ${x.name || 'a session'} - ${liveWord(x)}`).join(nl)}${nl}`;
  }
  const away = (pid: number) => app.openPlaces.includes(pid);
  /** Sessions waiting on a question to the user, everywhere: Home's mark. */
  const asking = $derived(app.live.filter(x => x.status === 'waiting').length);
</script>

{#snippet badges(sec: Section)}
  {#each sec.shown as p (p.id)}
    {@const open = app.liveIn(p.id)}
    <button class="rail-badge" class:is-active={isHere(p.id)} class:is-away={away(p.id)} class:is-live={open.length > 0}
            class:is-busy={mostUrgent(open) === 'busy'} class:is-asks={mostUrgent(open) === 'asks'} style="--c: var(--c-{p.color})"
            title="{liveWords(open)}{p.name}{sec.group ? ` · ${sec.label}` : ''} - Ctrl+click opens it in a new window" onclick={e => openPlace(p.id, e)} onauxclick={e => middle(p.id, e)}>
      {initials(p.name)}
    </button>
  {/each}
{/snippet}

{#snippet section(sec: Section)}
  {#if sec.group}
    {@const g = sec.group}
    <div class="group relative mt-2" role="group" aria-label={g.name}
         ondragover={e => over(e, g.id)} ondragleave={() => (dropOn = null)} ondrop={e => drop(e, g.id)}>
      {#if app.groupDraft?.id === g.id}
        <input class="field h-7! min-h-[28px]! text-[12.5px]!" value={app.groupDraft.name} use:autofocus={'select'}
               onkeydown={draftKey} onblur={e => app.saveGroupDraft(e.currentTarget.value)}>
      {:else}
        <button class="rail-head" class:is-drop={dropOn === g.id} onclick={() => app.foldGroup(g.id)}
                ondblclick={() => app.startRenameGroup(g)}
                oncontextmenu={e => app.openContextMenu('rail-group', e, g)}
                title="{sec.folded ? 'Open' : 'Fold'} {g.name} - drag a project here to add it">
          <Icon name="chevronRight" size={11} stroke={2.4} class="fold-chev {sec.folded ? '' : 'is-open'}" />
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
  {:else}
    {@const last = sec.key === 'rest'}
    <div class="flex items-center mt-3" role="group" aria-label={sec.label}
         ondragover={e => over(e, 0)} ondragleave={() => (dropOn = null)} ondrop={e => drop(e, 0)}>
      {#if sec.toggle}
        <button class="rail-head" aria-expanded={!sec.folded} onclick={sec.toggle}
                title={sec.folded ? 'Show the projects quiet for a week or more' : 'Fold them away'}>
          <Icon name="chevronRight" size={11} stroke={2.4} class="fold-chev {sec.folded ? '' : 'is-open'}" />
          <span class="truncate">{sec.label}</span>
          <span class="rail-count">{sec.items.length}</span>
        </button>
      {:else}
        <div class="rail-head" class:is-drop={dropOn === 0}>
          <span class="truncate">{sec.label}</span>
          {#if !last}<span class="rail-count">{sec.items.length}</span>{/if}
        </div>
      {/if}
      {#if last}
        {#if app.groupsOn}
          <button class="icon-btn icon-btn-sm" title="New group of projects" onclick={() => app.startGroup()}><Icon name="layers" size={14} /></button>
        {/if}
      {/if}
    </div>
  {/if}
  {#each sec.shown as p (p.id)}
    {@const open = app.liveIn(p.id)}
    <div class:in-group={!!sec.group} draggable={app.groupsOn ? 'true' : 'false'} role="listitem"
         ondragstart={e => dragStart(e, p)} ondragend={() => (dropOn = null)}
         ondragover={e => over(e, sec.group?.id ?? 0)} ondrop={e => drop(e, sec.group?.id ?? 0)}>
      <button class="rail-row" class:is-active={isHere(p.id)} class:is-away={away(p.id)}
              style="--c: var(--c-{p.color})"
              onclick={e => openPlace(p.id, e)} onauxclick={e => middle(p.id, e)}
              oncontextmenu={e => app.openContextMenu('project', e, p)}
              title={liveWords(open) + (away(p.id) ? `${p.name} is open in its own window - click to switch to it` : `${p.description || p.name} - Ctrl+click opens it in a new window`)}>
        <span class="dot"></span>
        <span class="truncate">{p.name}</span>
        {#if open.length}
          {@const st = mostUrgent(open)}
          <span class="rail-live" class:is-busy={st === 'busy'} class:is-asks={st === 'asks'}>{st === 'asks' ? 'needs you' : st === 'busy' ? 'working' : 'idle'}</span>
        {/if}
        {#if away(p.id)}<Icon name="newWindow" size={12} class="away-mark" />{/if}
      </button>
    </div>
  {/each}
{/snippet}

{#if !app.focused}
<aside class="rail shrink-0 flex flex-col min-h-0" class:w-[60px]={app.settings.rail_collapsed} class:w-[248px]={!app.settings.rail_collapsed}>
  {#if !app.settings.rail_collapsed}
    <div class="flex-1 min-h-0 flex flex-col">
      <div class="px-4 pt-4 pb-3 flex items-center gap-2.5">
        <img src="/app/icon.png" alt="" class="app-mark w-7 h-7 shrink-0" draggable="false">
        <span class="font-display text-[15px] font-bold tracking-tight">Sijil</span>
        <button class="icon-btn icon-btn-sm ml-auto -mr-1.5" title="Collapse the sidebar  (Ctrl+B)" onclick={() => app.toggleSetting('rail_collapsed')}>
          <Icon name="panelClose" size={15} />
        </button>
      </div>

      <div class="px-3">
        <button class="jump" onclick={() => app.openSheet('search')}>
          <Icon name="search" size={14} />
          <span>Search or jump to</span>
          <span class="ml-auto flex gap-0.5"><kbd>Ctrl</kbd><kbd>K</kbd></span>
        </button>
      </div>

      <nav class="px-3 pt-3">
        <button class="rail-row mb-0.5" class:is-active={app.view === 'home'} style="--c: var(--c-tan)"
                onclick={() => app.act('openHome')} title="What needs you, what is running, where you left off  (D)">
          <Icon name="home" size={15} class="text-accent" />
          <span>Home</span>
          {#if asking}<span class="rail-live is-asks" title="{asking} Claude session{asking === 1 ? '' : 's'} waiting for you">{asking} need{asking === 1 ? 's' : ''} you</span>{/if}
        </button>
        <button class="rail-row" class:is-active={isHere(0)} class:is-away={away(0)} style="--c: var(--c-sky)"
                onclick={e => openPlace(0, e)} onauxclick={e => middle(0, e)}
                title={away(0) ? 'General is open in its own window - click to switch to it' : 'Notes, todos and pictures that belong to no project  (Ctrl+click: a window of its own)'}>
          <Icon name="globe" size={15} class="text-tone-sky" />
          <span>General</span>
          {#if away(0)}<Icon name="newWindow" size={12} class="away-mark" />{/if}
        </button>
      </nav>

      <!-- Where Claude is open stays in sight while the rest scrolls (3.19);
           many at once scroll by themselves, never past half the rail. -->
      {#if openNow}
        <div class="shrink-0 max-h-[45%] overflow-y-auto thin-scroll px-3 pb-2 border-b border-line">{@render section(openNow)}</div>
      {/if}
      <div class="flex-1 min-h-0 overflow-y-auto thin-scroll px-3 pb-3">
        {#if app.groupDraft && !app.groupDraft.id}
          <div class="pt-3">
            <input class="field h-7! min-h-[28px]! text-[12.5px]!" placeholder="Name the group, then Enter"
                   value={app.groupDraft.name} use:autofocus onkeydown={draftKey} onblur={e => app.saveGroupDraft(e.currentTarget.value)}>
          </div>
        {/if}
        {#each sections.filter(x => x.key !== 'open') as sec (sec.key)}{@render section(sec)}{/each}
        {#if app.booted && !app.projects.length}
          <div class="px-2 py-6 text-[12px] text-ink-4 leading-relaxed">
            No projects yet. A project appears here once Claude Code has worked in a folder.
          </div>
        {/if}
      </div>

      <!-- The foot: one row of icons (3.18; rows with words in 3.17 - the
           user found the line of icons better). Each says itself on hover. -->
      <div class="border-t border-line px-3 py-2">
        {#if app.update.version}
          <button class="rail-row h-8! text-accent! mb-1" onclick={() => app.act('openTool', 'updates')} title="A newer version of Sijil">
            <Icon name="download" size={15} /><span class="text-[12.5px]">Sijil {app.update.version} is out</span>
          </button>
        {/if}
        <div class="flex items-center gap-1">
          <button class="icon-btn" onclick={() => app.syncSessions()}
                  title={`Sync: read new turns from Claude now${app.lastSync ? ` - last ${fmtDate(app.lastSync)}` : ''}${app.settings.live_sync ? '. Live sync does it every 30 seconds' : ''}  (R)`}>
            <Icon name="refresh" size={16} class={app.syncSpins ? 'animate-spin' : ''} />
          </button>
          <button class="icon-btn strip-btn" class:is-active={app.view === 'tools'} style="--c: var(--c-tan)" onclick={() => app.act('openTool')}
                  title="Tools: folders, clean up, what changed, backups, updates">
            <Icon name="wand" size={16} />
          </button>
          <button class="icon-btn" onclick={() => app.openSheet('settings')} title="Settings"><Icon name="settings" size={16} /></button>
          <span class="flex-1"></span>
          {#if app.syncSpins}<span class="text-[11px] text-ink-4">Syncing…</span>{/if}
        </div>
      </div>
    </div>
  {:else}
    <!-- the icon strip -->
    <div class="flex-1 min-h-0 flex flex-col items-center py-3 gap-1">
      <button class="mb-0.5" title="Expand the sidebar  (Ctrl+B)" onclick={() => app.toggleSetting('rail_collapsed')}>
        <img src="/app/icon.png" alt="" class="app-mark w-8 h-8" draggable="false">
      </button>
      <button class="icon-btn" title="Search or jump to  (Ctrl+K)" onclick={() => app.openSheet('search')}><Icon name="search" size={16} /></button>
      <button class="icon-btn strip-btn" class:is-active={app.view === 'home'} style="--c: var(--c-tan)"
              title={asking ? `Home - ${asking} waiting for you  (D)` : 'Home  (D)'} onclick={() => app.act('openHome')}>
        <Icon name="home" size={16} class={asking ? 'text-tone-amber' : 'text-accent'} />
      </button>
      <button class="icon-btn strip-btn" class:is-active={isHere(0)} style="--c: var(--c-sky)" title="General" onclick={() => app.go(0)}>
        <Icon name="globe" size={16} class="text-tone-sky" />
      </button>
      <div class="w-6 h-px bg-line my-1.5"></div>
      {#if openNow}
        <div class="shrink-0 max-h-[45%] overflow-y-auto no-scrollbar flex flex-col items-center gap-1.5 w-full py-0.5">{@render badges(openNow)}</div>
        <div class="w-4 h-px bg-line my-1 shrink-0"></div>
      {/if}
      <div class="flex-1 min-h-0 overflow-y-auto no-scrollbar flex flex-col items-center gap-1.5 w-full py-0.5">
        {#each sections.filter(x => x.key !== 'open') as sec, i (sec.key)}
          {#if i && sec.shown.length}<div class="w-4 h-px bg-line my-0.5 shrink-0" title={sec.label}></div>{/if}
          {@render badges(sec)}
        {/each}
      </div>
      <div class="w-6 h-px bg-line my-1.5"></div>
      <button class="icon-btn" title="Sync from Claude" onclick={() => app.syncSessions()}><Icon name="refresh" size={16} class={app.syncSpins ? 'animate-spin' : ''} /></button>
      <button class="icon-btn strip-btn" class:is-active={app.view === 'tools'} style="--c: var(--c-tan)" onclick={() => app.act('openTool')}
              title={app.update.version ? `Tools - Sijil ${app.update.version} is out` : 'Tools'}><Icon name="wand" size={16} class={app.update.version ? 'text-accent' : ''} /></button>
      <button class="icon-btn" title="Settings" onclick={() => app.openSheet('settings')}><Icon name="settings" size={16} /></button>
    </div>
  {/if}
</aside>
{/if}

{#if menuGroup && app.menu}
  {@const g = menuGroup}
  {@const at = app.groups.findIndex(x => x.id === g.id)}
  <Menu anchor={app.menu.anchor} width={220}>
    <MenuItem icon="edit" label="Rename" onclick={() => app.startRenameGroup(g)} />
    <div class="menu-sep"></div>
    <MenuItem icon="arrowUp" label="Move up" disabled={at <= 0} onclick={() => app.shiftGroup(g, -1)} />
    <MenuItem icon="arrowDown" label="Move down" disabled={at < 0 || at >= app.groups.length - 1} onclick={() => app.shiftGroup(g, 1)} />
    <MenuItem icon={allFolded ? 'unfold' : 'fold'} label={allFolded ? 'Open every group' : 'Fold every group'} onclick={() => foldAll(!allFolded)} />
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Remove the group…" danger onclick={() => app.deleteGroup(g)} />
  </Menu>
{/if}

<style>
  .group-empty.is-drop {
    background: rgb(var(--accent) / .16); box-shadow: inset 0 0 0 1px rgb(var(--accent) / .5);
  }
  .in-group :global(.rail-row) { padding-left: 22px; }
  .group-empty {
    margin: 2px 0 4px 22px; padding: 6px 9px;
    border-radius: 8px; border: 1px dashed rgb(var(--line-2));
    font-size: 11.5px; color: rgb(var(--text-4));
  }
</style>
