<!--
  A command worth running again: its menu, from ⋯ and from a right-click
  (3.7). Hiding adds an entry to the hidden_commands setting - this command,
  or every command that starts the same way - with an Undo.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import { history, explainCommand, saveCommand, withFolder, type Reusable } from './store.svelte';

  let { c }: { c: Reusable } = $props();
  // `c` is read from the shell's menu, which closing empties: take it first.
  const run = (fn: (x: Reusable) => unknown) => { const x = c; app.closeMenu(); fn(x); };

  const words = $derived(c.key.split(' '));
  // Read from `x`, never `words`: by the time a handler runs, the menu - and
  // with it `c` - is gone.
  const lead = (x: Reusable, n: number) => x.key.split(' ').slice(0, n).join(' ');
  const ask = (x: Reusable) => explainCommand(x, x.project_id, '');
</script>

<Menu anchor={app.menu!.anchor} width={262}>
  <MenuItem icon="copy" label="Copy" keep onclick={() => run(x => app.copyText(x.body))} />
  {#if c.cwd}
    <MenuItem icon="folderOpen" label="Copy with its folder" keep onclick={() => run(x => app.copyText(withFolder(x)))} />
  {/if}
  <MenuItem icon="sparkle" label="Explain what this does" keep onclick={() => run(x => explainCommand(x, x.project_id))} />
  <MenuItem icon="chat" label="Ask AI about it…" keep onclick={() => run(ask)} />
  {#if app.has('saveCommand') && c.project_id}
    <MenuItem icon="terminal" label="Save to Commands" keep onclick={() => run(x => saveCommand(x, x.project_id))} />
  {/if}
  <div class="menu-sep"></div>
  <MenuItem icon="responses" label="Open the turn it last ran in" keep onclick={() => run(x => history.openPeek(x.response_id))} />
  {#if c.session_id && !history.session}
    <MenuItem icon="session" label="This session's commands only" keep onclick={() => run(x => history.showSession(x.session_id))} />
  {/if}
  <div class="menu-sep"></div>
  <div class="px-2 pt-1 pb-1 label mb-0!">Never show</div>
  <MenuItem icon="eyeOff" label="This command" keep onclick={() => run(x => history.hideCommands(x.key))} />
  {#if words.length > 2}
    <MenuItem icon="eyeOff" label="Every {words.slice(0, 2).join(' ')} …" keep onclick={() => run(x => history.hideCommands(lead(x, 2)))} />
  {/if}
  {#if words.length > 1}
    <MenuItem icon="eyeOff" label="Every {words[0]} command" keep onclick={() => run(x => history.hideCommands(lead(x, 1)))} />
  {/if}
</Menu>
