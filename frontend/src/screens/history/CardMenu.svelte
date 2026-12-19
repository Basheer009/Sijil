<!--
  A card's menu: the same from ⋯ and from a right-click on the card. What the
  card itself does - open whole, what Claude did, Ctrl+click to select - is
  not repeated here.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { history, type Response } from './store.svelte';

  let { r }: { r: Response } = $props();
  // `r` is read from the shell's menu, which closing empties: take it first.
  const run = (fn: (x: Response) => unknown) => { const x = r; app.closeMenu(); fn(x); };
  const target = (x: Response) => ({ response_id: x.id, project_id: x.project_id, label: (x.prompt || '').split('\n')[0].slice(0, 80) });
</script>

<!-- Keyed: Ask AI… opens a shorter menu, which is placed afresh. -->
{#key app.menu!.id}
<Menu anchor={app.menu!.anchor} width={232}>
  {#if app.menu!.id === 'response-ai'}
    <MenuItem icon="chat" label="Ask about this…" keep onclick={() => run(x => app.act('aiAsk', target(x)))} />
    <MenuItem icon="todo" label="Create todos from this…" keep onclick={() => run(x => app.act('aiTodos', target(x)))} />
  {:else}
    <MenuItem icon="copy" label="Copy" keep onclick={() => run(x => app.copyText(x.body))} />
    <MenuItem icon="note" label="Make a note from this" keep onclick={() => run(x => history.noteFrom(x))} />
    <MenuItem icon="todo" label="Make a todo from this" keep onclick={() => run(x => history.todoFrom(x))} />
    {#if app.settings.ai_enabled}<MenuItem icon="chat" label="Ask AI…" onclick={() => app.subMenu('response-ai')} />{/if}
    <div class="menu-sep"></div>
    {#if r.session_id}
      {#if history.session !== r.session_id}
        <MenuItem icon="session" label="Show this session" keep onclick={() => run(x => history.showSession(x.session_id!))} />
      {/if}
      <MenuItem icon="claude" label="Resume it in Claude" keep onclick={() => run(x => app.openClaude({ resume: x.session_id!, pid: x.project_id || 0 }))} />
      <div class="menu-sep"></div>
    {/if}
    <MenuItem icon="tag" label="Tags…" keep onclick={() => run(x => app.openSheet('tagger', { response: x }))} />
    <MenuItem icon="move" label="Move…" title="To another project" disabled={!app.has('move')} keep onclick={() => run(x => app.act('move', x, 'response'))} />
    <MenuItem icon="trash" label="Delete" danger keep onclick={() => run(x => history.remove(x))} />
  {/if}
</Menu>
{/key}
