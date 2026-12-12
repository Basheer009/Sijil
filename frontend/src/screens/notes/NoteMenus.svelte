<!--
  The Notes tab's menus: the note's ⋯ (whatever is not on its bar), a note
  row's right-click, a folder's right-click and ⋯.
-->
<script lang="ts">
  import { GET } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { LINE_TOOLS, firstLine } from '$lib/text';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { notes, type Note } from './store.svelte';
  import { noteUI } from './ui.svelte';
  import { TOOLS, DEFAULT_TOOLBAR } from './tools';
  import type { Folder } from '$lib/types';

  const onBar = $derived(new Set<string>(app.settings.note_toolbar || DEFAULT_TOOLBAR));
  const off = (key: string) => !onBar.has(key);
  const lineTools = Object.entries(LINE_TOOLS).map(([key, t]: [string, any]) => ({ key, label: t.label, run: t.run }));

  /** A row's whole text: the list holds only the head of each note. */
  async function fullText(n: Note) {
    if (n.id === notes.current?.id) return notes.text();
    return (await GET(`/api/notes/${n.id}`)).body as string;
  }

  async function copyRow(n: Note) { app.copyText(await fullText(n), 'Note copied.'); }
  async function todoFrom(n: Note) {
    const text = await fullText(n);
    app.sendTo('todo', { text: notes.label({ ...n, body: text }), note_id: n.id, project_id: n.project_id || 0 });
  }
  async function linkFrom(n: Note) {
    app.act('linkTodo', { note_id: n.id, project_id: n.project_id || 0, text: firstLine(await fullText(n)) || notes.label(n),
      onLinked: () => notes.refreshLinks(n.id) });
  }

  /** A request about a note reads what is saved: the open one is saved first. */
  async function ai(action: string, n: Note) {
    if (n.id === notes.current?.id) await notes.flush();
    app.act(action, { note_id: n.id, project_id: n.project_id || 0, label: notes.label(n) });
  }

  /** "Merge with…" from one note: start a selection with it in. */
  function mergeWith(n: Note) {
    notes.selected.clear();
    notes.selected.add(n.id);
    app.say('Ctrl+click the notes to merge into it, then Merge.', 'tan');
  }
</script>

{#if app.menu?.id === 'note' && notes.current}
  {@const n = notes.current}
  <Menu anchor={app.menu.anchor} width={260}>
    <div class="px-2 pt-1 pb-1 label mb-0!">Format</div>
    <MenuItem checked={!!n.plain} label="Text — always edited, as typed" onclick={() => notes.setFormat(false)} />
    <MenuItem checked={!n.plain} label="Markdown — reads rendered" onclick={() => notes.setFormat(true)} />
    <div class="menu-sep"></div>
    {#if notes.editing}
      {#if off('find')}<MenuItem icon="search" label="Find" keys="Ctrl+F" onclick={() => noteUI.find.show(false)} />{/if}
      {#if off('replace')}<MenuItem icon="replace" label="Replace" keys="Ctrl+H" onclick={() => noteUI.find.show(true)} />{/if}
      <MenuItem icon="hash" label="Go to line…" keys="Ctrl+G" onclick={() => noteUI.find.showGoto()} />
      <MenuItem checked={!!app.setting('note_wrap')} label="Word wrap" keys="Alt+Z" keep onclick={() => app.toggleHere('note_wrap')} />
      <MenuItem checked={!!app.setting('note_line_numbers')} label="Line numbers" keep onclick={() => app.toggleHere('note_line_numbers')} />
      <div class="menu-sep"></div>
      <div class="px-2 pt-1 pb-1 label mb-0!">Lines <span class="normal-case tracking-normal font-normal">— selection, or all</span></div>
      {#each lineTools as t (t.key)}
        <MenuItem icon="wand" label={t.label} onclick={() => noteUI.editor?.transform(t.run)} />
      {/each}
      <div class="menu-sep"></div>
    {/if}
    {#if off('pin')}<MenuItem icon="pin" label={n.pinned ? 'Unpin' : 'Pin to the top'} onclick={() => notes.togglePin()} />{/if}
    {#if off('copy')}<MenuItem icon="copy" label="Copy all of it" onclick={() => noteUI.run('copy')} />{/if}
    {#if off('export')}<MenuItem icon="download" label="Export a copy…" keys="Ctrl+Shift+S" onclick={() => notes.exportOne()} />{/if}
    <MenuItem icon="arabic" label="Repair reversed Arabic" onclick={() => notes.fixArabic(text => noteUI.editor?.transform(() => text))} />
    <div class="menu-sep"></div>
    {#if n.source_response_id}
      <MenuItem icon="responses" label="The response this came from" onclick={() => app.act('peekResponse', n.source_response_id)} />
    {/if}
    {#if off('todo')}<MenuItem icon="todo" label="Make a todo from this" onclick={() => noteUI.run('todo')} />{/if}
    {#if off('link')}<MenuItem icon="link" label="Link to a todo…" onclick={() => noteUI.run('link')} />{/if}
    <MenuItem icon="move" label={n.project_id ? 'Move to another project…' : 'Move to a project…'} onclick={() => app.act('move', n, 'note')} />
    <MenuItem icon="collapse" label="Merge with other notes…" onclick={() => mergeWith(n)} />
    {#if app.settings.ai_enabled}
      <div class="menu-sep"></div>
      <div class="px-2 pt-1 pb-1 label mb-0!">Ask AI</div>
      <MenuItem icon="chat" label="Ask about this…" onclick={() => ai('aiAsk', n)} />
      {#if !n.title}<MenuItem icon="sparkle" label="Suggest a title" onclick={() => noteUI.suggestTitle()} />{/if}
      <MenuItem icon="sparkle" label="Create todos from this…" onclick={() => ai('aiTodos', n)} />
      <MenuItem icon="link" label="Link to related todos…" onclick={() => ai('aiLinkTodos', n)} />
      <MenuItem icon="sparkle" label="Related, read by AI…" onclick={() => ai('aiRelated', n)} />
    {/if}
    {#if off('archive')}<MenuItem icon="archive" label={n.archived ? 'Restore from archive' : 'Archive'} onclick={() => notes.archive()} />{/if}
    {#if off('delete')}
      <div class="menu-sep"></div>
      <MenuItem icon="trash" danger label="Delete note" onclick={() => notes.remove()} />
    {/if}
    <div class="menu-sep"></div>
    <MenuItem icon="settings" label="Customize the bar…" onclick={() => app.openSheet('note-toolbar')} />
  </Menu>
{/if}

{#if app.menu?.id === 'note-row'}
  {@const n = app.menu.item as Note}
  {@const picked = notes.selected.size > 1 && notes.selected.has(n.id)}
  <Menu anchor={app.menu.anchor} width={250}>
    {#if picked}
      <div class="px-2 pt-1 pb-1 label mb-0!">{notes.selected.size} selected</div>
      <MenuItem icon="collapse" label="Merge them into one" onclick={() => notes.merge()} />
      <MenuItem icon="download" label="Export them…" onclick={() => notes.exportMany()} />
      <MenuItem icon="x" label="Clear the selection" onclick={() => notes.selected.clear()} />
      <div class="menu-sep"></div>
    {/if}
    <MenuItem icon="open" label="Open" onclick={() => notes.open(n)} />
    {#if !n.plain}<MenuItem icon="edit" label="Edit" onclick={async () => { await notes.open(n, 'edit'); noteUI.edit(); }} />{/if}
    <div class="menu-sep"></div>
    <MenuItem icon="pin" label={n.pinned ? 'Unpin' : 'Pin to the top'} onclick={() => notes.togglePin(n)} />
    <div class="menu-sep"></div>
    <MenuItem icon="copy" label="Copy all of it" onclick={() => copyRow(n)} />
    <MenuItem icon="download" label="Export a copy…" onclick={() => notes.exportOne(n)} />
    <MenuItem icon="todo" label="Make a todo from this" onclick={() => todoFrom(n)} />
    <MenuItem icon="link" label="Link to a todo…" onclick={() => linkFrom(n)} />
    <MenuItem icon="code" label={n.plain ? 'Make it Markdown' : 'Make it text'} onclick={() => notes.setFormat(!!n.plain, n)} />
    {#if app.settings.ai_enabled}
      <MenuItem icon="chat" label="Ask AI about this…" onclick={() => ai('aiAsk', n)} />
      <MenuItem icon="sparkle" label="Create todos from this…" onclick={() => ai('aiTodos', n)} />
    {/if}
    {#if app.overview.folders.length > 1}
      <div class="menu-sep"></div>
      <div class="px-2 pt-1 pb-1 label mb-0!">Move to folder</div>
      {#each app.overview.folders.filter(f => f.id !== n.folder_id) as f (f.id)}
        <MenuItem icon="folder" label={f.name} onclick={() => notes.moveToFolder(n, f.id)} />
      {/each}
    {/if}
    <MenuItem icon="move" label={n.project_id ? 'Move to another project…' : 'Move to a project…'} onclick={() => app.act('move', n, 'note')} />
    <div class="menu-sep"></div>
    <MenuItem icon={notes.selected.has(n.id) ? 'x' : 'selected'} label={notes.selected.has(n.id) ? 'Unselect' : 'Select'} keys="Ctrl+click" onclick={() => notes.toggleSelect(n.id)} />
    <MenuItem icon="archive" label={n.archived ? 'Restore from archive' : 'Archive'} onclick={() => notes.archive(n)} />
    <MenuItem icon="trash" danger label="Delete" onclick={() => notes.remove(n)} />
  </Menu>
{/if}

{#if app.menu?.id === 'note-folder'}
  {@const f = app.menu.item as Folder}
  {@const folded = (app.settings.notes_folded || []).includes(`f${f.id}`)}
  <Menu anchor={app.menu.anchor} width={220}>
    <MenuItem icon="plus" label="New note here" onclick={() => notes.create('', f.id)} />
    <div class="menu-sep"></div>
    <MenuItem icon={folded ? 'unfold' : 'fold'} label={folded ? 'Unfold' : 'Fold'} onclick={() => notes.toggleFold(`f${f.id}`)} />
    <MenuItem icon="download" label="Export the folder…" onclick={() => notes.exportMany({ folder_id: f.id })} />
    <MenuItem icon="edit" label="Rename" onclick={() => notes.startRename(f)} />
    <MenuItem icon="trash" danger label="Delete folder…" onclick={() => notes.deleteFolder(f)} />
  </Menu>
{/if}

<!-- Why an item is here: the note's telling words it shares. -->
{#snippet shared(x: { shared?: string[] })}
  {#if x.shared?.length}<span class="rel-shared">{x.shared.join(' · ')}</span>{/if}
{/snippet}

{#if app.menu?.id === 'note-related'}
  {@const r = app.menu.item}
  <Menu anchor={app.menu.anchor} width={340}>
    {#if !r}
      <div class="px-3 py-3 text-[12px] text-ink-4">Looking through the notebook…</div>
    {:else if !r.notes.length && !r.responses.length && !r.todos.length}
      <div class="px-3 py-3 text-[12px] text-ink-4">Nothing else shares enough of this note's words{r.terms.length ? ` (${r.terms.slice(0, 4).join(', ')})` : ''} to be about the same thing.</div>
    {:else}
      {#if r.terms.length}
        <div class="px-2.5 pt-1.5 pb-2 flex flex-wrap gap-1">
          {#each r.terms.slice(0, 6) as t (t)}<span class="chip chip-quiet h-[18px]! text-[10.5px]!">{t}</span>{/each}
        </div>
      {/if}
      {#if r.notes.length}<div class="px-2 pt-1 pb-1 label mb-0!">Notes</div>{/if}
      {#each r.notes as x (x.id)}
        <MenuItem icon="note" onclick={() => app.openItem('note', x)}>
          <span class="rel-row"><span class="truncate">{x.title || firstLine(x.body) || 'Untitled'}</span>{@render shared(x)}</span>
          {#if x.project_id !== notes.current?.project_id}<span class="menu-key">{x.project_name || 'General'}</span>{/if}
        </MenuItem>
      {/each}
      {#if r.responses.length}<div class="px-2 pt-2 pb-1 label mb-0!">Sessions</div>{/if}
      {#each r.responses as x (x.id)}
        <MenuItem icon="responses" onclick={() => app.act('peekResponse', x.id)}>
          <span class="rel-row"><span class="truncate">{firstLine(x.prompt) || firstLine(x.body) || 'A response'}</span>{@render shared(x)}</span>
          <span class="menu-key">{x.project_name || ''}</span>
        </MenuItem>
      {/each}
      {#if r.todos.length}<div class="px-2 pt-2 pb-1 label mb-0!">Open todos</div>{/if}
      {#each r.todos as x (x.id)}
        <MenuItem icon="todo" onclick={() => app.openItem('todo', x)}>
          <span class="rel-row"><span class="truncate">{firstLine(x.text)}</span>{@render shared(x)}</span>
          {#if x.project_id !== notes.current?.project_id}<span class="menu-key">{x.project_name || 'General'}</span>{/if}
        </MenuItem>
      {/each}
    {/if}
    {#if r && app.settings.ai_enabled && notes.current}
      <div class="menu-sep"></div>
      <MenuItem icon="sparkle" label="Ask AI to read for better matches…" onclick={() => ai('aiRelated', notes.current!)} />
    {/if}
  </Menu>
{/if}

<style>
  .rel-row { display: flex; flex-direction: column; flex: 1; min-width: 0; line-height: 1.25; padding-block: 1px; }
  .rel-shared { font-size: 10.5px; color: rgb(var(--text-4)); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
