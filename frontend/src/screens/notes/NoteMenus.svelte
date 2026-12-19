<!--
  The Notes tab's menus: the note's ⋯ and the two it opens, a note row's
  right-click, a folder's right-click and ⋯.
-->
<script lang="ts">
  import { GET } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { ARABIC } from '$lib/render';
  import { LINE_TOOLS, firstLine } from '$lib/text';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { notes, type Note } from './store.svelte';
  import { noteUI } from './ui.svelte';
  import type { Folder } from '$lib/types';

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
  /** A request about a note reads what is saved: the open one is saved first. */
  async function ai(action: string, n: Note) {
    if (n.id === notes.current?.id) await notes.flush();
    app.act(action, { note_id: n.id, project_id: n.project_id || 0, label: notes.label(n) });
  }

</script>

{#if app.menu?.id === 'note' && notes.current}
  {@const n = notes.current}
  <Menu anchor={app.menu.anchor} width={244}>
    {#if notes.editing}
      <MenuItem icon="replace" label="Find and replace…" keys="Ctrl+H" onclick={() => noteUI.find.show(true)} />
      <MenuItem icon="wand" label="Lines…" title="Sort, remove duplicates, change case…" onclick={() => app.subMenu('note-lines')} />
      {#if ARABIC.test(notes.draft)}
        <MenuItem icon="arabic" label="Repair reversed Arabic" onclick={() => notes.fixArabic(text => noteUI.editor?.transform(() => text))} />
      {/if}
      <div class="menu-sep"></div>
    {/if}
    <MenuItem icon="todo" label="Make a todo from this" onclick={() => noteUI.run('todo')} />
    <MenuItem icon="link" label="Link to a todo…" onclick={() => noteUI.run('link')} />
    {#if app.settings.ai_enabled}<MenuItem icon="chat" label="Ask AI…" onclick={() => app.subMenu('note-ai')} />{/if}
    <div class="menu-sep"></div>
    <MenuItem icon="download" label="Export a copy…" keys="Ctrl+Shift+S" onclick={() => notes.exportOne()} />
    <MenuItem icon="move" label="Move…" onclick={() => app.act('move', n, 'note')} />
    <MenuItem icon="trash" danger label="Delete" onclick={() => notes.remove()} />
  </Menu>
{/if}

{#if app.menu?.id === 'note-lines'}
  <Menu anchor={app.menu.anchor} width={244}>
    <div class="px-2 pt-1 pb-1 label mb-0!">Lines <span class="normal-case tracking-normal font-normal">— the selection, or all</span></div>
    {#each lineTools as t (t.key)}
      <MenuItem icon="wand" label={t.label} onclick={() => noteUI.editor?.transform(t.run)} />
    {/each}
  </Menu>
{/if}

{#if app.menu?.id === 'note-ai' && notes.current}
  {@const n = notes.current}
  <Menu anchor={app.menu.anchor} width={244}>
    <MenuItem icon="chat" label="Ask about this…" onclick={() => ai('aiAsk', n)} />
    <MenuItem icon="todo" label="Create todos from this…" onclick={() => ai('aiTodos', n)} />
    {#if !n.title}<MenuItem icon="sparkle" label="Suggest a title" onclick={() => noteUI.suggestTitle()} />{/if}
  </Menu>
{/if}

{#if app.menu?.id === 'note-row'}
  {@const n = app.menu.item as Note}
  {@const picked = notes.selected.size > 1 && notes.selected.has(n.id)}
  <Menu anchor={app.menu.anchor} width={230}>
    {#if picked}
      <div class="px-2 pt-1 pb-1 label mb-0!">{notes.selected.size} selected</div>
      <MenuItem icon="collapse" label="Merge them into one" onclick={() => notes.merge()} />
      <MenuItem icon="download" label="Export them…" onclick={() => notes.exportMany()} />
      <MenuItem icon="x" label="Clear the selection" onclick={() => notes.selected.clear()} />
    {:else}
      <MenuItem icon="open" label="Open" onclick={() => notes.open(n)} />
      <MenuItem icon="copy" label="Copy all of it" onclick={() => copyRow(n)} />
      <MenuItem icon="pin" label={n.pinned ? 'Unpin' : 'Pin to the top'} onclick={() => notes.togglePin(n)} />
      <MenuItem icon="todo" label="Make a todo from this" onclick={() => todoFrom(n)} />
      <MenuItem icon="move" label="Move…" title="To another folder or project" onclick={() => app.act('move', n, 'note')} />
      <MenuItem icon="download" label="Export a copy…" onclick={() => notes.exportOne(n)} />
      <MenuItem icon="archive" label={n.archived ? 'Restore from archive' : 'Archive'} onclick={() => notes.archive(n)} />
      <div class="menu-sep"></div>
      <MenuItem icon="trash" danger label="Delete" onclick={() => notes.remove(n)} />
    {/if}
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
  </Menu>
{/if}

<style>
  .rel-row { display: flex; flex-direction: column; flex: 1; min-width: 0; line-height: 1.25; padding-block: 1px; }
  .rel-shared { font-size: 10.5px; color: rgb(var(--text-4)); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
