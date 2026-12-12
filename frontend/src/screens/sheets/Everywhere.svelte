<!--
  Search Everywhere: one box for every kind of thing, in every project.
  Nothing typed, it lists the searches something was opened from.
-->
<script lang="ts">
  import { tick } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import { dirOf, fmtDate, fmtNum, shortPath } from '$lib/format';
  import { KIND_ICON } from '$lib/icons';
  import { esc, evRegex, markEscaped } from '$lib/render';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { ev } from './evstore.svelte';

  let input: HTMLInputElement;
  let list: HTMLDivElement;

  // A short selection on screen is what to look for - the way an editor's
  // "find" starts from the word under the cursor.
  const picked = String(window.getSelection?.() || '').trim();
  if (picked && picked.length < 80 && !picked.includes('\n')) ev.q = picked;
  ev.idx = 0;
  if (ev.q.trim()) ev.run();

  const rows = $derived(ev.rows);
  const groups = $derived(ev.q.trim() ? ev.shown : []);
  const typed = $derived(ev.q.trim().length > 1);

  /** Marks for the sheet's own query - not the header box's. */
  function mark(text: unknown) {
    return markEscaped(esc(String(text || '')), evRegex(ev.q));
  }

  function where(it: any) {
    if (it.kind === 'library') return ['Library', ...(it.trail || [])].join(' / ');
    if (it.kind === 'file') return it.project_name || shortPath(it.group);
    return it.project_name || 'General';
  }


  async function refocus() { await tick(); input?.focus(); }

  async function scrollToOn() {
    await tick();
    list?.querySelector('.is-on')?.scrollIntoView({ block: 'nearest' });
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      ev.idx = rows.length ? (ev.idx + step + rows.length) % rows.length : 0;
      scrollToOn();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      pick(rows[ev.idx], e.shiftKey);
    } else if (e.key === 'Tab' && ev.q.trim()) {
      e.preventDefault();
      ev.stepKind(e.shiftKey ? -1 : 1);
    } else if (e.key === 'Delete' && !ev.q.trim() && rows[ev.idx]?.history) {
      e.preventDefault();
      ev.forget(rows[ev.idx].q);
    }
  }

  /** Open a result - or, from the history, run that search again. Shift on a
   *  response only peeks at it, and stays where you are. */
  function pick(row: any, peek = false) {
    if (!row) return;
    if (row.history) {
      ev.q = row.q;
      refocus();
      ev.run();
      return;
    }
    const q = ev.q.trim();
    ev.settle();
    ev.remember(q);
    app.closeSheet('everywhere');
    // Asked by its number ("note 12"): open it plainly, not searched for
    // words it need not hold.
    if (row.ref) return void app.revealItem(row, '');
    if (peek && row.kind === 'response' && app.has('peekResponse')) app.act('peekResponse', row.id);
    else app.revealItem(row, q);
  }
</script>

<Sheet width={780} top="9vh" class="max-h-[80vh]! overflow-hidden">
  <div class="flex items-center gap-3 px-4 h-14 border-b border-line shrink-0">
    <Icon name="searchAll" size={18} class="text-accent" />
    <input bind:this={input} use:autofocus={'select'} class="field-bare text-[15px]" spellcheck="false" dir={dirOf(ev.q)}
           placeholder="Search everywhere — sessions, notes, todos, pictures, the Library, docs…"
           bind:value={ev.q} oninput={() => ev.queue()} onkeydown={onKey}>
    {#if ev.loading}<span class="spinner shrink-0"></span>{/if}
    <kbd>Esc</kbd>
  </div>

  <!-- the kinds, with what each found; Tab walks them -->
  {#if typed}
    <div class="px-3 py-2 border-b border-line flex items-center gap-1.5 flex-wrap shrink-0">
      <button class="chip {!ev.kind ? 'ev-kind-on' : 'chip-quiet'}" onclick={() => { ev.setKind(''); refocus(); }}>All</button>
      {#each ev.kinds as k (k.key)}
        <button class="chip {ev.kind === k.key ? 'ev-kind-on' : 'chip-quiet'}" disabled={!k.count && ev.kind !== k.key}
                onclick={() => { ev.setKind(k.key); refocus(); }}>
          <Icon name={KIND_ICON[k.key as keyof typeof KIND_ICON]} size={11} stroke={2} />{k.label}
          <span class="tabular-nums opacity-70">{fmtNum(k.count)}</span>
        </button>
      {/each}
    </div>
  {/if}

  <div bind:this={list} class="flex-1 min-h-0 overflow-y-auto thin-scroll p-2">
    {#if !ev.q.trim()}
      <!-- nothing typed: the recent searches -->
      <div class="flex items-center px-3 pt-1 pb-1.5">
        <span class="label mb-0!">Recent searches</span>
        <span class="flex-1"></span>
        {#if rows.length}
          <button class="text-[11px] text-ink-4 hover:text-ink-2" onclick={() => { ev.clearHistory(); refocus(); }}>Clear</button>
        {/if}
      </div>
      {#each rows as row (row.q)}
        <div class="palette-row group" class:is-on={ev.idx === row.i} role="option" aria-selected={ev.idx === row.i} tabindex="-1"
             onmouseenter={() => (ev.idx = row.i)} onclick={() => pick(row)} onkeydown={() => {}}>
          <Icon name="history" size={14} class="text-ink-4" />
          <span class="truncate" dir={dirOf(row.q)}>{row.q}</span>
          <button class="icon-btn icon-btn-sm ml-auto invisible group-hover:visible" title="Forget this search  (Delete)"
                  onclick={e => { e.stopPropagation(); ev.forget(row.q); refocus(); }}>
            <Icon name="x" size={12} stroke={2.2} />
          </button>
        </div>
      {:else}
        <div class="px-3 py-8 text-center text-[12.5px] text-ink-4 leading-relaxed">
          One box for everything in Sijil, in every project.<br>Searches you open something from are kept here.<br>
          <span class="text-ink-4/80">Type <b>note 12</b> to open a note by its number; Settings › About says what else a search understands.</span>
        </div>
      {/each}
    {/if}

    {#each groups as g (g.kind)}
      <div class="mb-2">
        <div class="ev-head">
          <Icon name={KIND_ICON[g.kind as keyof typeof KIND_ICON]} size={12} stroke={2} />
          <span>{g.label}</span>
          <span class="tabular-nums">{fmtNum(g.total)}</span>
          <span class="flex-1"></span>
          {#if !ev.kind && g.total > g.items.length}
            <button class="ev-more" onclick={() => { ev.setKind(g.kind); refocus(); }}>Show all {fmtNum(g.total)}</button>
          {/if}
        </div>
        {#each g.items as it (`${g.kind}:${it.id}`)}
          {@const done = it.kind === 'todo' && it.done}
          <div class="ev-row" class:is-on={ev.idx === it.i} role="option" aria-selected={ev.idx === it.i} tabindex="-1"
               onmouseenter={() => (ev.idx = it.i)} onclick={e => pick(it, e.shiftKey)} onkeydown={() => {}}>
            <div class="flex items-center gap-2 min-w-0">
              {#if it.kind === 'media'}
                <img class="ev-shot" src="/api/media/{it.id}/thumb" alt="" loading="lazy" draggable="false">
              {:else}
                <Icon name={done ? 'check' : KIND_ICON[it.kind as keyof typeof KIND_ICON]} size={14}
                      class="shrink-0 {done ? 'text-tone-sage' : 'text-ink-4'}" />
              {/if}
              <span class="ev-title truncate" class:done-title={done} dir={dirOf(it.title)}>{@html mark(it.title)}</span>
              {#if it.archived}<span class="chip chip-quiet h-[18px]! text-[10px]!">archived</span>{/if}
              <span class="flex-1"></span>
              <span class="ev-where" style:--c="var(--c-{it.project_color || (it.project_id ? 'tan' : 'sky')})">
                {#if it.kind !== 'library' && it.kind !== 'file'}<span class="dot"></span>{/if}
                <span class="truncate">{where(it)}</span>
              </span>
              {#if it.kind === 'note' || it.kind === 'todo'}<span class="item-num" title="{it.kind}:{it.id}">#{it.id}</span>{/if}
              <span class="text-[10.5px] text-ink-4 tabular-nums whitespace-nowrap w-[64px] text-end">{it.at ? fmtDate(it.at) : ''}</span>
            </div>
            {#if it.snippet}
              <div class="ev-snippet" dir={dirOf(it.snippet)}>{@html mark(it.snippet)}</div>
            {/if}
          </div>
        {/each}
      </div>
    {/each}

    {#if typed && ev.loading && !groups.length}
      <div class="px-3 py-10 flex items-center justify-center gap-2.5 text-[12.5px] text-ink-3">
        <span class="spinner"></span>Searching everywhere…
      </div>
    {:else if typed && !ev.loading && !groups.length}
      <div class="px-3 py-10 text-center">
        <div class="text-[13.5px] font-semibold text-ink-1">Nothing anywhere matches</div>
        <div class="text-[12px] text-ink-4 mt-1">Fewer words find more. "Quotes" keep a phrase together, and -word leaves it out.</div>
      </div>
    {/if}
  </div>

  <div class="px-4 h-9 border-t border-line flex items-center gap-3 text-[11px] text-ink-4 shrink-0">
    <span><kbd>↑</kbd><kbd>↓</kbd> move</span>
    <span><kbd>↵</kbd> go to it</span>
    {#if app.has('peekResponse')}<span><kbd>Shift</kbd><kbd>↵</kbd> peek at a response</span>{/if}
    <span><kbd>Tab</kbd> kind</span>
    <span class="flex-1"></span>
    {#if app.focused}<span class="truncate">Other projects open in their own window</span>{/if}
  </div>
</Sheet>

<style>
  .done-title { text-decoration: line-through; opacity: .6; }
</style>
