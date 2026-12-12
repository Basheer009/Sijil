<!--
  One command Claude ran: its description, the command line (three lines
  until clicked), its output folded, whether it failed - and Copy, Explain
  (AI, 3.7) and Save to Commands, which files it under the project's "From
  sessions" group.
  Drawn under a card (Steps.svelte) and in History's *Only the commands*,
  which passes `turn` to lead back to the turn it was part of (3.5).
-->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { icon } from '$lib/icons';
  import { explainCommand, saveCommand, type Step } from './store.svelte';

  let { s, pid, turn }: { s: Step; pid: number; turn?: Snippet } = $props();

  let open = $state(false);
  let outOpen = $state(false);

  /** Into the Commands tab, under "From sessions" - straight away. */
  const save = () => saveCommand(s, pid);

  const failedStatus = $derived(/failed|exit code [1-9]|killed|error/i.test(s.status));
</script>

<div class="step step-command" data-row={turn ? `c${s.id}` : undefined}>
  {#if s.title || turn}
    <div class="flex items-center gap-2 min-w-0 mb-0.5">
      {#if s.title}<div class="step-desc truncate flex-1 min-w-0" title={s.title}>{s.title}</div>{:else}<span class="flex-1"></span>{/if}
      {@render turn?.()}
    </div>
  {/if}
  <div class="flex items-start gap-2">
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <div class="step-cmd mono flex-1 min-w-0" class:is-open={open} dir="ltr"
         title={open ? '' : 'Click to show it all'} onclick={() => (open = !open)}>{s.body}</div>
    <div class="step-tools flex items-center shrink-0">
      <button class="icon-btn icon-btn-sm" title="Copy the command" onclick={() => app.copyText(s.body)}><span class="ico">{@html icon('copy', 13)}</span></button>
      <button class="icon-btn icon-btn-sm" title="Explain what this does - AI" onclick={() => explainCommand(s, pid)}><span class="ico">{@html icon('sparkle', 13)}</span></button>
      {#if app.has('saveCommand') && pid}
        <button class="icon-btn icon-btn-sm" title="Save to Commands - under From sessions" onclick={save}><span class="ico">{@html icon('terminal', 13)}</span></button>
      {/if}
    </div>
  </div>
  {#if s.output || s.failed || s.tool === 'PowerShell' || s.background || s.status}
    <div class="flex items-center gap-1.5 mt-1 flex-wrap">
      {#if s.output}
        <button class="step-fold -ml-1.5" class:is-open={outOpen} onclick={() => (outOpen = !outOpen)}>
          <span class="ico">{@html icon('chevronRight', 11, 2.4)}</span>Output
        </button>
      {/if}
      {#if s.failed}<span class="text-[11px] is-failed font-semibold">failed</span>{/if}
      {#if s.tool === 'PowerShell'}<span class="chip chip-quiet">PowerShell</span>{/if}
      {#if s.background}<span class="chip chip-quiet">background</span>{/if}
      {#if s.status}<span class="text-[11px] text-ink-4" class:is-failed={failedStatus}>{s.status}</span>{/if}
    </div>
  {/if}
  {#if outOpen}
    <div class="step-out mono" dir="ltr">{s.output}</div>
    <button class="step-more mt-1" onclick={() => app.copyText(s.output)}>Copy the output</button>
  {/if}
</div>
