<!--
  A todo given to Claude (4.0): how it is, its answer, and what to do with
  it. Under the todo's own words; folded to a line once the todo is done.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { renderBody } from '$lib/render';
  import { dirOf, fmtDate, fmtNum } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { todos, type Todo } from './store.svelte';
  import { atWork, LONG_CONTEXT, RUN_WORD, type Run } from './runs';

  let { t, run }: { t: Todo; run: Run } = $props();

  let all = $state(false);
  let more = $state(false);
  let message = $state('');
  let tall = $state(false);
  let body: HTMLDivElement | undefined = $state();

  const open = $derived(atWork(run));
  const shown = $derived(!t.done || all);
  $effect(() => { void run.said; void shown; if (body) tall = body.scrollHeight > 300; });

  function focus(node: HTMLTextAreaElement) { node.focus(); }

  async function send() {
    const text = message.trim();
    if (!text) return;
    if (await todos.run(t, 'go-on', { text })) { message = ''; more = false; }
  }
</script>

<div class="run" class:is-asks={run.state === 'asks'}>
  <div class="run-head">
    {#if open}<span class="live-dot" class:is-busy={run.state === 'working'} class:is-asks={run.state === 'asks'}></span>
    {:else}<Icon name={run.state === 'answered' ? 'check' : run.state === 'stopped' ? 'x' : 'important'} size={13} class={run.state === 'answered' ? 'text-tone-sage' : 'text-ink-4'} />{/if}
    <b>{RUN_WORD[run.state]}</b>
    <span class="text-ink-4">{fmtDate(open ? run.asked_at : run.ended_at)}</span>
    {#if run.context > LONG_CONTEXT}<span class="text-tone-amber" title="Each further message reads all of it again">{fmtNum(Math.round(run.context / 1000))}k tokens long</span>{/if}
    <span class="flex-1"></span>
    {#if t.done && (run.said || run.changes.length)}
      <button class="btn btn-ghost btn-sm" onclick={() => (all = !all)}>{all ? 'Hide' : 'Show'} the answer</button>
    {:else if open}
      {#if run.state === 'asks'}<button class="btn btn-sm btn-accent" onclick={() => todos.openRun(t)}>Answer in Claude</button>{/if}
      <button class="btn btn-ghost btn-sm" onclick={() => todos.run(t, 'stop')}>Stop</button>
    {/if}
    <button class="icon-btn icon-btn-sm" data-menu title="More" onclick={e => app.openMenu('todo-run', e, t)}><Icon name="more" size={14} /></button>
  </div>

  {#if run.state === 'asks' && run.waits}
    <div class="run-asks">It asks leave for <code dir="ltr">{run.waits}</code></div>
  {/if}

  {#if shown && run.said}
    <div class="run-said" class:is-cut={tall && !all}>
      <div bind:this={body} class="prose text-[13.5px]!" dir={dirOf(run.said.slice(0, 600))}>{@html renderBody(run.said)}</div>
    </div>
    {#if tall && !t.done}<button class="run-all" onclick={() => (all = !all)}>{all ? 'Show less' : 'Show all of it'}</button>{/if}
  {/if}

  {#if shown && run.changes.length}
    <div class="run-files">
      <div class="text-ink-3">{run.changes.length} file{run.changes.length === 1 ? '' : 's'} changed in its copy. Yours are as they were.</div>
      {#each run.changes.slice(0, all ? undefined : 8) as c (c.path)}
        <div class="run-file"><span class="truncate" dir="ltr">{c.path}</span>
          {#if c.new}<span class="text-tone-sage">new</span>{:else}{#if c.added}<span class="text-tone-sage">+{c.added}</span>{/if}{#if c.removed}<span class="text-tone-rose">−{c.removed}</span>{/if}{/if}</div>
      {/each}
      {#if run.changes.length > 8 && !all}<button class="run-all" onclick={() => (all = true)}>and {run.changes.length - 8} more</button>{/if}
    </div>
  {/if}

  {#if !t.done && !open}
    {#if more}
      <div class="flex items-end gap-2 mt-2.5">
        <textarea class="field flex-1 grow resize-none text-[13px]! leading-[1.5]! py-2!" rows="2" dir="auto" bind:value={message} use:focus
                  placeholder="One more message in the same session  (Enter sends)"
                  onkeydown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } else if (e.key === 'Escape') { e.stopPropagation(); more = false; } }}></textarea>
        <button class="btn btn-accent btn-sm" disabled={!message.trim() || todos.running === t.id} onclick={send}>Send</button>
      </div>
    {:else}
      <div class="flex items-center gap-1.5 mt-2.5 flex-wrap">
        {#if run.said}<button class="btn btn-sm" class:btn-accent={run.state === 'answered'} onclick={() => todos.toggle(t)} title="Tick the todo. The answer stays with it."><Icon name="check" size={12} />Done</button>{/if}
        {#if run.job_id}<button class="btn btn-sm" onclick={() => (more = true)}><Icon name="reply" size={12} />Go on…</button>{/if}
        {#if run.job_id || run.session_id}<button class="btn btn-sm" onclick={() => todos.openRun(t)} title="The same session, in a terminal"><Icon name="claude" size={12} />Open in Claude</button>{/if}
        {#if run.changes.length}<button class="btn btn-sm" onclick={() => app.reveal(run.worktree)} title={run.worktree}><Icon name="folder" size={12} />Open the folder</button>{/if}
      </div>
    {/if}
  {/if}
</div>

<style>
  .run { margin-top: 10px; padding: 9px 11px 10px 12px; border-radius: 11px; background: rgb(var(--surface-1)); border: 1px solid rgb(var(--line)); cursor: default; }
  .run.is-asks { border-color: rgb(var(--c-amber) / .45); }
  .run-head { display: flex; align-items: center; gap: 8px; min-height: 24px; font-size: 12px; color: rgb(var(--text-2)); }
  .run-head b { font-weight: 600; }
  .run-asks { font-size: 12.5px; color: rgb(var(--text-2)); margin-top: 4px; }
  .run-asks code { font-family: var(--font-mono, monospace); font-size: 11.5px; padding: 2px 6px; border-radius: 6px; background: rgb(var(--surface-3)); word-break: break-all; }
  .run-said { margin-top: 6px; user-select: text; }
  .run-said.is-cut { max-height: 260px; overflow: hidden; mask-image: linear-gradient(#000 78%, transparent); }
  .run-all { font-size: 12px; font-weight: 550; color: rgb(var(--accent)); margin-top: 4px; }
  .run-files { margin-top: 8px; font-size: 12px; display: flex; flex-direction: column; gap: 2px; align-items: flex-start; }
  .run-file { display: flex; gap: 8px; max-width: 100%; font-size: 12px; color: rgb(var(--text-2)); font-variant-numeric: tabular-nums; }
</style>
