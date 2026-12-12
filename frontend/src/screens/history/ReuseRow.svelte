<!--
  A command worth running again, in History's *Commands* (3.7): the command
  as it can be typed again, what Claude said it does, how often it ran and
  when last, and its folder when it ran in one. Copy, Explain (AI), Save to
  Commands; ⋯ or a right-click for the rest - the turn, copying with the
  folder, hiding commands like it.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { icon } from '$lib/icons';
  import { fmtDate, fmtFull, fmtNum } from '$lib/format';
  import { explainCommand, saveCommand, type Reusable } from './store.svelte';

  let { c }: { c: Reusable } = $props();

  let open = $state(false);
  let outOpen = $state(false);

  const lastFailed = $derived(!!c.last_failed);
  const menu = (e: MouseEvent) => { e.preventDefault(); app.openMenu('reuse-command', e, c); };
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="step step-command reuse" data-row="k{c.key}" oncontextmenu={menu}>
  <div class="flex items-start gap-3">
    <span class="reuse-n tabular-nums" title="Ran {fmtNum(c.n)} time{c.n === 1 ? '' : 's'}{c.failed ? `, ${fmtNum(c.failed)} of them failed` : ''}">
      {fmtNum(c.n)}<span>×</span>
    </span>
    <div class="flex-1 min-w-0">
      <div class="flex items-start gap-2">
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="step-cmd mono flex-1 min-w-0" class:is-open={open} dir="ltr"
             title={open ? '' : 'Click to show it all'} onclick={() => (open = !open)}>{c.body}</div>
        <div class="step-tools flex items-center shrink-0">
          <button class="icon-btn icon-btn-sm" title="Copy the command" onclick={() => app.copyText(c.body)}><span class="ico">{@html icon('copy', 13)}</span></button>
          <button class="icon-btn icon-btn-sm" title="Explain what this does - AI" onclick={() => explainCommand(c, c.project_id)}><span class="ico">{@html icon('sparkle', 13)}</span></button>
          {#if app.has('saveCommand') && c.project_id}
            <button class="icon-btn icon-btn-sm" title="Save to Commands - under From sessions" onclick={() => saveCommand(c, c.project_id)}><span class="ico">{@html icon('terminal', 13)}</span></button>
          {/if}
          <button class="icon-btn icon-btn-sm" data-menu title="More" onclick={menu}><span class="ico">{@html icon('more', 13)}</span></button>
        </div>
      </div>
      <div class="reuse-meta">
        {#if c.title}<span class="reuse-desc truncate" title={c.title}>{c.title}</span>{/if}
        {#if c.cwd}<span class="chip chip-quiet mono shrink-0" dir="ltr" title="It ran in this folder">in {c.cwd}</span>{/if}
        {#if c.tool === 'PowerShell'}<span class="chip chip-quiet shrink-0">PowerShell</span>{/if}
        {#if lastFailed}<span class="is-failed font-semibold shrink-0" title={c.status}>failed last time</span>{/if}
        <span class="shrink-0" title={fmtFull(c.at)}>{c.n > 1 ? 'last ' : ''}{fmtDate(c.at)}</span>
        {#if c.output}
          <button class="step-fold shrink-0" class:is-open={outOpen} onclick={() => (outOpen = !outOpen)}>
            <span class="ico">{@html icon('chevronRight', 11, 2.4)}</span>Output
          </button>
        {/if}
      </div>
      {#if outOpen}
        <div class="step-out mono" dir="ltr">{c.output}</div>
        <button class="step-more mt-1" onclick={() => app.copyText(c.output)}>Copy the output</button>
      {/if}
    </div>
  </div>
</div>
