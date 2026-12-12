<!--
  "Link to a todo…" - a note or a response, tied to one of this place's open
  todos, or to a new one written on the spot. Any screen opens it with
  `app.act('linkTodo', { note_id?, response_id?, text?, project_id?, onLinked? })`.

  Type to narrow, ↑↓ and Enter to pick. The top row makes a new todo: from
  what is typed, else from the text the caller offered.
-->
<script lang="ts">
  import { GET, POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import { dirOf, fmtDate } from '$lib/format';
  import { firstLine } from '$lib/text';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { head, todos, type Todo } from './store.svelte';

  let { note_id = 0, response_id = 0, text = '', project_id = null, onLinked }: {
    note_id?: number; response_id?: number; text?: string; project_id?: number | null;
    onLinked?: (todo: Todo) => void;
  } = $props();

  // The place it opened over, kept: the window may move on underneath.
  // svelte-ignore state_referenced_locally
  const pid = project_id ?? app.pid;
  // svelte-ignore state_referenced_locally
  const then = onLinked;   // props are gone once the sheet has closed
  // svelte-ignore state_referenced_locally
  const links = [
    ...(note_id ? [{ kind: 'note', id: note_id }] : []),
    ...(response_id ? [{ kind: 'response', id: response_id }] : []),
  ];

  let q = $state('');
  let list = $state<Todo[]>([]);
  let loaded = $state(false);
  let active = $state(0);
  let busy = false;

  const isLinked = (t: Todo) => links.some(k => t.links.some(l => l.kind === k.kind && l.id === k.id));
  const fresh = $derived((q.trim() || text.trim()).replace(/\s+$/, ''));
  const shown = $derived.by(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return list.filter(t => words.every(w => t.text.toLowerCase().includes(w)));
  });
  /** The rows ↑↓ walk: the new-todo row (index 0, when there is text) then the list. */
  const rows = $derived<(Todo | null)[]>([...(fresh ? [null] : []), ...shown]);

  $effect(() => { void q; active = 0; });

  (async () => {
    try {
      const data = await GET(`/api/todos?project_id=${pid}&scope=project&include_done=false`);
      list = data.items;
    } catch (error) { app.fail(error); }
    loaded = true;
  })();

  async function pick(t: Todo | null) {
    if (busy) return;
    if (t && isLinked(t)) { app.say('Already linked to that todo.', 'tan'); return; }
    busy = true;
    try {
      let saved: Todo = t as Todo;
      if (t) {
        for (const l of links) saved = await POST<Todo>(`/api/todos/${t.id}/links`, l);
      } else {
        saved = await POST<Todo>('/api/todos', { text: fresh, project_id: pid, links });
        app.refreshCounts();
      }
      app.closeSheet('link-todo');
      // The Todos tab of this place has a stale row (or is missing one).
      if (app.pid === pid) todos.load();
      then?.(saved);
      const name = firstLine(head(saved), 60) || 'the todo';
      app.say(t ? `Linked to “${name}”.` : `New todo “${name}”, linked.`, 'sage',
        () => app.openItem('todo', { ...saved, project_id: saved.project_id ?? pid }), 'Open');
    } catch (error) { app.fail(error); } finally { busy = false; }
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.max(0, Math.min(rows.length - 1, active + 1)); scroll(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(0, active - 1); scroll(); }
    else if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); if (rows.length) pick(rows[active]); }
  }

  function scroll() {
    requestAnimationFrame(() => document.querySelector('.link-todo-list .is-active')?.scrollIntoView({ block: 'nearest' }));
  }
</script>

<Sheet width={540} top="16vh" class="overflow-hidden">
  <div class="flex items-center gap-3 px-4 h-12 border-b border-line shrink-0">
    <span class="text-ink-3"><Icon name="todo" size={15} /></span>
    <input class="field-bare text-[14px]" placeholder="Link to a todo in {app.placeName(pid)}…" bind:value={q} use:autofocus
           onkeydown={onKey} dir="auto">
  </div>
  <div class="link-todo-list p-2 max-h-[50vh] overflow-y-auto thin-scroll">
    {#each rows as t, i (t ? t.id : 'new')}
      {#if t}
        {@const linked = isLinked(t)}
        <button class="list-item flex! items-start gap-3" class:is-active={i === active} class:opacity-60={linked}
                onmouseenter={() => (active = i)} onclick={() => pick(t)} title={linked ? 'Already linked' : ''}>
          <span class="todo-check w-[15px]! h-[15px]! mt-[2px]" class:is-linked={linked}>
            {#if linked}<Icon name="check" size={9} stroke={3} />{/if}
          </span>
          <span class="min-w-0 flex-1">
            <span class="list-title block truncate" dir={dirOf(head(t))}>{head(t)}</span>
            <span class="list-meta block mt-0.5">
              {[fmtDate(t.created_at), t.links.length ? `${t.links.length} linked` : '', linked ? 'already linked' : ''].filter(Boolean).join(' · ')}
            </span>
          </span>
        </button>
      {:else}
        <button class="list-item flex! items-center gap-3" class:is-active={i === active}
                onmouseenter={() => (active = i)} onclick={() => pick(null)}>
          <span class="w-[15px] grid place-items-center text-accent"><Icon name="plus" size={14} stroke={2.4} /></span>
          <span class="min-w-0 flex-1 truncate text-[13px]">
            <span class="text-ink-3">New todo:</span> <span class="font-semibold text-ink-1" dir={dirOf(fresh)}>{firstLine(fresh, 120) || fresh}</span>
          </span>
        </button>
      {/if}
    {/each}
    {#if loaded && !shown.length}
      <div class="px-3 py-5 text-center text-[12.5px] text-ink-4">
        {q.trim() ? 'No open todo matches.' : `No open todos in ${app.placeName(pid)}.`}
      </div>
    {/if}
  </div>
</Sheet>

<style>
  .is-linked { background: rgb(var(--c-sage)); border-color: rgb(var(--c-sage)); color: rgb(var(--surface-0)); }
</style>
