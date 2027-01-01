<!--
  The Todos tab: the composer, the open todos (in General, optionally every
  place's, grouped), the done ones folded away, the right-click menu and the
  bar for a selection.
-->
<script lang="ts">
  import { untrack } from 'svelte';
  import { app } from '$lib/app.svelte';
  import Icon from '../../ui/Icon.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import TodoRow from './TodoRow.svelte';
  import { atWork } from './runs';
  import { todos, type Todo } from './store.svelte';

  let moreEl: HTMLTextAreaElement | undefined = $state();
  let titleEl: HTMLInputElement | undefined = $state();
  $effect(() => { todos.titleEl = titleEl || null; });

  const picked = $derived(todos.picked);
  const allDone = $derived(picked.length > 0 && picked.every(t => t.done));

  /* The move sheet patches the todo and closes; whichever place it went to,
     this list is the one that changed. */
  let lastSheet = '';
  $effect(() => {
    const kind = app.sheet?.kind || '';
    if (lastSheet === 'move' && !kind && app.view === 'place' && app.tab === 'todos') untrack(() => todos.load());
    lastSheet = kind;
  });

  /* ── the composer's keys ──────────────────────────────────────────────
     Enter adds. Shift+Enter, Tab or ↓ go to the details; Ctrl+Enter adds
     from there, and Backspace in empty details (or ↑ on its first line)
     comes back up. */
  function onTitleKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); todos.add(); }
    else if ((e.key === 'Enter' && e.shiftKey) || (e.key === 'Tab' && !e.shiftKey) || e.key === 'ArrowDown') {
      e.preventDefault();
      moreEl?.focus();
    } else if (e.key === 'Escape') { e.stopPropagation(); titleEl?.blur(); }
  }

  function onMoreKey(e: KeyboardEvent) {
    const box = e.currentTarget as HTMLTextAreaElement;
    const atStart = box.selectionStart === 0 && box.selectionEnd === 0;
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); todos.add(); }
    else if ((e.key === 'Backspace' && !box.value) || (e.key === 'ArrowUp' && !box.value.slice(0, box.selectionStart).includes('\n'))) {
      e.preventDefault();
      titleEl?.focus();
    } else if (e.key === 'Tab' && e.shiftKey && atStart) { e.preventDefault(); titleEl?.focus(); }
    else if (e.key === 'Escape') { e.stopPropagation(); box.blur(); }
  }

  /** Several lines pasted into the title: the first is the task, the rest
   *  go to the details - what typing them would have done. */
  function onTitlePaste(e: ClipboardEvent) {
    const text = (e.clipboardData?.getData('text/plain') || '').replace(/\r\n?/g, '\n');
    if (!text.includes('\n')) return;
    e.preventDefault();
    const box = e.currentTarget as HTMLInputElement;
    const [first, ...rest] = text.replace(/^\n+/, '').split('\n');
    const start = box.selectionStart ?? box.value.length;
    const end = box.selectionEnd ?? box.value.length;
    todos.draftTitle = box.value.slice(0, start) + first + box.value.slice(end);
    const body = rest.join('\n').replace(/\s+$/, '');
    if (body) todos.draftMore = todos.draftMore ? `${body}\n${todos.draftMore}` : body;
    requestAnimationFrame(() => moreEl?.focus());
  }

  // While Claude works on one of these, its answer is on the way.
  $effect(() => {
    const timer = setInterval(() => { if (app.view === 'place' && app.tab === 'todos') todos.followRuns(); }, 6000);
    return () => clearInterval(timer);
  });

  /** A run's ⋯. The row's own copy of the todo may be newer than the menu's. */
  const runTodo = $derived(app.menu?.id === 'todo-run' ? todos.items.find(t => t.id === (app.menu!.item as Todo).id) : null);

  /** The row that was right-clicked, as the menu's item. */
  const menuTodo = $derived(app.menu?.id === 'todo-row' ? (app.menu.item as Todo) : null);
</script>

<div class="todos-tab flex-1 min-h-0 overflow-y-auto thin-scroll">
  <div class="read-col mx-auto px-8 py-6" class:pb-24={picked.length > 0}>
    <div class="composer px-3 pt-2.5 pb-2 flex items-start gap-3">
      <span class="todo-check border-dashed! mt-[3px]"></span>
      <div class="flex-1 min-w-0 flex flex-col">
        <input bind:this={titleEl} bind:value={todos.draftTitle} dir="auto"
               class="field-bare h-6 text-[13.5px] font-[550]" placeholder="Add a todo…"
               title="Enter adds it · Shift+Enter or Tab for details" onkeydown={onTitleKey} onpaste={onTitlePaste}>
        <textarea bind:this={moreEl} bind:value={todos.draftMore} rows="1" dir="auto"
                  class="field-bare grow resize-none text-[12.5px] leading-[1.6] text-ink-2 mt-0.5"
                  placeholder="Details, if any  ·  Ctrl+Enter adds" onkeydown={onMoreKey}></textarea>
      </div>
      {#if todos.draftText}
        <button class="btn btn-accent btn-sm" onclick={() => todos.add()}>Add</button>
      {/if}
    </div>

    <div class="flex items-center gap-2 mt-5 mb-2 px-1 flex-wrap">
      <span class="text-[12px] font-semibold text-ink-3">{todos.open.length} open</span>
      <span class="flex-1"></span>
      {#if !app.pid}
        <div class="seg" role="group" aria-label="Places">
          <button class:is-on={!todos.all} onclick={() => todos.setAll(false)}>General only</button>
          <button class:is-on={todos.all} onclick={() => todos.setAll(true)}>All projects</button>
        </div>
      {/if}
    </div>

    {#each todos.groups as grp (grp.key)}
      <div class="mb-4">
        {#if grp.name}
          <div class="flex items-center gap-2 px-3 pt-3 pb-1 text-[11.5px] font-semibold text-ink-3" style="--c: var(--c-{grp.color})">
            <span class="dot"></span><span>{grp.name}</span>
          </div>
        {/if}
        {#each grp.items as t (t.id)}
          <TodoRow {t} />
        {/each}
      </div>
    {/each}

    {#if !todos.loading && !todos.open.length}
      <div class="empty py-12!">
        <div class="badge"><Icon name="todo" size={24} /></div>
        <div class="text-[15px] font-semibold text-ink-1">{app.searching ? 'No todo matches' : 'Nothing to do'}</div>
        {#if !app.searching}
          <div class="text-[12.5px] max-w-sm leading-relaxed">Link a note to a todo for the details — when the todo is done, its notes are archived with it.</div>
        {/if}
      </div>
    {/if}

    {#if todos.done.length}
      <div class="mt-6">
        <div class="flex items-center gap-2 px-1">
          <button class="flex items-center gap-1.5 text-[12px] font-semibold text-ink-3 hover:text-ink-1" onclick={() => (todos.showDone = !todos.showDone)}>
            <Icon name={todos.showDone ? 'chevronDown' : 'chevronRight'} size={13} stroke={2.2} />
            <span>Done · {todos.done.length}</span>
          </button>
          <span class="flex-1"></span>
          {#if todos.showDone}
            <button class="btn btn-ghost btn-sm" onclick={() => todos.clearDone()}>Clear done</button>
          {/if}
        </div>
        {#if todos.showDone}
          <div class="mt-1">
            {#each todos.done as t (t.id)}
              <TodoRow {t} />
            {/each}
          </div>
        {/if}
      </div>
    {/if}
  </div>
</div>

<!-- the selection -->
{#if picked.length}
  <div class="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 toast px-3 py-2 flex items-center gap-2 pop">
    <span class="text-[12.5px] font-semibold px-1">{picked.length} selected</span>
    <span class="w-px h-4 bg-line-2"></span>
    <button class="btn btn-sm" onclick={() => todos.markPicked()}>
      <Icon name={allDone ? 'undo' : 'check'} size={13} />{allDone ? 'Reopen' : 'Done'}
    </button>
    <button class="btn btn-sm" onclick={() => todos.toNote(picked)} title="A new note listing them; the todos stay">
      <Icon name="copy" size={13} />Copy into a note
    </button>
    <button class="btn btn-sm" onclick={() => todos.toNote(picked, true)} title="A new note listing them, and the todos removed">
      <Icon name="note" size={13} />Convert into a note
    </button>
    <button class="btn btn-sm btn-danger" onclick={() => todos.deletePicked()}><Icon name="trash" size={13} />Delete</button>
    <button class="icon-btn icon-btn-sm" onclick={() => todos.clearSelection()} title="Clear  (Esc)"><Icon name="x" size={13} /></button>
  </div>
{/if}

{#if runTodo?.run && app.menu}
  {@const t = runTodo}
  {@const run = runTodo.run}
  <Menu anchor={app.menu.anchor} width={232}>
    {#if run.said}
      <MenuItem icon="note" label="Keep as a note" onclick={() => todos.runToNote(t)} />
      <MenuItem icon="copy" label="Copy the answer" onclick={() => app.copyText(run.said, 'Answer copied.')} />
    {/if}
    {#if (run.job_id || run.session_id) && (atWork(run) || t.done)}<MenuItem icon="claude" label="Open in Claude" onclick={() => todos.openRun(t)} />{/if}
    {#if run.worktree}<MenuItem icon="folder" label="Open its folder" onclick={() => app.reveal(run.worktree)} />{/if}
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Throw away…" danger onclick={() => todos.dropRun(t)} />
  </Menu>
{/if}

{#if menuTodo && app.menu}
  {@const t = menuTodo}
  <Menu anchor={app.menu.anchor} width={232}>
    <MenuItem icon={t.done ? 'undo' : 'check'} label={t.done ? 'Reopen' : 'Mark done'} onclick={() => todos.toggle(t)} />
    {#if !t.done}
      <!-- A done todo's notes are archived with it: nothing to add to. -->
      <MenuItem icon="edit" label="Edit" onclick={() => todos.startEdit(t)} />
      <MenuItem icon="alarm" label={t.remind_at ? 'Change the reminder…' : 'Remind me…'} onclick={() => app.openSheet('todo-remind', { todo: t })} />
      <MenuItem icon="link" label="Link a note…" onclick={() => app.openSheet('todo-link-note', { todo: t })} />
      {#if app.claudeCode && t.project_id && !atWork(t.run)}
        <MenuItem icon="claude" label={t.run ? 'Give to Claude again…' : 'Give to Claude…'} onclick={() => app.openSheet('todo-give', { todo: t })} />
      {/if}
    {/if}
    <MenuItem icon="copy" label="Copy" onclick={() => todos.copy(t)} />
    {#if app.settings.ai_enabled}
      <MenuItem icon="chat" label="Ask AI about it…" onclick={() => app.act('aiAsk', { kind: 'todo', text: t.text, label: t.text.split('\n')[0].slice(0, 80), project_id: t.project_id })} />
    {/if}
    <MenuItem icon="move" label="Move to project…" onclick={() => todos.move(t)} />
    <div class="menu-sep"></div>
    <MenuItem icon="trash" label="Delete" danger onclick={() => todos.remove(t)} />
  </Menu>
{/if}
