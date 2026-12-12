<!--
  What Claude did in one turn besides answering: the agents it launched,
  the messages it sent to other sessions (3.5) and the commands it ran
  (3.4). Read from the session log with the turn; loaded when a card or the
  peek asks. An agent shows the prompt it was given and the report it sent
  back, a message what was sent and what came back, each folded until
  opened; a command (CommandStep) its output and Save to Commands.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { icon } from '$lib/icons';
  import { renderBody } from '$lib/render';
  import { dirOf, fmtTime } from '$lib/format';
  import { history, peerName, type Step } from './store.svelte';
  import CommandStep from './CommandStep.svelte';

  let { id, pid = 0, compact = false }: { id: number; pid?: number; compact?: boolean } = $props();

  // A long run of commands opens on its first few.
  const FIRST = 8;
  let all = $state(false);
  let open = $state(new Set<string>());

  const steps = $derived(history.steps.get(id));
  $effect(() => { if (!steps) history.loadSteps(id); });

  const agents = $derived((steps || []).filter(s => s.kind === 'agent'));
  const messages = $derived((steps || []).filter(s => s.kind === 'message'));
  // The commands nobody would run again (the hidden_commands setting, 3.6,
  // and the scripts written for the moment, 3.7) fold into one line, unless
  // they are all there is.
  let showHidden = $state(false);
  const every = $derived((steps || []).filter(s => s.kind === 'command'));
  const hidden = $derived(every.filter(s => s.hidden));
  const commands = $derived(showHidden || hidden.length === every.length ? every : every.filter(s => !s.hidden));
  const shown = $derived(all ? commands : commands.slice(0, FIRST));
  const hiddenNames = $derived([...new Set(hidden.map(s => firstWord(s.body)))].slice(0, 4).join(', '));

  function firstWord(body: string) {
    const line = body.replace(/^\s*(cd|Set-Location|pushd)\s+("[^"]*"|'[^']*'|\S+)\s*(&&|;)\s*/i, '').trim();
    return (line.split(/\s+/)[0] || '').split(/[\\/]/).pop()!.replace(/\.exe$/i, '');
  }

  function flip(key: string) {
    const next = new Set(open);
    if (next.has(key)) next.delete(key); else next.add(key);
    open = next;
  }

  /** A message and what came back, as one note. */
  function exchangeNote(s: Step) {
    const who = peerName(s.tool);
    return `# ${s.title || `Message to ${who}`}\n\n## Sent to ${who}\n\n${s.body}`
      + (s.report ? `\n\n## What came back\n\n${s.report}` : '');
  }
</script>

<div class="steps" class:is-compact={compact}>
  {#if !steps}
    <div class="text-[12px] text-ink-4 py-1"><span class="spinner"></span></div>
  {:else}
    {#each agents as s (s.id)}
      <div class="step step-agent">
        <div class="flex items-center gap-2 min-w-0">
          <span class="ico text-ink-3 shrink-0">{@html icon('sparkle', 13)}</span>
          <span class="step-title truncate">{s.title || 'Agent'}</span>
          {#if s.tool}<span class="chip chip-quiet shrink-0">{s.tool}</span>{/if}
          {#if s.background}<span class="chip chip-quiet shrink-0" title="Ran in the background while Claude carried on">background</span>{/if}
          <span class="flex-1"></span>
          {#if s.at}<span class="text-[11px] text-ink-4 tabular-nums shrink-0">{fmtTime(s.at)}</span>{/if}
        </div>
        <div class="flex items-center gap-1 mt-1.5 flex-wrap">
          <button class="step-fold" class:is-open={open.has(`p${s.id}`)} onclick={() => flip(`p${s.id}`)}>
            <span class="ico">{@html icon('chevronRight', 11, 2.4)}</span>The prompt it was given
          </button>
          {#if s.report}
            <button class="step-fold" class:is-open={open.has(`r${s.id}`)} onclick={() => flip(`r${s.id}`)}>
              <span class="ico">{@html icon('chevronRight', 11, 2.4)}</span>Its report
            </button>
          {:else}
            <span class="text-[11.5px] text-ink-4 px-1">{s.status || 'No report in the log'}</span>
          {/if}
        </div>
        {#if open.has(`p${s.id}`)}
          <div class="step-text prose" dir={dirOf(s.body)}>{@html renderBody(s.body)}</div>
        {/if}
        {#if open.has(`r${s.id}`)}
          <div class="step-text prose" dir={dirOf(s.report)}>{@html renderBody(s.report)}</div>
          <div class="flex gap-1.5 mt-1.5">
            <button class="btn btn-sm" onclick={() => app.copyText(s.report)}><span class="ico">{@html icon('copy', 12)}</span>Copy the report</button>
            {#if app.has('newNote')}
              <button class="btn btn-sm" onclick={() => app.act('newNote', `# ${s.title || 'Agent report'}\n\n${s.report}`, undefined, 'markdown')}>
                <span class="ico">{@html icon('note', 12)}</span>Into a note
              </button>
            {/if}
          </div>
        {/if}
      </div>
    {/each}

    {#each messages as s (s.id)}
      <!-- A message to another Claude session, or to an agent (3.5). -->
      <div class="step step-message">
        <div class="flex items-center gap-2 min-w-0">
          <span class="ico text-ink-3 shrink-0">{@html icon('chat', 13)}</span>
          <span class="step-title truncate">{s.title || 'A message'}</span>
          <span class="chip chip-quiet shrink-0" title={s.tool}>to {peerName(s.tool)}</span>
          {#if s.failed}<span class="text-[11px] is-failed font-semibold shrink-0" title={s.status}>not sent</span>{/if}
          <span class="flex-1"></span>
          {#if s.at}<span class="text-[11px] text-ink-4 tabular-nums shrink-0">{fmtTime(s.at)}</span>{/if}
        </div>
        <div class="flex items-center gap-1 mt-1.5 flex-wrap">
          <button class="step-fold" class:is-open={open.has(`m${s.id}`)} onclick={() => flip(`m${s.id}`)}>
            <span class="ico">{@html icon('chevronRight', 11, 2.4)}</span>What was sent
          </button>
          {#if s.report}
            <button class="step-fold" class:is-open={open.has(`a${s.id}`)} onclick={() => flip(`a${s.id}`)}
                    title="The next message from {peerName(s.tool)} after this one">
              <span class="ico">{@html icon('chevronRight', 11, 2.4)}</span>What came back
            </button>
          {:else}
            <span class="text-[11.5px] text-ink-4 px-1" class:is-failed={!!s.failed}>{s.failed ? s.status : 'No reply in the log'}</span>
          {/if}
        </div>
        {#if open.has(`m${s.id}`)}
          <div class="step-text prose" dir={dirOf(s.body)}>{@html renderBody(s.body)}</div>
        {/if}
        {#if open.has(`a${s.id}`)}
          <div class="step-text prose" dir={dirOf(s.report)}>{@html renderBody(s.report)}</div>
        {/if}
        {#if open.has(`m${s.id}`) || open.has(`a${s.id}`)}
          <div class="flex gap-1.5 mt-1.5">
            <button class="btn btn-sm" onclick={() => app.copyText(exchangeNote(s))}><span class="ico">{@html icon('copy', 12)}</span>Copy both</button>
            {#if app.has('newNote')}
              <button class="btn btn-sm" onclick={() => app.act('newNote', exchangeNote(s), undefined, 'markdown')}>
                <span class="ico">{@html icon('note', 12)}</span>Into a note
              </button>
            {/if}
          </div>
        {/if}
      </div>
    {/each}

    {#if every.length}
      <div class="step-list">
        {#each shown as s (s.id)}
          <CommandStep {s} {pid} />
        {/each}
        {#if commands.length > FIRST}
          <button class="step-more" onclick={() => (all = !all)}>
            {all ? 'Show the first few' : `Show all ${commands.length} commands`}
          </button>
        {/if}
        {#if hidden.length && hidden.length < every.length}
          <button class="step-more" onclick={() => (showHidden = !showHidden)}
                  title="Settings › Commands decides which commands are hidden">
            {showHidden ? 'Hide them again' : `${hidden.length} more, left out - ${hiddenNames}`}
          </button>
        {/if}
      </div>
    {/if}
  {/if}
</div>
