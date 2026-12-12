<!--
  One saved command: its title and description, the command (or the file) in
  mono, the folder it runs in dimmed, a Run button, a hover toolbar and a
  right-click menu. Dragged by its handle to reorder.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { shortPath } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { commands, SHELL_LABEL, type Command } from './store.svelte';

  let { c }: { c: Command } = $props();

  const kindLabel = $derived(c.kind === 'file' ? 'File' : SHELL_LABEL[c.shell]);
  const title = $derived(c.title || (c.kind === 'file' ? 'Untitled file' : 'Untitled command'));

  function onContext(e: MouseEvent) {
    if ((e.target as HTMLElement).closest('input, textarea')) return;
    app.openContextMenu('command-row', e, c);
  }

  /* Drag to reorder, and between groups: the row carries its id, the drop
     reads it - on another row (that place, that group) or on a group's
     heading (Commands.svelte). A plain HTML5 drag, enabled only by the
     handle so text stays selectable. */
  let dragging = $state(false);
  let over = $state(false);
  function onDragStart(e: DragEvent) {
    e.dataTransfer?.setData('text/sijil-command', String(c.id));
    if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move';
    dragging = true;
  }
  function onDrop(e: DragEvent) {
    e.preventDefault();
    over = false;
    const id = Number(e.dataTransfer?.getData('text/sijil-command'));
    if (id && id !== c.id) commands.moveTo(id, c);
    dragging = false;
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="command-row" class:is-dragging={dragging} class:is-drop={over} id="command-{c.id}"
     oncontextmenu={onContext} role="listitem"
     ondragover={e => { if (e.dataTransfer?.types.includes('text/sijil-command')) { e.preventDefault(); over = true; } }}
     ondragleave={() => (over = false)} ondrop={onDrop}>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <span class="cmd-grip" draggable="true" title="Drag to reorder"
        ondragstart={onDragStart} ondragend={() => (dragging = false)}>
    <Icon name="more" size={14} />
  </span>

  <div class="flex-1 min-w-0">
    <div class="flex items-center gap-2">
      <span class="list-title truncate">{title}</span>
      <span class="chip chip-quiet shrink-0">{kindLabel}</span>
      {#if c.problem}<span class="chip shrink-0" style="--c: var(--c-amber)" title={c.problem}><Icon name="important" size={11} />Check it</span>{/if}
    </div>
    {#if c.description}<div class="list-snippet mt-0.5 line-clamp-2">{c.description}</div>{/if}
    <div class="cmd-line mono mt-1.5" dir="ltr">{c.kind === 'file' ? c.path || c.body : c.body}</div>
    <div class="list-meta mt-1 flex items-center gap-1.5">
      <Icon name="folderOpen" size={12} />
      <span class="truncate" title={c.run_in}>Run in {shortPath(c.run_in)}</span>
      {#if !c.cwd}<span class="text-ink-4">· default</span>{/if}
    </div>
  </div>

  <div class="cmd-actions flex items-center gap-0.5 shrink-0">
    <button class="icon-btn icon-btn-sm" onclick={() => commands.copy(c)} title="Copy the command"><Icon name="copy" size={14} /></button>
    <button class="icon-btn icon-btn-sm" onclick={() => commands.openFolder(c)} title="Open the folder"><Icon name="folderOpen" size={14} /></button>
    <button class="icon-btn icon-btn-sm" onclick={() => commands.edit(c)} title="Edit"><Icon name="edit" size={14} /></button>
    {#if app.settings.ai_enabled}
      <button class="icon-btn icon-btn-sm" onclick={() => commands.ask(c)} title="Ask AI about it"><Icon name="chat" size={14} /></button>
    {/if}
    <button class="icon-btn icon-btn-sm" data-menu onclick={e => app.openMenu('command-row', e, c)} title="More"><Icon name="more" size={14} /></button>
  </div>
  <button class="btn btn-sm btn-accent shrink-0 ml-1" onclick={() => commands.run(c)} title="Open a terminal here and run it">
    <Icon name={c.kind === 'file' ? 'play' : 'terminal'} size={13} />Run
  </button>
</div>
