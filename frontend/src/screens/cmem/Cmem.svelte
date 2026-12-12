<!--
  claude-mem: what its observer noted in this project's sessions, read from
  its own database. Read-only; Copy into a note makes it Sijil's.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { fmtFull, fmtNum, shortPath } from '$lib/format';
  import { esc, markEscaped, queryRegex } from '$lib/render';
  import Icon from '../../ui/Icon.svelte';
  import { cmem, type CmemItem } from './store.svelte';

  const mark = (text: string | undefined) => markEscaped(esc(text || ''), queryRegex(app.q));
  const parts = (item: CmemItem) => ([['Investigated', item.investigated], ['Learned', item.learned],
    ['Completed', item.completed], ['Next steps', item.next_steps], ['Notes', item.notes]] as const).filter(p => p[1]);
</script>

<div class="px-6 h-12 flex items-center gap-2 border-b border-line shrink-0">
  <div class="seg p-[2px]!">
    <button class:is-on={cmem.kind === 'summaries'} onclick={() => cmem.setKind('summaries')} title="One per session: what was asked, learned, done, and what is next">
      Sessions<span class="n">{fmtNum(cmem.counts.summaries)}</span></button>
    <button class:is-on={cmem.kind === 'observations'} onclick={() => cmem.setKind('observations')} title="Everything the observer noted as it watched">
      Observations<span class="n">{fmtNum(cmem.counts.observations)}</span></button>
  </div>
  <span class="flex-1"></span>
  {#if cmem.names.length}
    <span class="text-[11.5px] text-ink-4 truncate">claude-mem's {cmem.names.length > 1 ? 'projects' : 'project'}: {cmem.names.join(', ')}</span>
  {/if}
  {#if cmem.setAside}
    <span class="chip chip-quiet h-[20px]! shrink-0"
          title="claude-mem files by folder name only. These sessions are another Sijil project's of the same name - by the responses it filed, or by the folders their files are in.">
      {cmem.setAside} session{cmem.setAside === 1 ? '' : 's'} left to the other {cmem.names[0] || ''}</span>
  {/if}
  <button class="icon-btn" onclick={() => cmem.load()} title="Read it again"><Icon name="refresh" size={15} class={cmem.loading ? 'animate-spin' : ''} /></button>
</div>

<div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
  <div class="read-col mx-auto px-6 py-5 flex flex-col gap-3">
    {#each cmem.items as item (item.id)}
      <article class="card cmem-card">
        <div class="flex items-center gap-2 text-[11.5px] text-ink-4">
          {#if item.type !== undefined}<span class="chip chip-quiet h-[20px]!">{item.type}</span>{/if}
          <span>{fmtFull(item.at)}</span>
          {#if cmem.names.length > 1}<span>· {item.project}</span>{/if}
          <span class="flex-1"></span>
          <button class="icon-btn icon-btn-sm" onclick={() => app.copyText(cmem.text(item), 'Copied.')} title="Copy as markdown"><Icon name="copy" size={14} /></button>
          <button class="icon-btn icon-btn-sm" onclick={() => cmem.toNote(item)} title="Copy into a new note in this project"><Icon name="note" size={14} /></button>
        </div>
        {#if item.type !== undefined}
          <div class="mt-1.5">
            <div class="text-[14px] font-semibold text-ink-1">{@html mark(item.title)}</div>
            {#if item.subtitle}<div class="text-[12.5px] text-ink-3 mt-0.5">{@html mark(item.subtitle)}</div>{/if}
            {#if item.narrative}<div class="text-[13px] text-ink-2 leading-relaxed mt-2 whitespace-pre-wrap">{@html mark(item.narrative)}</div>{/if}
            {#if item.facts?.length}
              <ul class="cmem-facts mt-2">
                {#each item.facts as f, i (i)}<li>{@html mark(f)}</li>{/each}
              </ul>
            {/if}
          </div>
        {:else}
          <div class="mt-1.5 flex flex-col gap-2">
            <div class="text-[14px] font-semibold text-ink-1 whitespace-pre-wrap">{@html mark(item.request)}</div>
            {#each parts(item) as [label, text] (label)}
              <div>
                <div class="label mb-0.5!">{label}</div>
                <div class="text-[13px] text-ink-2 leading-relaxed whitespace-pre-wrap">{@html mark(text)}</div>
              </div>
            {/each}
          </div>
        {/if}
        {#if item.files.length}
          <div class="flex flex-wrap gap-1 mt-2.5">
            {#each item.files.slice(0, 8) as f, i (i)}<span class="chip chip-quiet h-[20px]! mono text-[10.5px]!" title={f}>{shortPath(f)}</span>{/each}
            {#if item.files.length > 8}<span class="text-[11px] text-ink-4 self-center">+{item.files.length - 8}</span>{/if}
          </div>
        {/if}
      </article>
    {/each}

    {#if cmem.more}
      <button class="btn self-center" disabled={cmem.loading} onclick={() => cmem.load(true)}>Show older</button>
    {/if}
    {#if !cmem.loading && !cmem.items.length}
      <div class="empty py-16!">
        <div class="badge w-11! h-11!"><Icon name="brain" size={20} /></div>
        <div class="text-[13px] font-semibold text-ink-1">{cmem.error || (app.searching ? 'Nothing matches' : 'claude-mem has nothing for this project')}</div>
        {#if !cmem.error && !app.searching}
          <div class="text-[12px] leading-relaxed px-3 max-w-md">claude-mem files a project under the name of the folder Claude ran in. This project is read as <b>{cmem.names.join(', ')}</b> - link its Claude folders in Claude sessions &amp; links to add theirs.</div>
        {/if}
      </div>
    {/if}
  </div>
</div>
