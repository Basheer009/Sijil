<!--
  Ask about this: a question about a note, a response, a doc file, a command
  or a todo - "a small summary", "this summary in Arabic", "what was
  delayed?" - answered from that text alone. A few questions to start from,
  any other typed; each answer stays in the thread, and the next question
  is asked with the thread, so "and in Arabic?" works. An answer can be
  copied or kept as a note.
-->
<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { renderBody } from '$lib/render';
  import { dirOf } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { aiName, aiVia, body, kindOf, type AiTarget } from './who';

  // `first`: a question to ask straight away - Explain on a command (3.7).
  let { target, first = '' }: { target: AiTarget; first?: string } = $props();

  const kind = $derived(kindOf(target));
  const PRESETS: Record<string, string[]> = {
    response: ['Give me a short summary', 'A short summary in Arabic', 'What was delayed or left for later?', 'What did it change, file by file?'],
    note: ['Give me a short summary', 'A short summary in Arabic', 'What is still open in it?', 'What is missing or unclear?'],
    doc: ['Summarize this file', 'What is it for, in two sentences?', 'List its key points', 'Summarize it in Arabic'],
    command: ['Explain what this does', 'Is it safe to run? What could it change?', 'What does each part mean?'],
    todo: ['Break it into small steps', 'What do I need before I can start?', 'Rewrite it as a clear todo'],
    text: ['Give me a short summary', 'A short summary in Arabic', 'What is still open in it?'],
  };

  let thread = $state<{ q: string; a: string; by: string; error?: boolean }[]>([]);
  let question = $state('');
  let busy = $state(false);
  let box: HTMLTextAreaElement | undefined = $state();
  let scroller: HTMLDivElement | undefined = $state();

  async function ask(q = question) {
    q = q.trim();
    if (!q || busy) return;
    busy = true;
    question = '';
    const earlier = thread.filter(t => !t.error).map(t => ({ q: t.q, a: t.a }));
    thread = [...thread, { q, a: '', by: '' }];
    await scrollDown();
    try {
      const r = await POST('/api/ai/ask', { ...body(target), question: q, earlier });
      thread = thread.map((t, i) => (i === thread.length - 1 ? { ...t, a: r.answer, by: r.by } : t));
    } catch (e: any) {
      thread = thread.map((t, i) => (i === thread.length - 1 ? { ...t, a: String(e.message), error: true } : t));
    } finally {
      busy = false;
      await scrollDown();
      box?.focus();
    }
  }

  async function scrollDown() {
    await tick();
    scroller?.querySelector('.turn:last-child')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); }
  }

  async function keep(t: { q: string; a: string }) {
    const from = target.label ? ` — ${target.label}` : '';
    const note = await app.act('newNote', `# ${t.q}${from}\n\n${t.a}`, null, 'markdown');
    if (note) app.closeSheet();
  }

  $effect(() => { box?.focus(); });
  onMount(() => { if (first) ask(first); });
</script>

<Sheet width={720}>
  {#snippet head()}
    <Icon name="chat" size={17} class="text-accent shrink-0" />
    <div class="flex-1 min-w-0">
      <h2 class="font-display text-[17px] font-bold">Ask about this</h2>
      {#if target.label}<p class="text-[12px] text-ink-3 truncate">{target.label}</p>{/if}
    </div>
  {/snippet}
  <div bind:this={scroller} class="px-7 py-5 min-h-[220px] flex flex-col gap-5">
    {#if !thread.length}
      <div class="flex flex-col gap-2">
        <p class="text-[12.5px] text-ink-3">{aiName()} reads this {kind === 'text' ? 'text' : kind} and answers from it alone. Start with one of these, or ask your own.</p>
        <div class="flex flex-wrap gap-1.5">
          {#each PRESETS[kind] || PRESETS.text as p (p)}
            <button class="btn btn-sm" onclick={() => ask(p)}><Icon name="sparkle" size={12} />{p}</button>
          {/each}
        </div>
      </div>
    {/if}
    {#each thread as t, i (i)}
      <div class="turn flex flex-col gap-2">
        <div class="self-end max-w-[85%] rounded-xl px-3.5 py-2 text-[13px] bg-surface-2 text-ink-1" dir="auto">{t.q}</div>
        {#if !t.a && busy && i === thread.length - 1}
          <div class="flex items-center gap-2.5 py-3 text-[13px] text-ink-3">
            <Icon name="sparkle" size={16} class="animate-spin text-accent" /> {aiName()} is reading it…
          </div>
        {:else if t.error}
          <div class="notice"><Icon name="important" size={15} class="text-tone-rose mt-px" /><p>{t.a}</p></div>
        {:else}
          <div class="prose text-[14px]!" dir={dirOf(t.a.slice(0, 600))}>{@html renderBody(t.a)}</div>
          <div class="flex items-center gap-1.5">
            <span class="text-[11px] text-ink-4 flex-1">{t.by}</span>
            <button class="btn btn-ghost btn-sm" onclick={() => app.copyText(t.a, 'Answer copied.')}><Icon name="copy" size={12} />Copy</button>
            <button class="btn btn-ghost btn-sm" onclick={() => keep(t)}><Icon name="note" size={12} />Keep as a note</button>
          </div>
        {/if}
      </div>
    {/each}
  </div>
  <div class="px-6 py-3 border-t border-line flex flex-col gap-2">
    <div class="flex items-end gap-2">
      <textarea bind:this={box} bind:value={question} rows="2" dir="auto" onkeydown={onKey}
                class="field flex-1 resize-none text-[13px] leading-[1.5] py-2!"
                placeholder={thread.length ? 'Ask more about it…  (Enter asks, Shift+Enter a new line)' : 'Ask anything about it…  (Enter asks)'}></textarea>
      <button class="btn btn-accent" disabled={busy || !question.trim()} onclick={() => ask()}>Ask</button>
    </div>
    <span class="text-[11px] text-ink-4">{aiVia()} Every request is in the AI log
      (<button class="underline hover:text-ink-2" onclick={() => app.act('aiLog')}>open it</button>).</span>
  </div>
</Sheet>
