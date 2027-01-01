<!--
  One todo. Open ones show their details and what they link to; a done one
  is a quiet line - the task and when it was done.

  Selecting: the square in the gutter (on hover), Ctrl+click, or Shift+click
  for a run. Once anything is selected a plain click on a row selects too,
  the way a list of photos works, and a double click no longer edits.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { clock } from '$lib/clock.svelte';
  import { esc, markEscaped, queryRegex } from '$lib/render';
  import { dirOf, fmtDate } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { head, more, remindLabel, todos, type Todo } from './store.svelte';
  import RunBox from './RunBox.svelte';
  import { atWork } from './runs';

  let { t }: { t: Todo } = $props();

  const picked = $derived(todos.selected.has(t.id));
  const selecting = $derived(todos.selected.size > 0);
  const editing = $derived(todos.editing === t.id);
  const title = $derived(head(t));
  const details = $derived(t.done ? '' : more(t));
  const LINK_HINT: Record<string, string> = { note: 'Open the note', media: 'Look at the image', response: 'Read the response' };
  const LINK_NAME: Record<string, string> = { note: 'Note', media: 'Image', response: 'Response' };

  /** The header box's words, marked. `esc` first: the text is the user's. */
  const mark = (s: string) => markEscaped(esc(s), queryRegex(app.q));

  /** Clicks on the row itself, not on its buttons, chips or edit box. */
  function onClick(e: MouseEvent) {
    if ((e.target as HTMLElement).closest('button, a, textarea, .link-chip')) return;
    if (e.ctrlKey || e.metaKey) { e.preventDefault(); todos.pick(t); }
    else if (e.shiftKey && selecting) { e.preventDefault(); window.getSelection()?.removeAllRanges(); todos.pick(t, true); }
    else if (selecting) todos.pick(t);
  }

  function onDblClick(e: MouseEvent) {
    if (selecting || t.done || (e.target as HTMLElement).closest('button, .link-chip, .run')) return;
    todos.startEdit(t);
  }

  function onContext(e: MouseEvent) {
    // The edit box keeps the WebView2 menu: spelling, cut, paste.
    if ((e.target as HTMLElement).closest('textarea')) return;
    app.openContextMenu('todo-row', e, t);
  }

  /** Enter saves, Shift+Enter breaks the line; Esc puts it back as it was. */
  function onEditKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); todos.saveEdit(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); todos.cancelEdit(); }
  }

  function focusEnd(node: HTMLTextAreaElement) {
    requestAnimationFrame(() => {
      node.focus();
      node.selectionStart = node.selectionEnd = node.value.length;
    });
  }
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="todo todo-row" class:is-done={!!t.done} class:is-picked={picked} class:selecting id="todo-{t.id}"
     onclick={onClick} ondblclick={onDblClick} oncontextmenu={onContext}>
  <button class="todo-pick" class:on={picked} title={picked ? 'Unselect  (Ctrl+click)' : 'Select  (Ctrl+click)'}
          aria-pressed={picked} onclick={e => todos.pick(t, e.shiftKey)}>
    <Icon name="check" size={10} stroke={3} />
  </button>
  <button class="todo-check" onclick={() => todos.toggle(t)} title={t.done ? 'Reopen' : 'Done'}>
    <Icon name="check" size={11} stroke={3} />
  </button>

  <div class="flex-1 min-w-0" class:cursor-text={!selecting && !t.done}>
    {#if editing}
      <textarea class="field grow text-[13.5px]!" bind:value={todos.editText} use:focusEnd
                onkeydown={onEditKey} onblur={() => todos.saveEdit()}></textarea>
    {:else}
      <div class="todo-head" dir={dirOf(title)}>{@html mark(title)}</div>
      {#if details}<div class="todo-more" dir={dirOf(details)}>{@html mark(details)}</div>{/if}
      {#if t.done || t.author === 'claude'}
        <div class="list-meta mt-0.5 flex items-center gap-1">
          {#if t.author === 'claude'}<span class="inline-flex items-center gap-1" title="Added by a Claude Code session, through Sijil's MCP server"><Icon name="claude" size={10} />Claude</span>{/if}
          {#if t.done}<span>{t.author === 'claude' ? '· ' : ''}done {fmtDate(t.done_at)}</span>{/if}
        </div>
      {/if}
    {/if}

    {#if !t.done && t.remind_at}
      {@const due = t.remind_at <= clock.now / 1000}
      <button class="remind-chip" class:is-due={due} onclick={() => app.openSheet('todo-remind', { todo: t })} title="The reminder - click to change it">
        <Icon name="alarm" size={12} />{remindLabel(t.remind_at, clock.now / 1000)}
      </button>
    {/if}

    {#if !t.done && t.links.length}
      <div class="flex items-center gap-1.5 flex-wrap mt-2">
        {#each t.links as l (`${l.kind}${l.id}`)}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
          <span class="link-chip" class:is-archived={!!l.archived} class:has-shot={l.kind === 'media'}
                title={LINK_HINT[l.kind]} onclick={() => todos.openLink(l)}>
            {#if l.kind === 'media'}
              <img class="chip-shot" src="/api/media/{l.id}/thumb" alt="" draggable="false">
            {:else}
              <Icon name={l.kind === 'note' ? 'note' : 'responses'} size={12} />
            {/if}
            <span class="truncate">{l.title || LINK_NAME[l.kind]}</span>
            <button class="ico text-ink-4 hover:text-ink-1 -mr-1" title="Unlink"
                    onclick={e => { e.stopPropagation(); todos.unlink(t, l); }}><Icon name="x" size={10} stroke={2.4} /></button>
          </span>
        {/each}
      </div>
    {/if}
    {#if t.run}<RunBox {t} run={t.run} />{/if}
  </div>

  <span class="item-num shrink-0 self-start mt-[3px]" title="todo:{t.id} - the number a Claude Code session calls it by">#{t.id}</span>
  <div class="todo-actions flex items-center gap-0.5 shrink-0">
    {#if !t.done}
      {#if app.claudeCode && t.project_id && !atWork(t.run)}
        <button class="icon-btn icon-btn-sm" onclick={() => app.openSheet('todo-give', { todo: t })} title={t.run ? 'Give to Claude again' : 'Give to Claude'}><Icon name="claude" size={14} /></button>
      {/if}
      <button class="icon-btn icon-btn-sm" onclick={() => app.openSheet('todo-remind', { todo: t })} title="Remind me"><Icon name="alarm" size={14} /></button>
      <button class="icon-btn icon-btn-sm" onclick={() => todos.addDetailsNote(t)} title="Write details in a new linked note"><Icon name="note" size={14} /></button>
      <button class="icon-btn icon-btn-sm" onclick={() => todos.startEdit(t)} title="Edit  (double-click)"><Icon name="edit" size={14} /></button>
      <button class="icon-btn icon-btn-sm" onclick={() => todos.move(t)} title={t.project_id ? 'Move to another project, or General' : 'Move to a project'}><Icon name="move" size={14} /></button>
    {/if}
    <button class="icon-btn icon-btn-sm" onclick={() => todos.remove(t)} title="Delete"><Icon name="trash" size={14} /></button>
  </div>
</div>

<style>
  .todo-row { position: relative; }
  .remind-chip {
    display: inline-flex; align-items: center; gap: 5px; margin-top: 6px;
    height: 22px; padding: 0 8px; border-radius: 99px;
    font-size: 11.5px; color: rgb(var(--text-3)); background: rgb(var(--surface-3));
  }
  .remind-chip:hover { color: rgb(var(--text-1)); }
  .remind-chip.is-due { color: rgb(var(--c-amber)); background: rgb(var(--c-amber) / .14); font-weight: 600; }
  /* The select square sits in the gutter left of the row, so choosing it
     never moves the text. It shows on hover, and on every row while
     anything is selected. */
  .todo-pick {
    position: absolute; left: -24px; top: 13px;
    width: 16px; height: 16px; border-radius: 5px;
    display: grid; place-items: center;
    border: 1.5px solid rgb(var(--line-2));
    background: rgb(var(--surface-0));
    color: transparent;
    opacity: 0;
    transition: opacity .12s, background-color .12s, border-color .12s;
  }
  .todo-row:hover .todo-pick, .todo-row.selecting .todo-pick, .todo-pick:focus-visible { opacity: 1; }
  .todo-pick:hover { border-color: rgb(var(--accent)); }
  .todo-pick.on { background: rgb(var(--accent)); border-color: rgb(var(--accent)); color: rgb(var(--surface-0)); }
  .todo-row.selecting { cursor: pointer; user-select: none; }
  .todo-row.is-picked { background: rgb(var(--accent) / .07); border-color: rgb(var(--accent) / .45); }
</style>
