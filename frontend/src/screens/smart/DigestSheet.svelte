<!--
  "What did I do?": the day's prompts, answers, notes and todos - in every
  project, or the one on screen - read by Claude into a short digest, which
  can be kept as a note.
-->
<script lang="ts">
  import { untrack } from 'svelte';
  import { POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { renderBody } from '$lib/render';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  let { project_id = null }: { project_id?: number | null } = $props();

  let days = $state(1);
  // Opened on the place it was asked from; the switch moves it after that.
  let scope = $state<'all' | 'here'>(untrack(() => project_id) ? 'here' : 'all');
  let text = $state('');
  let empty = $state(false);
  let busy = $state(false);
  let error = $state('');
  let asked = $state('');

  async function run() {
    busy = true; error = ''; text = ''; empty = false;
    const key = `${scope}:${days}`;
    asked = key;
    try {
      const r = await POST('/api/ai/digest', { days, project_id: scope === 'here' ? project_id : null });
      if (asked !== key) return;
      text = r.text; empty = !!r.empty;
    } catch (e: any) { error = String(e.message); } finally { busy = false; }
  }

  $effect(() => { void days; void scope; run(); });

  async function keep() {
    const when = days === 1 ? 'Today' : `The last ${days} days`;
    const note = await app.act('newNote', `# ${when} — ${new Date().toLocaleDateString()}\n\n${text}`);
    if (note) app.closeSheet();
  }
</script>

<Sheet width={720}>
  {#snippet head()}
    <h2 class="font-display text-[17px] font-bold flex-1">What did I do?</h2>
    <div class="seg">
      {#each [[1, 'Today'], [2, '2 days'], [7, 'Week']] as [d, l] (d)}
        <button class:is-on={days === d} onclick={() => (days = d as number)}>{l}</button>
      {/each}
    </div>
    {#if project_id}
      <div class="seg">
        <button class:is-on={scope === 'all'} onclick={() => (scope = 'all')}>Everywhere</button>
        <button class:is-on={scope === 'here'} onclick={() => (scope = 'here')}>{app.placeName(project_id)}</button>
      </div>
    {/if}
  {/snippet}
  <div class="px-7 py-5 min-h-[240px]">
    {#if busy}
      <div class="flex items-center gap-2.5 py-16 justify-center text-[13px] text-ink-3">
        <Icon name="sparkle" size={16} class="animate-spin text-accent" /> Claude is reading the day…
      </div>
    {:else if error}
      <div class="notice"><Icon name="important" size={15} class="text-tone-rose mt-px" /><p>{error}</p></div>
    {:else if empty}
      <div class="py-16 text-center text-[13px] text-ink-3">Nothing happened in that time - no prompts, notes or todos.</div>
    {:else}
      <div class="prose text-[14px]!">{@html renderBody(text)}</div>
    {/if}
  </div>
  <div class="px-6 py-3 border-t border-line flex items-center gap-2">
    <span class="text-[11px] text-ink-4 flex-1">Asked through your own Claude Code (<code>claude -p</code>). It reads the heads of each prompt and answer.</span>
    <button class="btn" disabled={!text} onclick={() => app.copyText(text, 'Digest copied.')}><Icon name="copy" size={13} />Copy</button>
    <button class="btn btn-accent" disabled={!text} onclick={keep}><Icon name="note" size={13} />Keep as a note</button>
  </div>
</Sheet>
