<!--
  The morning summary (4.0): the last day there was work, counted by
  project, under a few sentences by the model the user chose. What waits and
  what is next stand right under it on Home, so they are not said twice.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { dirOf, plural } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { home, type Morning } from './store.svelte';

  let { m }: { m: Morning } = $props();

  const when = $derived.by(() => {
    const day = new Date(`${m.day}T12:00`);
    const gap = Math.round((new Date(`${m.today}T12:00`).getTime() - day.getTime()) / 86_400_000);
    return gap === 1 ? 'Yesterday' : day.toLocaleDateString(undefined, { weekday: 'long' });
  });
  const rest = $derived([m.done ? `${plural(m.done, 'todo')} done` : '', m.answered ? `${plural(m.answered, 'todo')} answered by Claude` : ''].filter(Boolean).join(' · '));
</script>

<section class="morning">
  <h2 class="home-h">{when}
    <span class="flex-1"></span>
    {#if m.said || m.error}
      <button class="icon-btn icon-btn-sm self-center" disabled={home.writing} title={m.said ? `By ${m.by}. Write it again` : 'Try again'} onclick={() => home.write(true)}>
        <Icon name="refresh" size={13} class={home.writing ? 'animate-spin' : ''} />
      </button>
    {/if}
  </h2>
  {#if m.said}
    <p class="morning-said" dir={dirOf(m.said)}>{m.said}</p>
  {:else if home.writing}
    <p class="text-[12.5px] text-ink-4 flex items-center gap-2"><span class="spinner spinner-sm"></span>Writing a few words about it…</p>
  {:else if m.error}
    <p class="text-[12.5px] text-ink-4">{m.error}</p>
  {/if}
  <div class="morning-facts">
    {#each m.projects.slice(0, 6) as p (p.id)}
      <button class="home-place morning-place" style:--c="var(--c-{p.color})" onclick={() => app.go(p.id, 'responses')} title="Its sessions">
        <span class="dot"></span>{p.name}<span class="text-ink-4">{plural(p.turns, 'turn')}</span>
      </button>
    {/each}
    {#if m.projects.length > 6}<span class="text-ink-4">and {m.projects.length - 6} more</span>{/if}
    {#if rest}<span class="text-ink-4">{rest}</span>{/if}
  </div>
</section>

<style>
  .morning-said { font-size: 14px; line-height: 1.65; color: rgb(var(--text-1)); max-width: 68ch; margin: 0 2px; }
  .morning-facts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; margin: 10px 2px 0; font-size: 11.5px; }
  .morning-place:hover { color: rgb(var(--text-1)); }
</style>
