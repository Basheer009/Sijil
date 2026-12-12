<!-- Find & replace, and Go to line, over the editor. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import type { FindController } from './find-controller.svelte';

  let { find, lines = 0, ongoto }: { find: FindController; lines?: number; ongoto: (n: number) => void } = $props();

  let findBox = $state<HTMLInputElement>();
  let repBox = $state<HTMLInputElement>();
  let gotoBox = $state<HTMLInputElement>();

  $effect(() => { if (find.focusFind) requestAnimationFrame(() => { findBox?.focus(); findBox?.select(); }); });
  $effect(() => { if (find.focusReplace) requestAnimationFrame(() => { repBox?.focus(); repBox?.select(); }); });
  $effect(() => { if (find.focusGoto) requestAnimationFrame(() => gotoBox?.focus()); });

  const bad = $derived(!!find.error || (!!find.q && !find.count));

  function onFindKey(e: KeyboardEvent) {
    if (e.key === 'Enter') { e.preventDefault(); find.step(e.shiftKey ? -1 : 1); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); find.close(); }
  }
  function onReplaceKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && e.ctrlKey && e.altKey) { e.preventDefault(); find.replaceAll(); }
    else if (e.key === 'Enter') { e.preventDefault(); find.replaceOne(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); find.close(); }
  }
  function runGoto() {
    const n = parseInt(find.gotoLine, 10);
    find.gotoOpen = false;
    if (n) ongoto(n);
  }
</script>

{#if find.open}
  <div class="findbar">
    <div class="flex items-center gap-1.5">
      <button class="icon-btn icon-btn-sm" onclick={() => (find.replace = !find.replace)} title={find.replace ? 'Hide replace' : 'Show replace'}>
        <Icon name={find.replace ? 'chevronDown' : 'chevronRight'} size={13} stroke={2.2} />
      </button>
      <div class="relative flex-1 max-w-[380px]">
        <input bind:this={findBox} class="field mono h-7! min-h-[28px]! text-[12px]! pr-[92px]!" class:is-bad={bad} placeholder="Find"
               bind:value={find.q} oninput={() => find.run(true)} onkeydown={onFindKey} spellcheck="false">
        <div class="absolute right-1 top-1/2 -translate-y-1/2 flex items-center gap-0.5">
          <button class="find-opt" class:is-on={find.caseSens} onclick={() => find.toggle('caseSens')} title="Match case">Aa</button>
          <button class="find-opt underline underline-offset-2" class:is-on={find.word} onclick={() => find.toggle('word')} title="Whole word">ab</button>
          <button class="find-opt mono" class:is-on={find.regex} onclick={() => find.toggle('regex')} title="Regular expression">.*</button>
        </div>
      </div>
      <span class="text-[11.5px] tabular-nums w-[92px]" class:text-tone-rose={bad} class:text-ink-3={!bad}>{find.label}</span>
      <button class="icon-btn icon-btn-sm" onclick={() => find.step(-1)} title="Previous  (Shift+Enter / Shift+F3)"><Icon name="chevronUp" size={14} /></button>
      <button class="icon-btn icon-btn-sm" onclick={() => find.step(1)} title="Next  (Enter / F3)"><Icon name="chevronDown" size={14} /></button>
      <span class="flex-1"></span>
      <button class="icon-btn icon-btn-sm" onclick={() => find.close()} title="Close  (Esc)"><Icon name="x" size={13} /></button>
    </div>
    {#if find.replace}
      <div class="flex items-center gap-1.5 mt-1.5 pl-[32px]">
        <input bind:this={repBox} class="field mono h-7! min-h-[28px]! text-[12px]! flex-1 max-w-[380px]" placeholder="Replace with"
               bind:value={find.rep} onkeydown={onReplaceKey} spellcheck="false" title={find.regex ? '$1, $2… insert the matched groups' : ''}>
        <button class="btn btn-sm" onclick={() => find.replaceOne()} disabled={!find.count} title="Replace this one  (Enter)">Replace</button>
        <button class="btn btn-sm" onclick={() => find.replaceAll()} disabled={!find.count} title="Replace every match  (Ctrl+Alt+Enter)">Replace all</button>
      </div>
    {/if}
  </div>
{/if}
{#if find.gotoOpen}
  <div class="findbar flex items-center gap-2">
    <Icon name="hash" size={14} class="text-ink-4" />
    <span class="text-[12px] text-ink-3">Go to line</span>
    <input bind:this={gotoBox} type="number" min="1" class="field mono h-7! min-h-[28px]! w-[110px]! text-[12px]!" bind:value={find.gotoLine}
           placeholder="1 – {lines}" onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); runGoto(); } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); find.escape(); } }}>
    <button class="btn btn-sm" onclick={runGoto}>Go</button>
  </div>
{/if}
