<!--
  "Create todos from this": the model reads a note or a response and lists
  what is still to do; the user ticks the ones worth keeping, and each
  becomes a todo linked back to where it came from - or puts the list in a
  new note, to decide later which become todos.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { aiName, aiVia } from './who';

  let { note_id = 0, response_id = 0, project_id = null, label = '' }: {
    note_id?: number; response_id?: number; project_id?: number | null; label?: string;
  } = $props();

  let items = $state<{ text: string; on: boolean }[]>([]);
  let busy = $state(true);
  let saving = $state(false);
  let error = $state('');
  const picked = $derived(items.filter(i => i.on && i.text.trim()));
  const place = $derived(project_id ?? app.pid);

  onMount(async () => {
    try {
      const r = await POST('/api/ai/todos', { note_id, response_id });
      items = r.items.map((text: string) => ({ text, on: true }));
    } catch (e: any) { error = String(e.message); } finally { busy = false; }
  });

  async function add() {
    if (!picked.length) return;
    saving = true;
    const links = [...(note_id ? [{ kind: 'note', id: note_id }] : []), ...(response_id ? [{ kind: 'response', id: response_id }] : [])];
    try {
      for (const i of picked) {
        await POST('/api/todos', { text: i.text.trim(), project_id: place, links });
      }
      app.closeSheet();
      app.refreshCounts();
      if (app.tab === 'todos') app.tabDef?.load();
      app.say(`${picked.length} todo${picked.length === 1 ? '' : 's'} added.`, 'sage', () => app.go(place, 'todos'), 'Show');
    } catch (e) { app.fail(e); } finally { saving = false; }
  }

  /** The ticked ones as a list in a new note, nothing made a todo yet. A
   *  response's note points back at it, like any note made from one. */
  async function toNote() {
    if (!picked.length) return;
    saving = true;
    try {
      const text = picked.map(i => `- ${i.text.trim()}`).join('\n');
      const r = await POST('/api/capture', {
        to: 'note', text, title: label ? `Todos from “${label.length > 50 ? `${label.slice(0, 50).trimEnd()}…` : label}”` : 'Todos to decide on', format: 'markdown',
        project_id: place, ...(response_id ? { response_id } : {}),
      });
      app.closeSheet();
      app.refreshCounts();
      app.say('The list is in a new note.', 'sage', () => app.openItem('note', r.item), 'Open');
    } catch (e) { app.fail(e); } finally { saving = false; }
  }
</script>

<Sheet title="Create todos from this" width={620}>
  <div class="px-6 py-4">
    {#if label}<p class="text-[12.5px] text-ink-3 mb-3 truncate">From “{label}”</p>{/if}
    {#if busy}
      <div class="flex items-center gap-2.5 py-8 justify-center text-[13px] text-ink-3">
        <Icon name="sparkle" size={16} class="animate-spin text-accent" /> {aiName()} is reading it…
      </div>
    {:else if error}
      <div class="notice"><Icon name="important" size={15} class="text-tone-rose mt-px" /><p>{error}</p></div>
    {:else if !items.length}
      <div class="py-8 text-center text-[13px] text-ink-3">Nothing left to do in it, as far as {aiName()} can tell.</div>
    {:else}
      <p class="text-[12px] text-ink-4 mb-2">Untick what isn't worth keeping. You can edit each first - or put them in a note and decide later.</p>
      <div class="flex flex-col gap-1.5">
        {#each items as item, i (i)}
          <label class="flex items-start gap-2.5 panel px-3 py-2">
            <input type="checkbox" class="mt-1.5" bind:checked={item.on}>
            <input class="field-bare flex-1 text-[13px] leading-6" class:text-ink-4={!item.on} bind:value={item.text} dir="auto">
          </label>
        {/each}
      </div>
    {/if}
    <div class="flex items-center justify-between gap-3 mt-4">
      <span class="text-[11px] text-ink-4">{aiVia()}</span>
      <div class="flex gap-2 shrink-0">
        <button class="btn btn-ghost" onclick={() => app.closeSheet()}>Cancel</button>
        <button class="btn" disabled={busy || saving || !picked.length} onclick={toNote} title="A new note listing them - none becomes a todo yet">
          <Icon name="note" size={13} />Into a new note</button>
        <button class="btn btn-accent" disabled={busy || saving || !picked.length} onclick={add}>
          Add {picked.length || ''} todo{picked.length === 1 ? '' : 's'}
        </button>
      </div>
    </div>
  </div>
</Sheet>
