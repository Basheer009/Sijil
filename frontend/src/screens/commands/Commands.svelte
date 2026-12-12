<!--
  The Commands tab: saved commands and files the user runs for this place,
  in groups the user names (3.5) - the ones in no group at the top - and,
  since 3.6, in tabs of their own: Main, then the user's, each with a
  badge of its commands. A command or a whole group moves to a tab by its
  menu or by a drag onto the tab. Below Main, a foldable "Suggested"
  section built from the project's own files, which AI can sort through
  on request. The menus and the empty state live here with the list.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import CommandRow from './CommandRow.svelte';
  import { commands, MAIN_TAB, SHELL_LABEL, type Command, type CommandGroup, type CommandTab } from './store.svelte';

  const shelves = $derived(commands.shelves);
  const anyShown = $derived(shelves.some(s => s.items.length));
  const menuCmd = $derived(app.menu?.id === 'command-row' ? (app.menu.item as Command) : null);
  const menuGroup = $derived(app.menu?.id === 'command-group' ? (app.menu.item as CommandGroup) : null);
  const menuTab = $derived(app.menu?.id === 'command-tab' ? (app.menu.item as CommandTab) : null);
  // Suggestions belong to Main: the project's files, not one corner of it.
  const suggestions = $derived(commands.tab === null ? commands.suggestions : []);
  const counts = $derived(commands.tabCounts);
  const hereCount = $derived(counts.get(commands.tab) || 0);
  /** While filtering, the first other tab with a match - when here has
   *  none. Boxed: Main's id is null. */
  const elsewhere = $derived.by((): { id: number | null } | null => {
    if (!app.q.trim() || hereCount) return null;
    for (const id of [null, ...commands.tabs.map(t => t.id)]) {
      if (id !== commands.tab && counts.get(id)) return { id };
    }
    return null;
  });

  /* A command or a group dropped on a tab moves there (3.6). */
  let dropTab = $state<string | null>(null);
  const tabKey = (id: number | null) => String(id ?? 'main');
  function canDrop(e: DragEvent) {
    const types = e.dataTransfer?.types || [];
    return types.includes('text/sijil-command') || types.includes('text/sijil-group');
  }
  function onTabDrop(e: DragEvent, id: number | null) {
    e.preventDefault();
    dropTab = null;
    const cid = Number(e.dataTransfer?.getData('text/sijil-command'));
    const gid = Number(e.dataTransfer?.getData('text/sijil-group'));
    const c = cid ? commands.items.find(x => x.id === cid) : null;
    const g = gid ? commands.groups.find(x => x.id === gid) : null;
    if (c && (c.group_id || commands.tabOf(c) !== id)) commands.setTab(c, id);
    else if (g && commands.groupTab(g) !== id) commands.setGroupTab(g, id);
  }

  /* A command dropped on a group's heading goes to the end of that group. */
  let dropOn = $state<number | null>(null);
  function onGroupDrop(e: DragEvent, g: CommandGroup) {
    e.preventDefault();
    dropOn = null;
    const id = Number(e.dataTransfer?.getData('text/sijil-command'));
    const c = commands.items.find(x => x.id === id);
    if (c && c.group_id !== g.id) commands.setGroup(c, g.id);
  }

  async function moveToNew(c: Command) {
    const name = prompt('A name for the new group')?.trim();
    if (name) commands.setGroup(c, null, false, name);
  }
</script>

<div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
  <div class="max-w-[820px] mx-auto px-8 py-6">
    <div class="flex items-center gap-2 mb-3 px-1">
      <span class="text-[12px] font-semibold text-ink-3">{commands.summary}</span>
      <span class="flex-1"></span>
      {#if !commands.tabs.length}
        <button class="btn btn-sm btn-ghost" onclick={() => commands.newTab()} title="A tab of its own for some of the commands and groups - Deploy, Database…">
          <Icon name="plus" size={13} />New tab
        </button>
      {/if}
      <button class="btn btn-sm" onclick={() => commands.newGroup()} title="A heading to keep commands under - Build, Tests, the server">
        <Icon name="folderPlus" size={13} />New group
      </button>
      <button class="btn btn-sm btn-accent" onclick={() => commands.newCommand()}>
        <Icon name="plus" size={13} />New command
      </button>
    </div>

    {#if commands.tabs.length}
      <!-- The tabs (3.6): Main, then the user's, each with its commands. -->
      <div class="cmd-tabs" role="tablist" aria-label="Command tabs">
        {#each [null, ...commands.tabs] as t (t?.id ?? 0)}
          {@const id = t ? t.id : null}
          <button class="cmd-tab" class:is-active={commands.tab === id} class:is-drop={dropTab === tabKey(id)}
                  role="tab" aria-selected={commands.tab === id}
                  onclick={() => commands.selectTab(id)}
                  ondblclick={() => t && commands.renameTab(t)}
                  oncontextmenu={e => t && app.openContextMenu('command-tab', e, t)}
                  ondragover={e => { if (canDrop(e)) { e.preventDefault(); dropTab = tabKey(id); } }}
                  ondragleave={() => (dropTab = null)} ondrop={e => onTabDrop(e, id)}
                  title={t ? 'Double-click to rename; right-click for more. Drop a command or a group here to move it.' : 'The commands in no tab of their own'}>
            <span class="truncate">{t ? t.name : MAIN_TAB}</span>
            <span class="cmd-tab-count tabular-nums">{counts.get(id) || 0}</span>
          </button>
        {/each}
        <button class="icon-btn icon-btn-sm" title="A new tab" onclick={() => commands.newTab()}><Icon name="plus" size={14} /></button>
      </div>
    {/if}

    {#if elsewhere}
      <div class="cmd-group-empty mb-2">
        Nothing in this tab matches - {counts.get(elsewhere.id)} in
        <button class="link-btn" onclick={() => commands.selectTab(elsewhere.id)}>{commands.tabName(elsewhere.id)}</button>.
      </div>
    {/if}

    {#each shelves as shelf (shelf.group?.id ?? 0)}
      {#if shelf.group}
        {@const g = shelf.group}
        {@const folded = commands.folded.has(g.id) && !app.q.trim()}
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div class="cmd-group-head" class:is-drop={dropOn === g.id}
             draggable={commands.tabs.length ? 'true' : 'false'}
             ondragstart={e => { if (!commands.tabs.length || !e.dataTransfer) return; e.dataTransfer.setData('text/sijil-group', String(g.id)); e.dataTransfer.effectAllowed = 'move'; }}
             oncontextmenu={e => app.openContextMenu('command-group', e, g)}
             ondragover={e => { if (e.dataTransfer?.types.includes('text/sijil-command')) { e.preventDefault(); dropOn = g.id; } }}
             ondragleave={() => (dropOn = null)} ondrop={e => onGroupDrop(e, g)}>
          <button class="flex items-center gap-1.5 min-w-0 flex-1 text-start" onclick={() => commands.toggleFold(g)}
                  title={folded ? 'Unfold the group' : 'Fold the group'}>
            <Icon name={folded ? 'chevronRight' : 'chevronDown'} size={13} stroke={2.2} />
            <Icon name="folder" size={13} class="text-ink-4" />
            <span class="truncate">{g.name}</span>
            <span class="text-ink-4 font-normal tabular-nums">{shelf.items.length}</span>
          </button>
          <span class="cmd-group-tools flex items-center gap-0.5">
            <button class="icon-btn icon-btn-sm" title="A new command in this group"
                    onclick={() => commands.newCommand({ group_id: g.id })}><Icon name="plus" size={13} /></button>
            <button class="icon-btn icon-btn-sm" data-menu title="More" onclick={e => app.openMenu('command-group', e, g)}><Icon name="more" size={13} /></button>
          </span>
        </div>
        {#if !folded}
          {#each shelf.items as c (c.id)}<CommandRow {c} />{/each}
          {#if !shelf.items.length}
            <div class="cmd-group-empty">Nothing here yet - drag a command onto the heading, or use +.</div>
          {/if}
        {/if}
      {:else}
        {#each shelf.items as c (c.id)}<CommandRow {c} />{/each}
      {/if}
    {/each}

    {#if !commands.loading && !commands.items.length && !commands.groups.length}
      <div class="empty py-12!">
        <div class="badge"><Icon name="terminal" size={24} /></div>
        <div class="text-[15px] font-semibold text-ink-1">No saved commands yet</div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">
          Keep the commands you run for this place — a migration, a server restart, the test suite —
          and the scripts and executables you reach for. Each remembers the folder it runs in; Run
          opens a terminal there. <b>Save to Commands</b>, in Sessions, files the ones Claude ran under
          <i>From sessions</i>.
        </div>
        <button class="btn btn-sm" onclick={() => commands.newCommand()}>Add one</button>
      </div>
    {:else if !commands.loading && !anyShown && !app.searching && commands.tab !== null && shelves.length === 1}
      <div class="empty py-10!">
        <div class="text-[14px] font-semibold text-ink-1">Nothing in {commands.tabName(commands.tab)} yet</div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">Drag a command or a group's heading onto this tab's name, or use a row's menu - <i>Move to tab</i>. New commands and groups made here start here.</div>
      </div>
    {:else if !commands.loading && !anyShown && app.searching && !elsewhere}
      <div class="empty py-10!"><div class="text-[14px] font-semibold text-ink-1">No command matches</div></div>
    {/if}

    {#if suggestions.length}
      <div class="mt-7">
        <div class="flex items-center gap-2 px-1">
          <button class="flex items-center gap-1.5 text-[12px] font-semibold text-ink-3 hover:text-ink-1"
                  onclick={() => (commands.suggestOpen = !commands.suggestOpen)}>
            <Icon name={commands.suggestOpen ? 'chevronDown' : 'chevronRight'} size={13} stroke={2.2} />
            <span>Suggested · {suggestions.length}</span>
            <span class="text-ink-4 font-normal">from this project's files</span>
          </button>
          <span class="flex-1"></span>
          {#if app.settings.ai_enabled}
            <button class="btn btn-sm btn-ghost" onclick={() => app.openSheet('commands-ai')}
                    title="Tell AI which of these to add, and into which group">
              <Icon name="sparkle" size={13} />Ask AI to pick…
            </button>
          {/if}
        </div>
        {#if commands.suggestOpen}
          <div class="mt-2 flex flex-col gap-1.5">
            {#each suggestions as s (s.key)}
              <div class="suggest-row">
                <div class="flex-1 min-w-0">
                  <div class="flex items-center gap-2">
                    <span class="list-title truncate">{s.title}</span>
                    <span class="chip chip-quiet shrink-0">{s.kind === 'file' ? 'File' : SHELL_LABEL[s.shell]}</span>
                  </div>
                  <div class="cmd-line mono mt-1" dir="ltr">{s.body}</div>
                  <div class="list-meta mt-1 truncate" title={s.source.path}>{s.source.label}</div>
                </div>
                <div class="flex items-center gap-1 shrink-0">
                  <button class="btn btn-sm btn-accent" onclick={() => commands.addSuggestion(s)}><Icon name="plus" size={12} />Add</button>
                  <button class="btn btn-sm btn-ghost" onclick={() => commands.ignore(s)}>Ignore</button>
                </div>
              </div>
            {/each}
          </div>
        {/if}
      </div>
    {/if}
  </div>
</div>

{#if menuCmd && app.menu}
  {@const c = menuCmd}
  <Menu anchor={app.menu.anchor} width={244}>
    <MenuItem icon={c.kind === 'file' ? 'play' : 'terminal'} label="Run in a new terminal" onclick={() => commands.run(c)} />
    <div class="menu-sep"></div>
    <MenuItem icon="copy" label="Copy the command" onclick={() => commands.copy(c)} />
    <MenuItem icon="move" label="Copy with the folder" onclick={() => commands.copyIn(c)} />
    <MenuItem icon="folderOpen" label="Open the folder" onclick={() => commands.openFolder(c)} />
    {#if app.settings.ai_enabled}
      <MenuItem icon="chat" label="Ask AI about it…" onclick={() => commands.ask(c)} />
      <MenuItem icon="sparkle" label="Title and description by AI…" onclick={() => commands.edit(c, true)} />
    {/if}
    <div class="menu-sep"></div>
    <div class="px-2 pt-1 pb-1 label mb-0!">Move to</div>
    {#each commands.groups as g (g.id)}
      <MenuItem icon="folder" label={g.name} checked={c.group_id === g.id} onclick={() => c.group_id !== g.id && commands.setGroup(c, g.id)} />
    {/each}
    {#if c.group_id}<MenuItem icon="x" label="No group" onclick={() => commands.setGroup(c, null)} />{/if}
    <MenuItem icon="folderPlus" label="A new group…" onclick={() => moveToNew(c)} />
    <div class="menu-sep"></div>
    <div class="px-2 pt-1 pb-1 label mb-0!">Move to tab</div>
    {#each [null, ...commands.tabs] as t (t?.id ?? 0)}
      {@const id = t ? t.id : null}
      <MenuItem icon="select" label={t ? t.name : MAIN_TAB} checked={!c.group_id && commands.tabOf(c) === id}
                onclick={() => (c.group_id || commands.tabOf(c) !== id) && commands.setTab(c, id)} />
    {/each}
    <MenuItem icon="plus" label="A new tab…" onclick={() => commands.toNewTab({ c })} />
    <div class="menu-sep"></div>
    <MenuItem icon="edit" label="Edit" onclick={() => commands.edit(c)} />
    <MenuItem icon="trash" label="Delete" danger onclick={() => commands.remove(c)} />
  </Menu>
{/if}

{#if menuGroup && app.menu}
  {@const g = menuGroup}
  <Menu anchor={app.menu.anchor} width={236}>
    <MenuItem icon="plus" label="New command here" onclick={() => commands.newCommand({ group_id: g.id })} />
    <MenuItem icon="edit" label="Rename…" onclick={() => commands.renameGroup(g)} />
    <MenuItem icon="arrowUp" label="Move up" disabled={commands.groups[0]?.id === g.id} onclick={() => commands.moveGroup(g, -1)} />
    <MenuItem icon="arrowDown" label="Move down" disabled={commands.groups.at(-1)?.id === g.id} onclick={() => commands.moveGroup(g, 1)} />
    <div class="menu-sep"></div>
    <div class="px-2 pt-1 pb-1 label mb-0!">Move to tab, with its commands</div>
    {#each [null, ...commands.tabs] as t (t?.id ?? 0)}
      {@const id = t ? t.id : null}
      <MenuItem icon="select" label={t ? t.name : MAIN_TAB} checked={commands.groupTab(g) === id}
                onclick={() => commands.groupTab(g) !== id && commands.setGroupTab(g, id)} />
    {/each}
    <MenuItem icon="plus" label="A new tab…" onclick={() => commands.toNewTab({ g })} />
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Delete the group, keep its commands" onclick={() => commands.deleteGroup(g)} />
    <MenuItem icon="trash" label="Delete it with its commands" danger onclick={() => commands.deleteGroup(g, true)} />
  </Menu>
{/if}

{#if menuTab && app.menu}
  {@const t = menuTab}
  <Menu anchor={app.menu.anchor} width={232}>
    <MenuItem icon="edit" label="Rename…" onclick={() => commands.renameTab(t)} />
    <MenuItem icon="arrowUp" label="Move left" disabled={commands.tabs[0]?.id === t.id} onclick={() => commands.moveTab(t, -1)} />
    <MenuItem icon="arrowDown" label="Move right" disabled={commands.tabs.at(-1)?.id === t.id} onclick={() => commands.moveTab(t, 1)} />
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Delete the tab - its commands go to {MAIN_TAB}" danger onclick={() => commands.deleteTab(t)} />
  </Menu>
{/if}
