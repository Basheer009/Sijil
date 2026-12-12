<!--
  A card's menu: the same from ⋯ and from a right-click on the card. Every
  action on a response is here, so a card with its hover bar out of reach
  (the keyboard, a narrow window) loses nothing.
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

<Menu anchor={app.menu!.anchor} width={232}>
  <MenuItem icon="copy" label="Copy" keep onclick={() => run(x => app.copyText(x.body))} />
  <MenuItem icon="note" label="Make a note from this" keep onclick={() => run(x => history.noteFrom(x))} />
  <MenuItem icon="todo" label="Make a todo from this" keep onclick={() => run(x => history.todoFrom(x))} />
  <MenuItem icon="link" label="Link to a todo…" disabled={!app.has('linkTodo')} keep onclick={() => run(x => history.linkTodo(x))} />
  {#if app.settings.ai_enabled}
    <div class="menu-sep"></div>
    <div class="px-2 pt-1 pb-1 label mb-0!">Ask AI</div>
    <MenuItem icon="chat" label="Ask about this…" keep onclick={() => run(x => app.act('aiAsk', target(x)))} />
    <MenuItem icon="sparkle" label="Create todos from this…" keep onclick={() => run(x => app.act('aiTodos', target(x)))} />
    <MenuItem icon="link" label="Link to related todos…" keep onclick={() => run(x => app.act('aiLinkTodos', target(x)))} />
    <MenuItem icon="sparkle" label="Related, read by AI…" keep onclick={() => run(x => app.act('aiRelated', target(x)))} />
  {/if}
  <div class="menu-sep"></div>
  <MenuItem icon="tag" label="Tags…" keep onclick={() => run(x => app.openSheet('tagger', { response: x }))} />
  <MenuItem icon="move" label="Move to project…" disabled={!app.has('move')} keep onclick={() => run(x => app.act('move', x, 'response'))} />
  <MenuItem icon={history.selected.has(r.id) ? 'selected' : 'select'} label={history.selected.has(r.id) ? 'Unselect' : 'Select'}
            keep onclick={() => run(x => history.toggleSelect(x.id))} />
  <MenuItem icon="expand" label="Open" keep onclick={() => run(x => history.openPeek(x.id))} />
  {#if r.session_id && history.session !== r.session_id}
    <MenuItem icon="session" label="Show this session" keep onclick={() => run(x => history.showSession(x.session_id!))} />
  {/if}
  {#if r.session_id}
    <MenuItem icon="claude" label="Resume this session in Claude" keep onclick={() => run(x => app.openClaude({ resume: x.session_id!, pid: x.project_id || 0 }))} />
  {/if}
  {#if history.hasSteps(r)}
    <MenuItem icon="terminal" label={history.stepsOpen.has(r.id) ? 'Hide what Claude did' : 'What Claude did'}
              keep onclick={() => run(x => history.toggleSteps(x))} />
  {/if}
  <div class="menu-sep"></div>
  <MenuItem icon="trash" label="Delete response" danger keep onclick={() => run(x => history.remove(x))} />
</Menu>
