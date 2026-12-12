<!--
  "Link to related todos": the model reads a note or a response against the
  open todos of its place (and General's) and picks the ones it is about;
  the user ticks which to link. A link is the same one "Link to a todo…"
  makes by hand.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { firstLine } from '$lib/text';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { aiName, aiVia, body, type AiTarget } from './who';

  let { target }: { target: AiTarget } = $props();

  interface Pick { id: number; text: string; project_id: number | null; project_name?: string; why: string; links: { kind: string; id: number }[]; on: boolean; linked: boolean }
  let items = $state<Pick[]>([]);
  let considered = $state(0);
  let busy = $state(true);
  let saving = $state(false);
  let error = $state('');

  const link = $derived(target.note_id ? { kind: 'note', id: target.note_id } : { kind: 'response', id: target.response_id || 0 });
  const picked = $derived(items.filter(i => i.on && !i.linked));

  onMount(async () => {
    try {
      const r = await POST('/api/ai/link-todos', { ...body(target), project_id: target.project_id ?? app.pid });
      considered = r.considered;
      items = r.items.map((t: Pick) => {
        const linked = t.links.some(l => l.kind === link.kind && l.id === link.id);
        return { ...t, linked, on: !linked };
      });
    } catch (e: any) { error = String(e.message); } finally { busy = false; }
  });

  async function save() {
    if (!picked.length) return;
    saving = true;
    try {
      for (const t of picked) await POST(`/api/todos/${t.id}/links`, link);
      app.closeSheet();
      if (app.tab === 'todos') app.tabDef?.load();
      app.say(`Linked to ${picked.length} todo${picked.length === 1 ? '' : 's'}.`, 'sage');
    } catch (e) { app.fail(e); } finally { saving = false; }
  }
</script>

<Sheet title="Link to related todos" width={620}>
  <div class="px-6 py-4">
    {#if target.label}<p class="text-[12.5px] text-ink-3 mb-3 truncate">“{target.label}”</p>{/if}
    {#if busy}
      <div class="flex items-center gap-2.5 py-8 justify-center text-[13px] text-ink-3">
        <Icon name="sparkle" size={16} class="animate-spin text-accent" /> {aiName()} is reading the open todos…
      </div>
    {:else if error}
      <div class="notice"><Icon name="important" size={15} class="text-tone-rose mt-px" /><p>{error}</p></div>
    {:else if !considered}
      <div class="py-8 text-center text-[13px] text-ink-3">There are no open todos here to link to.</div>
    {:else if !items.length}
      <div class="py-8 text-center text-[13px] text-ink-3">None of the {considered} open todos is about this, as far as {aiName()} can tell.</div>
    {:else}
      <div class="flex flex-col gap-1.5">
        {#each items as t (t.id)}
          <label class="flex items-start gap-2.5 panel px-3 py-2" class:opacity-60={t.linked}>
            <input type="checkbox" class="mt-1" bind:checked={t.on} disabled={t.linked}>
            <span class="flex-1 min-w-0">
              <span class="block text-[13px] font-[550] text-ink-1" dir="auto">{firstLine(t.text)}</span>
              <span class="block text-[12px] text-ink-3 leading-snug mt-0.5" dir="auto">{t.linked ? 'Already linked.' : t.why}</span>
            </span>
            {#if (t.project_id || 0) !== (target.project_id ?? app.pid ?? 0)}<span class="text-[11px] text-ink-4 shrink-0">{t.project_name || 'General'}</span>{/if}
          </label>
        {/each}
      </div>
    {/if}
    <div class="flex items-center justify-between gap-3 mt-4">
      <span class="text-[11px] text-ink-4">{aiVia()}{considered ? ` It read ${considered} open todos.` : ''}</span>
      <div class="flex gap-2 shrink-0">
        <button class="btn btn-ghost" onclick={() => app.closeSheet()}>Cancel</button>
        <button class="btn btn-accent" disabled={busy || saving || !picked.length} onclick={save}>
          <Icon name="link" size={13} />Link {picked.length || ''}
        </button>
      </div>
    </div>
  </div>
</Sheet>
