<!-- One thing that can be set: what it is, what it does, where its value
     comes from, and its control. -->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from '../../ui/Icon.svelte';
  import GuideBox from './Guide.svelte';
  import type { Guide } from './store.svelte';
  let { label, hint = '', note = '', tag = '', clamp = false, guide = null, standard = '', status, children }: {
    guide?: Guide | null; standard?: string;
    label: string; hint?: string; note?: string; tag?: string; clamp?: boolean; status?: Snippet; children?: Snippet;
  } = $props();
  let open = $state(false);
</script>

<div class="line">
 <div class="top">
  <div class="min-w-0 flex-1">
    <div class="name"><span class="truncate" title={label}>{label}</span>{#if tag}<span class="tag">{tag}</span>{/if}{#if guide}<button class="info" class:is-open={open} aria-expanded={open} aria-label="What is {label}?" title="What is this?" onclick={() => (open = !open)}><Icon name="info" size={14} /></button>{/if}</div>
    {#if hint}<div class="hint" class:clamp title={clamp ? hint : undefined} dir="auto">{hint}</div>{/if}
    {#if note}<div class="note">{note}</div>{/if}
    {#if status}<div class="status">{@render status()}</div>{/if}
  </div>
  {#if children}<div class="control">{@render children()}</div>{/if}
 </div>
 {#if guide && open}<GuideBox {guide} {standard} />{/if}
</div>

<style>
  .line { padding: 11px 16px; border-bottom: 1px solid rgb(var(--line)); }
  .top { display: flex; align-items: center; gap: 18px; }
  .info { flex: none; display: grid; place-items: center; width: 20px; height: 20px; margin: -2px -2px -2px -4px; border-radius: 99px; color: rgb(var(--text-4)); }
  .info:hover, .info.is-open { color: rgb(var(--accent)); background: rgb(var(--surface-2)); }
  .line:last-child { border-bottom: 0; }
  .name { display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 550; color: rgb(var(--text-1)); line-height: 1.35; }
  .hint { font-size: 12px; color: rgb(var(--text-3)); line-height: 1.45; margin-top: 2px; overflow-wrap: anywhere; }
  .hint.clamp { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; }
  .note { font-size: 11.5px; color: rgb(var(--c-amber)); line-height: 1.45; margin-top: 4px; }
  .status { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 5px; font-size: 11px; color: rgb(var(--text-4)); }
  .status:empty { display: none; }
  .status :global(b) { color: rgb(var(--accent)); font-weight: 600; }
  .status :global(button) { color: rgb(var(--text-3)); text-decoration: underline; text-decoration-color: rgb(var(--line-2)); text-underline-offset: 2px; }
  .status :global(button:hover) { color: rgb(var(--text-1)); text-decoration-color: currentColor; }
  .tag { flex: none; font-size: 10.5px; font-weight: 600; padding: 1px 7px; border-radius: 99px; color: rgb(var(--text-3)); box-shadow: inset 0 0 0 1px rgb(var(--line-2)); }
  .control { flex: none; display: flex; align-items: center; gap: 8px; }
</style>
