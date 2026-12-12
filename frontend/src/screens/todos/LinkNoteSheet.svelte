<!--
  Link an existing note to a todo. The todo's own place first; typing
  searches every note, since the details may well have been written
  somewhere else.
-->
<script lang="ts">
  import { GET } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import { dirOf, fmtDate } from '$lib/format';
  import { firstLine } from '$lib/text';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { todos, type Todo } from './store.svelte';

  let { todo }: { todo: Todo } = $props();

  let q = $state('');
  let items = $state<any[]>([]);
  let active = $state(0);
  let loaded = $state(false);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let seq = 0;

  const label = (n: any) => n.title || firstLine(n.body, 80) || 'Untitled';

  async function search() {
    const mine = ++seq;
    const params = new URLSearchParams({ project_id: String(todo.project_id || 0) });
    if (q.trim()) { params.set('q', q); params.set('everywhere', 'true'); }
    try {
      const data = await GET(`/api/notes?${params}`);
      if (mine !== seq) return;
      const linked = new Set(todo.links.filter(l => l.kind === 'note').map(l => l.id));
      items = data.items.filter((n: any) => !linked.has(n.id)).slice(0, 40);
    } catch { if (mine === seq) items = []; }
    active = 0;
    loaded = true;
  }
  search();

  function onInput() {
    clearTimeout(timer);
    timer = setTimeout(search, 200);
  }

  async function pick(n: any) {
    if (!n) return;
    // Read before closing: a closed sheet's props are gone.
    const t = todo;
    app.closeSheet('todo-link-note');
    await todos.linkNote(t, n.id);
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.max(0, Math.min(items.length - 1, active + 1)); scroll(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(0, active - 1); scroll(); }
    else if (e.key === 'Enter') { e.preventDefault(); pick(items[active]); }
  }

  function scroll() {
    requestAnimationFrame(() => document.querySelector('.todo-pick-list .is-active')?.scrollIntoView({ block: 'nearest' }));
  }
</script>

<Sheet width={520} top="16vh" class="overflow-hidden">
  <div class="flex items-center gap-3 px-4 h-12 border-b border-line shrink-0">
    <span class="text-ink-3"><Icon name="link" size={15} /></span>
    <input class="field-bare text-[14px]" placeholder="Find a note to link…" bind:value={q} use:autofocus
           oninput={onInput} onkeydown={onKey}>
  </div>
  <div class="todo-pick-list p-2 max-h-[46vh] overflow-y-auto thin-scroll">
    {#each items as n, i (n.id)}
      <button class="list-item" class:is-active={i === active} onmouseenter={() => (active = i)} onclick={() => pick(n)}>
        <div class="list-title truncate" class:is-untitled={!label(n)} dir={dirOf(label(n))}>{label(n)}</div>
        <div class="list-meta mt-0.5">
          {[n.project_name || 'General', n.folder_name, fmtDate(n.updated_at)].filter(Boolean).join(' · ')}
        </div>
      </button>
    {/each}
    {#if loaded && !items.length}
      <div class="px-3 py-6 text-center text-[12.5px] text-ink-4">No notes found.</div>
    {/if}
  </div>
</Sheet>
