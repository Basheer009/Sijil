<!--
  A Library file splits into sections on a separator line: a line that is
  exactly this text starts a new section. Drawn in the header's second row,
  where a place has its tabs, level with the search box. The chips are the
  lines that look like separators; nothing is split until the user picks.
-->
<script lang="ts">
  import Icon from '../../ui/Icon.svelte';
  import { library } from './store.svelte';

  const doc = $derived(library.doc);
  const n = $derived(library.sections.length);

  function sepKey(e: KeyboardEvent) {
    if (e.key === 'Enter') { e.preventDefault(); library.setSeparator(library.sepText); }
    // Esc puts back what is saved, and stops before the window's Esc.
    else if (e.key === 'Escape') { e.stopPropagation(); library.sepText = doc?.separator || ''; (e.currentTarget as HTMLElement).blur(); }
  }
</script>

{#if doc}
  <div class="h-10 flex items-center gap-2 min-w-0 -mb-px">
    <Icon name="scissors" size={14} class="text-ink-4" />
    <span class="text-[12px] text-ink-3 whitespace-nowrap">Split on</span>
    <div class="relative">
      <input class="field mono h-7! min-h-[28px]! w-[150px]! text-[12px]! pr-7!" bind:value={library.sepText} placeholder="a line like ***"
             onkeydown={sepKey} onblur={() => { if (library.sepText !== doc.separator) library.setSeparator(library.sepText); }}
             title="A line that is exactly this text starts a new section" aria-label="Separator line">
      {#if doc.separator}
        <button class="icon-btn w-5! h-5! absolute right-1 top-1/2 -translate-y-1/2" title="No separator: one section" onclick={() => library.setSeparator('')}>
          <Icon name="x" size={11} stroke={2.4} />
        </button>
      {/if}
    </div>
    {#each library.guesses as g (g.line)}
      <button class="chip chip-quiet mono" title="This line appears {g.n} times" onclick={() => library.setSeparator(g.line)}>
        <span class="max-w-[90px] truncate">{g.line}</span><span class="text-ink-4">×{g.n}</span>
      </button>
    {/each}
    <span class="text-[11.5px] text-ink-4 whitespace-nowrap">{n} section{n === 1 ? '' : 's'}</span>
  </div>
{/if}
