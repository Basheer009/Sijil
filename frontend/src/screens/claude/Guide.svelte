<!-- What the ⓘ opens: what a setting does, and each choice with what is good
     and bad about it (3.15.1). The words are `sijil/claudeguide.py`'s. -->
<script lang="ts">
  import type { Guide } from './store.svelte';
  let { guide, standard = '' }: { guide: Guide; standard?: string } = $props();
</script>

<div class="guide">
  {#if guide.about}<p>{guide.about}</p>{/if}
  {#if guide.choices?.length}
    <dl>
      {#each guide.choices as c (c.label)}
        <dt>{c.label}</dt>
        <dd>
          {#if c.what}<div>{c.what}</div>{/if}
          {#if c.good}<div><span class="good">Good</span>{c.good}</div>{/if}
          {#if c.bad}<div><span class="bad">Bad</span>{c.bad}</div>{/if}
        </dd>
      {/each}
    </dl>
  {/if}
  {#if standard}<p class="std">Claude Code's default: <b>{standard}</b></p>{/if}
</div>

<style>
  .guide { margin-top: 10px; padding: 12px 14px; border-radius: 10px; background: rgb(var(--surface-0)); border: 1px solid rgb(var(--line)); font-size: 12.5px; line-height: 1.5; color: rgb(var(--text-2)); display: flex; flex-direction: column; gap: 10px; }
  dl { display: grid; grid-template-columns: minmax(92px, max-content) 1fr; gap: 8px 16px; }
  dt { font-weight: 600; color: rgb(var(--text-1)); max-width: 150px; }
  dd { margin: 0; min-width: 0; }
  .good, .bad { display: inline-block; min-width: 40px; font-size: 11px; font-weight: 600; }
  .good { color: rgb(var(--c-sage)); }
  .bad { color: rgb(var(--c-rose)); }
  .std { font-size: 12px; color: rgb(var(--text-3)); }
  .std b { color: rgb(var(--text-1)); font-weight: 600; }
</style>
