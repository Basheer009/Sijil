<!--
  The AI log: every request Sijil made of a model - which task, about what,
  who answered and how long it took - and, for the one picked, exactly what
  was sent (the instruction and the text) and what came back. The newest
  300 are kept.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { GET, DELETE } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { fmtDate, fmtFull, fmtNum } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  interface Head { id: number; at: number; task: string; target: string; provider: string; model: string; cut: number; error: string; ms: number; sent_chars: number; answer_head: string; answer_chars: number }
  interface Entry extends Head { instruction: string; sent: string; answer: string }

  const TASKS: Record<string, string> = {
    title: 'A title', command: 'A command', todos: 'Todos in it', ask: 'A question',
    // No longer asked (3.17), and still in an older log.
    digest: 'What did I do?', related: 'Related', link: 'Todos to link', commands: 'Commands to add',
  };

  let items = $state<Head[]>([]);
  let total = $state(0);
  let loading = $state(true);
  let sel = $state<Entry | null>(null);
  let part = $state<'answer' | 'sent' | 'instruction'>('answer');

  async function load() {
    loading = true;
    try {
      const r = await GET('/api/ai/log?limit=300');
      items = r.items; total = r.total;
      if (items.length && !sel) await pick(items[0]);
    } catch (e) { app.fail(e); } finally { loading = false; }
  }

  async function pick(h: Head) {
    try { sel = await GET(`/api/ai/log/${h.id}`); } catch (e) { app.fail(e); }
  }

  async function clear() {
    if (!confirm(`Clear the AI log? All ${fmtNum(total)} entries go - nothing else changes.`)) return;
    try { await DELETE('/api/ai/log'); items = []; total = 0; sel = null; } catch (e) { app.fail(e); }
  }

  const secs = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
  const shown = $derived(sel ? sel[part] : '');

  onMount(load);
</script>

<Sheet width={1040}>
  {#snippet head()}
    <Icon name="history" size={17} class="text-accent shrink-0" />
    <h2 class="font-display text-[17px] font-bold flex-1">AI log <span class="text-[12px] font-normal text-ink-4 tabular-nums">{fmtNum(total)}</span></h2>
    <button class="btn btn-ghost btn-sm" disabled={!total} onclick={clear}><Icon name="trash" size={12} />Clear</button>
    <button class="icon-btn" title="Look again" onclick={load}><Icon name="refresh" size={14} class={loading ? 'animate-spin' : ''} /></button>
  {/snippet}
  <div class="flex h-[64vh] min-h-[360px]">
    <div class="w-[340px] shrink-0 border-r border-line overflow-y-auto thin-scroll p-2 flex flex-col gap-0.5">
      {#each items as h (h.id)}
        <button class="text-start rounded-lg px-2.5 py-2 hover:bg-surface-2" class:bg-surface-2={sel?.id === h.id} onclick={() => pick(h)}>
          <span class="flex items-center gap-1.5 text-[12.5px] font-[550] text-ink-1">
            {#if h.error}<Icon name="important" size={12} class="text-tone-rose shrink-0" />{/if}
            <span class="truncate">{TASKS[h.task] || h.task || 'A request'}</span>
            <span class="flex-1"></span>
            <span class="text-[11px] font-normal text-ink-4 tabular-nums shrink-0">{fmtDate(h.at)}</span>
          </span>
          <span class="block text-[11.5px] text-ink-3 truncate" dir="auto">{h.target || '—'}</span>
          <span class="block text-[10.5px] text-ink-4 truncate tabular-nums">{h.provider === 'ollama' ? 'Ollama' : 'Claude'} · {h.model} · {secs(h.ms)} · {fmtNum(h.sent_chars)} sent</span>
        </button>
      {/each}
      {#if !loading && !items.length}
        <div class="empty py-12!">
          <div class="badge w-11! h-11!"><Icon name="sparkle" size={20} /></div>
          <div class="text-[13px] font-semibold text-ink-1">Nothing asked yet</div>
          <div class="text-[12px] leading-relaxed px-3">Every question, title and todo list asked of a model shows up here, with what was sent and what came back.</div>
        </div>
      {/if}
    </div>
    <div class="flex-1 min-w-0 flex flex-col">
      {#if sel}
        <div class="px-5 pt-4 pb-3 border-b border-line flex flex-col gap-2">
          <div class="text-[12px] text-ink-3 flex flex-wrap gap-x-3 gap-y-1 tabular-nums">
            <span>{fmtFull(sel.at)}</span>
            <span>{sel.provider === 'ollama' ? 'Ollama' : 'Claude Code'} · {sel.model}</span>
            <span>{secs(sel.ms)}</span>
            <span>{fmtNum(sel.sent.length)} characters sent{sel.cut ? `, ${fmtNum(sel.cut)} left off the end` : ''}</span>
          </div>
          <div class="flex items-center gap-2">
            <div class="seg">
              <button class:is-on={part === 'answer'} onclick={() => (part = 'answer')}>{sel.error ? 'Error' : 'Answer'}</button>
              <button class:is-on={part === 'instruction'} onclick={() => (part = 'instruction')}>Instruction</button>
              <button class:is-on={part === 'sent'} onclick={() => (part = 'sent')}>Text sent</button>
            </div>
            <span class="flex-1"></span>
            <button class="btn btn-ghost btn-sm" disabled={!(part === 'answer' ? sel.answer || sel.error : shown)}
                    onclick={() => app.copyText(part === 'answer' ? sel!.answer || sel!.error : shown, 'Copied.')}><Icon name="copy" size={12} />Copy</button>
          </div>
        </div>
        <pre class="flex-1 min-h-0 overflow-auto thin-scroll m-0 px-5 py-4 mono text-[12px] leading-[1.6] whitespace-pre-wrap break-words text-ink-2"
             class:text-tone-rose={part === 'answer' && !!sel.error} dir="auto">{part === 'answer' ? sel.error || sel.answer || '(no answer)' : shown}</pre>
      {:else}
        <div class="empty flex-1"><div class="text-[12.5px]">Pick a request to see what went and what came back.</div></div>
      {/if}
    </div>
  </div>
</Sheet>
