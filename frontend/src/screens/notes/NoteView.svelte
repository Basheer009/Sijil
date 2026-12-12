<!--
  One note: its bar, its header (title, folder, links), and either the editor
  or - a Markdown note being read - the rendered text.

  The editor is mounted once and stays: hidden while a Markdown note is read,
  so every note keeps its undo history and cursor for the session.
-->
<script lang="ts">
  import type { EditorView } from '@codemirror/view';
  import { app } from '$lib/app.svelte';
  import { dirOf, fmtNum } from '$lib/format';
  import { pastedImage } from '$lib/text';
  import Icon from '../../ui/Icon.svelte';
  import Editor from '../../editor/Editor.svelte';
  import FindBar from '../../editor/FindBar.svelte';
  import { notes, editorFocus } from './store.svelte';
  import { noteUI } from './ui.svelte';
  import { TOOLS, DEFAULT_TOOLBAR } from './tools';

  let editor = $state<Editor>();
  $effect(() => { noteUI.editor = editor ?? null; });

  const n = $derived(notes.current);
  const editing = $derived(notes.editing);
  const onBar = $derived(new Set<string>(app.settings.note_toolbar || DEFAULT_TOOLBAR));
  const barTools = $derived(TOOLS.filter(t => onBar.has(t.key) && (!t.editOnly || editing)));
  const fullWidth = $derived(!!app.setting('note_full_width'));
  const lineNumbers = $derived(!!app.setting('note_line_numbers'));

  // "Put the cursor in the editor" - once the editor is showing.
  let lastFocus = 0;
  $effect(() => {
    const ask = editorFocus.pending;
    if (ask !== lastFocus && editing) { lastFocus = ask; noteUI.focusEditor(); }
  });

  // The find bar counts again when the text under it moves.
  function onchange(text: string) {
    notes.edited(text);
    if (noteUI.find.open) noteUI.find.refresh();
  }

  /** A picture pasted into a note goes to Media, and the note gets the line
   *  that shows it. Only Markdown shows pictures, so a text note becomes
   *  Markdown on the way - and says so. */
  function onpaste(e: ClipboardEvent, _view: EditorView): boolean {
    const image = pastedImage(e);
    if (!image || e.clipboardData?.getData('text/plain')?.trim()) return false;
    e.preventDefault();
    const note = notes.current;
    (async () => {
      const made = await app.act('uploadImages', [image], { pid: note?.project_id || 0 });
      const m = Array.isArray(made) ? made[0] : null;
      if (!m || notes.current?.id !== note?.id) return;
      editor?.replaceSelection(`![${m.title || 'image'}](media:${m.id})`);
      if (notes.current?.plain) await notes.setFormat(true);
      else app.say('Image added to Media and shown here.', 'sage');
      notes.mode = 'edit';
    })();
    return true;
  }

  function onReadDblClick() {
    // Off, a double-click selects a word - as it does anywhere else.
    if (app.setting('note_dblclick_edit')) noteUI.edit();
  }

  const savingLabel = $derived(({ editing: 'Editing…', saving: 'Saving…', saved: 'Saved' } as Record<string, string>)[notes.saving] || '');
</script>

<div class="flex-1 min-w-0 flex flex-col min-h-0 bg-surface-1">
  {#if n}
    <!-- the bar -->
    <div class="h-11 px-3 flex items-center gap-1 border-b border-line shrink-0">
      {#if !n.plain}
        <div class="seg p-[2px]! mr-1">
          <button class:is-on={!editing} onclick={() => noteUI.read()} title="Read it rendered  (Esc)"><Icon name="eye" size={13} />Read</button>
          <button class:is-on={editing} onclick={() => noteUI.edit()} title="Edit  (E)"><Icon name="edit" size={13} />Edit</button>
        </div>
      {/if}
      <span class="text-[11px] text-ink-4 mx-1 whitespace-nowrap w-[78px]">{savingLabel}</span>
      <span class="flex-1"></span>
      {#each barTools as t, i (t.key)}
        {#if t.key === 'format'}
          <button class="icon-btn px-1.5! w-auto! text-[11px] font-semibold" class:is-on={!n.plain} onclick={() => noteUI.run('format')}
                  title={n.plain ? 'Text - shown as typed. Click for Markdown.' : 'Markdown - reads rendered. Click for text.'}>{n.plain ? 'TXT' : 'MD'}</button>
        {:else}
          <button class="icon-btn {t.key === 'delete' ? 'hover:text-tone-rose!' : ''}" class:flag-pinned={t.key === 'pin'} class:is-on={noteUI.on(t.key)}
                  onclick={() => noteUI.run(t.key)}
                  title={t.key === 'archive' && n.archived ? 'Restore from archive' : t.key === 'wrap' ? `Word wrap is ${app.setting('note_wrap') ? 'on' : 'off'}  (Alt+Z)` : t.label}>
            <Icon name={t.icon} size={15} stroke={t.key === 'pin' && n.pinned ? 2.4 : 1.8} />
          </button>
        {/if}
        <!-- The editor's own tools, then a rule, then the note's. -->
        {#if t.editOnly && barTools[i + 1] && !barTools[i + 1].editOnly}
          <span class="w-px h-4 bg-line mx-1"></span>
        {/if}
      {/each}
      <button class="icon-btn" data-menu onclick={e => app.openMenu('note', e, n)} title="More"><Icon name="more" size={16} /></button>
    </div>

    <!-- the header: title (or its file), folder, links -->
    <div class="shrink-0 px-6 pt-4 pb-3" class:border-b={editing} class:border-line={editing} class:hidden={!editing}>
      <div class={fullWidth ? 'w-full' : 'read-col mx-auto'}>
        {@render head(true)}
      </div>
    </div>

    <FindBar find={noteUI.find} lines={noteUI.status.lines} ongoto={line => editor?.gotoLine(line)} />

    <!-- the editor: a text note always, a Markdown one while it is edited -->
    <Editor bind:this={editor} docKey={n.id} text={notes.draft} {onchange} {onpaste}
            wrap={!!app.setting('note_wrap')} {lineNumbers} complete={!!app.setting('note_complete')} fontSize={app.setting('scratch_font_size') || 13}
            lang={n.plain ? 'text' : 'markdown'} placeholder={n.plain ? 'Write, or paste a log…' : 'Write in Markdown…'}
            onstatus={s => (noteUI.status = s)} onblur={() => notes.flush()}
            class="flex-1 min-h-0 is-prose margins-{app.setting('note_margins') || 'comfortable'} {fullWidth ? '' : 'is-column'} {lineNumbers ? 'has-gutter' : ''} {editing ? '' : 'hidden!'}" />

    {#if editing}
      <div class="statusbar">
        <button onclick={() => noteUI.find.showGoto()} title="Go to line  (Ctrl+G)">Ln {fmtNum(noteUI.status.line)}, Col {noteUI.status.col}</button>
        {#if noteUI.status.sel}<span>{fmtNum(noteUI.status.sel)} selected</span>{/if}
        <span>{fmtNum(noteUI.status.lines)} lines</span>
        <span class="flex-1"></span>
        <button onclick={() => noteUI.run('format')} title={n.plain ? 'Make it Markdown: it reads rendered, E edits it' : 'Make it text: always edited, shown as typed'}>{n.plain ? 'Text' : 'Markdown'}</button>
        <button onclick={() => app.toggleHere('note_wrap')} title="Alt+Z">{app.setting('note_wrap') ? 'Wrap' : 'No wrap'}</button>
        <span class="flex items-center gap-0.5">
          <button onclick={() => noteUI.zoom(-1)} title="Smaller  (Ctrl+-)">−</button>
          <button onclick={() => noteUI.zoom(0)} title="Reset  (Ctrl+0)">{app.setting('scratch_font_size') || 13}px</button>
          <button onclick={() => noteUI.zoom(1)} title="Larger  (Ctrl+=)">+</button>
        </span>
      </div>
    {:else}
      <!-- Read: a Markdown note, rendered -->
      <div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
        <div class="read-col mx-auto px-10 pt-8 pb-24">
          {@render head(false)}
          <div data-note-id={n.id} data-pid={n.project_id || 0} role="presentation" ondblclick={onReadDblClick}>
            <div class="prose text-[14px]!">{@html notes.html({ ...n, body: notes.draft })}</div>
            {#if !notes.draft.trim()}
              <button class="text-[13px] text-ink-4 hover:text-ink-2" onclick={() => noteUI.edit()}>Empty — press <kbd>E</kbd> or click to write.</button>
            {/if}
          </div>
        </div>
      </div>
    {/if}
  {:else}
    <div class="empty flex-1">
      <div class="badge"><Icon name="note" size={24} /></div>
      <div class="text-[15px] font-semibold text-ink-1">Pick a note, or start one</div>
      <div class="text-[12.5px]">Press <kbd>N</kbd> for a new note, or <b>Paste</b> for one from the clipboard.</div>
    </div>
  {/if}
</div>

{#snippet head(edit: boolean)}
  {#if n}
    {#if edit}
      <input class="doc-title text-[19px]!" placeholder="Title (optional)" bind:value={n.title} dir={dirOf(n.title)}
             oninput={() => notes.queue()}
             onkeydown={e => { if (e.key === 'Enter' || (e.key === 'Tab' && !e.shiftKey)) { e.preventDefault(); noteUI.focusEditor(); } }}>
    {:else if n.title}
      <h1 class="doc-title" dir={dirOf(n.title)} ondblclick={onReadDblClick}>{n.title}</h1>
    {/if}
    <div class="note-meta {edit ? 'mt-1.5' : 'mt-2 mb-5'}">
      <div class="relative inline-flex items-center gap-1">
        <Icon name="folder" size={12} />
        <select class="bg-transparent outline-none cursor-pointer hover:text-ink-2" value={n.folder_id ?? 0}
                onchange={e => notes.moveToFolder(n, Number(e.currentTarget.value))} title="Its folder">
          {#each app.overview.folders as f (f.id)}<option value={f.id}>{f.name}</option>{/each}
        </select>
      </div>
      <span>·</span>
      <span>{notes.meta(n)}</span>
      <!-- 3.13: Claude Code sessions name a note by its number (note:12). -->
      <button class="item-num hover:text-ink-2" title="note:{n.id} - the number a Claude Code session calls it by. Click to copy."
              onclick={() => app.copyText(`note:${n.id}`, `Copied note:${n.id}.`)}>#{n.id}</button>
      {#if n.source_response_id}
        <button class="link-chip h-5! text-[11px]!" onclick={() => app.act('peekResponse', n.source_response_id)}>
          <Icon name="responses" size={11} /> from a response
        </button>
      {/if}
      {#each n.todos || [] as t (t.id)}
        <button class="link-chip h-5! text-[11px]!" class:is-archived={!!t.done} onclick={() => app.openItem('todo', { id: t.id, project_id: n.project_id, done: t.done })}>
          <Icon name="todo" size={11} /><span class="truncate">{t.text.split('\n')[0]}</span>
        </button>
      {/each}
      {#each n.tags || [] as t (t)}<span class="chip chip-quiet">#{t}</span>{/each}
      {#if n.archived}<span class="chip" style="--c: var(--c-amber)">archived</span>{/if}
      {#if app.setting('show_related') && !n.archived}
        <button class="link-chip h-5! text-[11px]!" data-menu onclick={e => noteUI.showRelated(e, n.id)}
                title="What else in the notebook is about the same thing">
          <Icon name="sparkle" size={11} /> related
        </button>
      {/if}
    </div>
  {/if}
{/snippet}
