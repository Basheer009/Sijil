<!--
  One setting: what it is, one line on what it does, and its control.

    <Row key="note_wrap" label="Wrap long lines" hint="…"><Toggle key="note_wrap" /></Row>

  With a `key` the row also says where its value comes from. Under This
  project: the project's own (with a way back to everywhere's), the same as
  everywhere, or - for a setting a project cannot change - set everywhere,
  and the control is out of reach. Under Everywhere it says when the project
  on screen has its own, since a change here will not show there.
  `stack` puts the control under the words, for a wide one.
-->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { edit } from './edit.svelte';

  let { key = '', label, hint = '', stack = false, children }: {
    key?: string; label: string; hint?: string; stack?: boolean; children?: Snippet;
  } = $props();

  const locked = $derived(!!key && edit.locked(key));
  const own = $derived(!!key && edit.place && edit.hasOwn(key));
  const ownThere = $derived(!!key && !edit.place && edit.canPlace && edit.hasOwn(key));
</script>

<div class="set-row" class:stack class:locked>
  <div class="min-w-0 flex-1">
    <div class="set-label">{label}</div>
    {#if hint}<div class="set-hint">{hint}</div>{/if}
    {#if key && edit.place}
      <div class="set-status">
        {#if locked}
          <button class="link" title="Set once for every project - switch to Everywhere to change it" onclick={() => (edit.scope = 'all')}>Set everywhere</button>
        {:else if own}
          <span class="own">This project’s own</span>
          <span class="text-ink-4">·</span>
          <button class="link" onclick={() => edit.reset(key)}>Use everywhere’s</button>
        {:else}
          <span>Same as everywhere</span>
        {/if}
      </div>
    {:else if ownThere}
      <div class="set-status">
        <button class="link own" title="This project keeps its own value - see it under This project" onclick={() => (edit.scope = 'place')}>
          {app.project?.name || 'This project'} has its own
        </button>
      </div>
    {/if}
  </div>
  {#if children}
    <div class="set-control" inert={locked}>{@render children()}</div>
  {/if}
</div>

<style>
  .set-row {
    display: flex; align-items: center; gap: 18px;
    padding: 13px 16px;
    border-bottom: 1px solid rgb(var(--line));
  }
  .set-row:last-child { border-bottom: 0; }
  .set-row.stack { flex-direction: column; align-items: stretch; gap: 10px; }
  .set-label { font-size: 13px; font-weight: 550; color: rgb(var(--text-1)); line-height: 1.35; }
  .set-hint { font-size: 12px; color: rgb(var(--text-3)); line-height: 1.45; margin-top: 2px; }
  .set-control { flex: none; display: flex; align-items: center; gap: 8px; }
  .stack .set-control { flex: 1; }
  .locked .set-control { opacity: .4; }
  .locked .set-label { color: rgb(var(--text-2)); }
  .set-status {
    display: flex; align-items: center; gap: 6px;
    margin-top: 5px;
    font-size: 11px; color: rgb(var(--text-4));
  }
  .set-status .own { color: rgb(var(--accent)); font-weight: 600; }
  .link { color: rgb(var(--text-3)); text-decoration: underline; text-decoration-color: rgb(var(--line-2)); text-underline-offset: 2px; }
  .link:hover { color: rgb(var(--text-1)); text-decoration-color: currentColor; }
  .link.own { color: rgb(var(--accent)); }
</style>
