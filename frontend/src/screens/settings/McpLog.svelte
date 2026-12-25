<!--
  The MCP log (3.12): every tool call a Claude Code session made through
  SijilMCP - which tool, from which folder and so which project, how long it
  took - and, for the one picked, what it asked and what it was told (the
  first 4,000 characters). The newest 300 are kept. A call made while Sijil
  was closed never got here: SijilMCP told the session so itself.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { GET, DELETE } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { fmtDate, fmtFull, fmtNum } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  interface Head { id: number; at: number; tool: string; arguments_head: string; cwd: string; place: string; client: string; answer_chars: number; error: string; ms: number }
  interface Entry extends Head { arguments: string; answer: string }

  const TOOLS: Record<string, string> = {
    search: 'Searched', read: 'Read', sessions: 'Listed sessions', notes: 'Listed notes', todos: 'Listed todos',
    write_note: 'Wrote a note', edit_note: 'Edited its note', add_todo: 'Added a todo', finish_todo: 'Finished a todo',
  };
  const WRITES = new Set(['write_note', 'edit_note', 'add_todo', 'finish_todo']);

  let items = $state<Head[]>([]);
  let total = $state(0);
  let loading = $state(true);
  let sel = $state<Entry | null>(null);
  let part = $state<'answer' | 'arguments'>('answer');

  async function load() {
    loading = true;
    try {
      const r = await GET('/api/mcp/log?limit=300');
      items = r.items; total = r.total;
      if (items.length && !sel) await pick(items[0]);
    } catch (e) { app.fail(e); } finally { loading = false; }
  }

  async function pick(h: Head) {
    try { sel = await GET(`/api/mcp/log/${h.id}`); } catch (e) { app.fail(e); }
  }

  async function clear() {
    if (!confirm(`Clear the MCP log? All ${fmtNum(total)} entries go - nothing else changes.`)) return;
    try { await DELETE('/api/mcp/log'); items = []; total = 0; sel = null; } catch (e) { app.fail(e); }
  }

  const secs = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
  /** The arguments as Claude sent them, one per line. */
  function pretty(json: string): string {
    try { return JSON.stringify(JSON.parse(json), null, 2); } catch { return json; }
  }
  /** `{"query":"x","kind":"notes"}` as `query: x · kind: notes`, for the list. */
  function brief(json: string): string {
    try {
      const o = JSON.parse(json);
      return Object.entries(o).map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`).join(' · ');
    } catch { return json; }
  }
  const shown = $derived(!sel ? '' : part === 'arguments' ? pretty(sel.arguments) : sel.error || sel.answer || '(nothing)');
  const more = $derived(sel && part === 'answer' && !sel.error ? sel.answer_chars - sel.answer.length : 0);

  onMount(load);
</script>

<Sheet width={1040}>
  {#snippet head()}
    <Icon name="claude" size={17} class="text-accent shrink-0" />
    <h2 class="font-display text-[17px] font-bold flex-1">MCP log <span class="text-[12px] font-normal text-ink-4 tabular-nums">{fmtNum(total)}</span></h2>
    <button class="btn btn-ghost btn-sm" disabled={!total} onclick={clear}><Icon name="trash" size={12} />Clear</button>
    <button class="icon-btn" title="Look again" onclick={load}><Icon name="refresh" size={14} class={loading ? 'animate-spin' : ''} /></button>
  {/snippet}
  <div class="flex h-[64vh] min-h-[360px]">
    <div class="w-[340px] shrink-0 border-r border-line overflow-y-auto thin-scroll p-2 flex flex-col gap-0.5">
      {#each items as h (h.id)}
        <button class="text-start rounded-lg px-2.5 py-2 hover:bg-surface-2" class:bg-surface-2={sel?.id === h.id} onclick={() => pick(h)}>
          <span class="flex items-center gap-1.5 text-[12.5px] font-[550] text-ink-1">
            {#if h.error}<Icon name="important" size={12} class="text-tone-rose shrink-0" />
            {:else if WRITES.has(h.tool)}<Icon name="edit" size={12} class="text-accent shrink-0" />{/if}
            <span class="truncate">{TOOLS[h.tool] || h.tool}</span>
            <span class="flex-1"></span>
            <span class="text-[11px] font-normal text-ink-4 tabular-nums shrink-0" title={fmtFull(h.at)}>{fmtDate(h.at)}</span>
          </span>
          <span class="block text-[11.5px] text-ink-3 truncate" dir="auto">{brief(h.arguments_head) || '—'}</span>
          <span class="block text-[10.5px] text-ink-4 truncate tabular-nums">{h.place} · {secs(h.ms)}{h.error ? '' : ` · ${fmtNum(h.answer_chars)} back`}</span>
        </button>
      {/each}
      {#if !loading && !items.length}
        <div class="empty py-12!">
          <div class="badge w-11! h-11!"><Icon name="claude" size={20} /></div>
          <div class="text-[13px] font-semibold text-ink-1">No calls yet</div>
          <div class="text-[12px] leading-relaxed px-3">Every search, read and write a Claude Code session makes through Sijil shows up here, with what it asked and what it was told.</div>
        </div>
      {/if}
    </div>
    <div class="flex-1 min-w-0 flex flex-col">
      {#if sel}
        <div class="px-5 pt-4 pb-3 border-b border-line flex flex-col gap-2">
          <div class="text-[12px] text-ink-3 flex flex-wrap gap-x-3 gap-y-1 tabular-nums">
            <span>{fmtFull(sel.at)}</span>
            <span class="mono">{sel.tool}</span>
            <span>{sel.place}</span>
            <span>{secs(sel.ms)}</span>
            {#if sel.client}<span>{sel.client}</span>{/if}
          </div>
          {#if sel.cwd}<div class="text-[11.5px] text-ink-4 mono truncate" title={sel.cwd}>{sel.cwd}</div>{/if}
          <div class="flex items-center gap-2">
            <div class="seg">
              <button class:is-on={part === 'answer'} onclick={() => (part = 'answer')}>{sel.error ? 'Error' : 'What it was told'}</button>
              <button class:is-on={part === 'arguments'} onclick={() => (part = 'arguments')}>What it asked</button>
            </div>
            <span class="flex-1"></span>
            <button class="btn btn-ghost btn-sm" onclick={() => app.copyText(shown, 'Copied.')}><Icon name="copy" size={12} />Copy</button>
          </div>
        </div>
        <pre class="flex-1 min-h-0 overflow-auto thin-scroll m-0 px-5 py-4 mono text-[12px] leading-[1.6] whitespace-pre-wrap break-words text-ink-2"
             class:text-tone-rose={part === 'answer' && !!sel.error} dir="auto">{shown}{more > 0 ? `\n\n[… ${fmtNum(more)} more characters were sent, not kept in the log]` : ''}</pre>
      {:else}
        <div class="empty flex-1"><div class="text-[12.5px]">Pick a call to see what it asked and what it was told.</div></div>
      {/if}
    </div>
  </div>
</Sheet>
