<!--
  Related, read by a model: the index offers what it ranks closest - more
  than the related list shows, without its shared-words cut - and the model
  keeps what is really about the same thing, saying why.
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

  interface Row { id: number; project_id: number | null; project_name?: string; why: string; [k: string]: any }
  let r = $state<{ notes: Row[]; responses: Row[]; todos: Row[]; considered: number } | null>(null);
  let error = $state('');

  onMount(async () => {
    try { r = await POST('/api/ai/related', body(target)); } catch (e: any) { error = String(e.message); }
  });

  const count = $derived(r ? r.notes.length + r.responses.length + r.todos.length : 0);

  function open(kind: string, x: Row) {
    app.closeSheet();
    if (kind === 'response') app.act('peekResponse', x.id);
    else app.openItem(kind, x);
  }
</script>

{#snippet row(kind: string, icon: string, title: string, x: Row)}
  <button class="panel px-3 py-2 flex items-start gap-2.5 text-start hover:border-line-2" onclick={() => open(kind, x)}>
    <Icon name={icon} size={14} class="text-ink-4 mt-[3px] shrink-0" />
    <span class="flex-1 min-w-0">
      <span class="block text-[13px] font-[550] text-ink-1 truncate" dir="auto">{title}</span>
      {#if x.why}<span class="block text-[12px] text-ink-3 leading-snug mt-0.5" dir="auto">{x.why}</span>{/if}
    </span>
    {#if (x.project_id || 0) !== (target.project_id ?? app.pid ?? 0)}<span class="text-[11px] text-ink-4 shrink-0 mt-[3px]">{x.project_name || 'General'}</span>{/if}
  </button>
{/snippet}

<Sheet title="Related, read by AI" width={640}>
  <div class="px-6 py-4 min-h-[200px]">
    {#if target.label}<p class="text-[12.5px] text-ink-3 mb-3 truncate">To “{target.label}”</p>{/if}
    {#if error}
      <div class="notice"><Icon name="important" size={15} class="text-tone-rose mt-px" /><p>{error}</p></div>
    {:else if !r}
      <div class="flex items-center gap-2.5 py-10 justify-center text-[13px] text-ink-3">
        <Icon name="sparkle" size={16} class="animate-spin text-accent" /> {aiName()} is reading what the index found…
      </div>
    {:else if !r.considered}
      <div class="py-10 text-center text-[13px] text-ink-3">The index found nothing that shares this one's telling words.</div>
    {:else if !count}
      <div class="py-10 text-center text-[13px] text-ink-3">{aiName()} read {r.considered} close matches and found none really about the same thing.</div>
    {:else}
      <div class="flex flex-col gap-1.5">
        {#if r.notes.length}<div class="label mb-0!">Notes</div>{/if}
        {#each r.notes as x (x.id)}{@render row('note', 'note', x.title || firstLine(x.body) || 'Untitled', x)}{/each}
        {#if r.responses.length}<div class="label mb-0! mt-2">Sessions</div>{/if}
        {#each r.responses as x (x.id)}{@render row('response', 'responses', firstLine(x.prompt) || firstLine(x.body) || 'A response', x)}{/each}
        {#if r.todos.length}<div class="label mb-0! mt-2">Open todos</div>{/if}
        {#each r.todos as x (x.id)}{@render row('todo', 'todo', firstLine(x.text), x)}{/each}
      </div>
      <p class="text-[11.5px] text-ink-4 mt-3">Picked from {r.considered} close matches in the index.</p>
    {/if}
    <p class="text-[11px] text-ink-4 mt-4">{aiVia()}</p>
  </div>
</Sheet>
