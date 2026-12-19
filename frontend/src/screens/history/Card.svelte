<!--
  One turn: what the user asked, and what Claude answered. The answer is
  rendered, never editable; the actions float on the card's top edge, and a
  right-click opens the same menu as ⋯.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { icon } from '$lib/icons';
  import { countMatches, esc, excerptWindows, markEscaped, markHtml, queryRegex, renderBody } from '$lib/render';
  import { dirOf, fmtChars, fmtDate, fmtFull } from '$lib/format';
  import { history, modelName, type Response } from './store.svelte';
  import Steps from './Steps.svelte';

  let { r }: { r: Response } = $props();

  const re = $derived(queryRegex(history.query));
  const expanded = $derived(history.isExpanded(r.id));
  const long = $derived(history.isLong(r));
  const promptOpen = $derived(history.promptOpen.has(r.id));
  const promptLong = $derived(history.promptLong(r));
  const matches = $derived(re ? countMatches(r.body, re) + countMatches(r.prompt || '', re) : 0);
  // What Claude did: a folded bar under every card that did something (3.9),
  // opened by hand - or by a filter on what turns did.
  const stepsBar = $derived(history.hasSteps(r));
  const stepsOpen = $derived(history.stepsOpen.has(r.id) || (!!history.has && stepsBar));
  const stepsLabel = $derived([
    r.commands ? `${r.commands} command${r.commands === 1 ? '' : 's'}` : '',
    r.agents ? `${r.agents} agent${r.agents === 1 ? '' : 's'}` : '',
    r.messages ? `${r.messages} message${r.messages === 1 ? '' : 's'}` : '',
  ].filter(Boolean).join(' · '));

  const html = $derived.by(() => {
    // While searching, a collapsed card shows the lines that matched rather
    // than the first four thousand characters. Each window renders on its
    // own so a join can never pass for a paragraph break.
    const cut = expanded ? null : excerptWindows(r.body, re);
    let out: string;
    if (cut) {
      const gap = '<div class="excerpt-gap" aria-hidden="true"></div>';
      out = (cut.head ? gap : '') + cut.windows.map((w: string) => renderBody(w)).join(gap) + (cut.tail ? gap : '');
    } else {
      // A collapsed card only ever shows ~260px of text, so rendering 40 KB
      // of it is wasted work on every scroll.
      out = renderBody(r.body, expanded ? 0 : 4000);
    }
    return markHtml(out, re);
  });

  const promptHtml = $derived.by(() => {
    if (promptOpen) return markEscaped(esc((r.prompt || '').trim()), re);
    const text = (r.prompt || '').replace(/\s+/g, ' ').trim();
    return markEscaped(esc(text.length > 400 ? `${text.slice(0, 400)}…` : text), re);
  });

  /* A right-click on a card is the card's menu - unless text inside it is
   * selected: then it is the browser's own (Copy, spelling), which is what
   * a right-click on a selection means. A picture keeps the picture menu,
   * a link the link's. */
  function onContextMenu(e: MouseEvent) {
    const card = e.currentTarget as HTMLElement;
    const target = e.target as HTMLElement;
    if (target.closest('img, a[href]')) return;
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed && sel.toString().trim() && sel.containsNode(card, true)) return;
    app.openContextMenu('response-card', e, r);
  }

  /** Ctrl+click selects, as on a note or a todo - a link keeps its own. */
  function onClick(e: MouseEvent) {
    if (!(e.ctrlKey || e.metaKey) || (e.target as HTMLElement).closest('a[href], button')) return;
    e.preventDefault();
    history.toggleSelect(r.id);
  }
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<article class="card" id="r-{r.id}" onclick={onClick} data-row="r{r.id}" class:is-selected={history.selected.has(r.id)}
         oncontextmenu={onContextMenu}>
  <div class="flex items-start gap-3 px-4 pt-3">
    <div class="flex-1 min-w-0">
      {#if r.prompt}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <div class="prompt-line" class:is-long={promptLong} onclick={() => history.togglePrompt(r)}
             title={promptLong ? (promptOpen ? 'Click to fold the prompt' : 'Click to read the whole prompt') : ''}>
          <span class="q" title="What you asked">{@html icon('reply', 11, 2.2)}</span>
          <span class="min-w-0 {promptOpen ? 'whitespace-pre-wrap break-words' : 'line-clamp-2'}" dir={dirOf(r.prompt)}>{@html promptHtml}</span>
          {#if promptLong}<span class="prompt-more ico" class:is-open={promptOpen}>{@html icon('chevronDown', 12, 2.2)}</span>{/if}
        </div>
      {:else}
        <div class="text-[12px] text-ink-4 flex items-center gap-1.5">
          <span class="ico">{@html icon(r.origin === 'imported' ? 'archive' : 'responses', 12)}</span>
          <span>{r.origin === 'imported' ? 'From the old notes folder' : (r.session || 'Claude')}</span>
        </div>
      {/if}
      {#if r.media?.length}
        <div class="prompt-shots">
          {#each r.media.slice(0, 6) as m (m.id)}
            <button class="shot" onclick={() => app.act('openMedia', m.id, r.media.map(x => x.id))} title="The image you showed Claude with this prompt">
              <img src="/api/media/{m.id}/thumb" alt="" loading="lazy" draggable="false">
            </button>
          {/each}
          {#if r.media.length > 6}<span class="text-[11px] text-ink-4 self-center">+{r.media.length - 6}</span>{/if}
        </div>
      {/if}
    </div>
    <div class="flex items-center gap-1.5 shrink-0 pt-px">
      {#if history.searching && matches}
        <button class="chip chip-quiet" onclick={() => history.jumpToCard(r.id)}>{matches} match{matches === 1 ? '' : 'es'}</button>
      {/if}
      {#if history.global}
        <span class="chip chip-quiet" style:--c="var(--c-{r.project_color})">{r.project_name}</span>
      {/if}
      <span class="text-[11px] text-ink-4 tabular-nums" title={fmtFull(r.occurred_at)}>
        {fmtDate(r.occurred_at)}
      </span>
    </div>
  </div>

  <div class="px-4 pt-2 pb-3" data-response-id={r.id} data-pid={r.project_id}>
    <div class="prose {history.isClamped(r) ? 'clamped max-h-[280px]' : ''}">{@html html}</div>
    {#if long && !history.searching}
      <button onclick={() => history.toggleExpand(r.id)}
              class="mt-2 inline-flex items-center gap-1 text-[12px] font-semibold text-accent hover:text-accent-hi">
        <span>{expanded ? 'Show less' : `Show all · ${fmtChars(r.char_count)} chars`}</span>
        <span class="ico">{@html icon(expanded ? 'chevronUp' : 'chevronDown', 13, 2.2)}</span>
      </button>
    {/if}
  </div>

  {#if stepsBar}
    <div class="px-4 pb-3 -mt-1">
      <div class="flex items-center gap-2">
        <button class="steps-bar" class:is-open={stepsOpen} onclick={() => history.toggleSteps(r, !stepsOpen)}
                title={stepsOpen ? 'Fold what Claude did' : 'What Claude did in this turn'}>
          <span class="ico steps-chev">{@html icon('chevronRight', 11, 2.4)}</span>
          <span class="ico">{@html icon('terminal', 12)}</span>
          <span>{stepsLabel}</span>
        </button>
        <span class="flex-1"></span>
        {#if r.model}<span class="text-[11px] text-ink-4" title={r.model}>{modelName(r.model)}</span>{/if}
      </div>
      {#if stepsOpen}<div class="mt-2"><Steps id={r.id} pid={r.project_id} compact /></div>{/if}
    </div>
  {/if}

  {#if r.tags?.length || r.copies}
    <div class="card-foot">
      {#each r.tags as t (t)}
        <button class="chip chip-quiet" onclick={() => history.setTagFilter(t)}>#{t}</button>
      {/each}
      {#if r.copies}
        <button class="inline-flex items-center gap-1 hover:text-ink-2" title="Notes or todos made from this" onclick={() => history.openPeek(r.id)}>
          <span class="ico">{@html icon('copy', 11)}</span><span>copied {r.copies}×</span>
        </button>
      {/if}
    </div>
  {/if}

  <div class="card-actions">
    <button class="icon-btn icon-btn-sm" onclick={() => history.openPeek(r.id)} title="Open it whole, with its prompt and what was made from it"><span class="ico">{@html icon('expand', 14)}</span></button>
    {#if r.session_id && history.session !== r.session_id}
      <button class="icon-btn icon-btn-sm" onclick={() => history.showSession(r.session_id!)} title="Show this session's turns, in order"><span class="ico">{@html icon('session', 14)}</span></button>
    {/if}
    <button class="icon-btn icon-btn-sm" onclick={() => app.copyText(r.body)} title="Copy the response"><span class="ico">{@html icon('copy', 14)}</span></button>
    <button class="icon-btn icon-btn-sm" onclick={() => history.noteFrom(r)} title="Copy into a new note"><span class="ico">{@html icon('note', 14)}</span></button>
    <button class="icon-btn icon-btn-sm" onclick={() => history.todoFrom(r)} title="Make a todo linked to this"><span class="ico">{@html icon('todo', 14)}</span></button>
    <button class="icon-btn icon-btn-sm" data-menu onclick={e => app.openMenu('response-card', e, r)} title="More"><span class="ico">{@html icon('more', 15)}</span></button>
  </div>
</article>
