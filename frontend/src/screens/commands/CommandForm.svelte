<!--
  New command, or edit one - the same sheet. A command line (run by a shell)
  or a file to run, a title and optional description, and the folder it runs
  in (empty = the place's own folder). Save writes it; the Commands tab shows
  it. Browse uses the server's file/folder dialogs, so the webview never asks
  for a permission.
-->
<script lang="ts">
  import { POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import { shortPath } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { commands, SHELL_LABEL, type Command, type Shell } from './store.svelte';

  let { draft, suggest = false }: { draft: Command; suggest?: boolean } = $props();
  // A copy to edit; nothing is saved until Save. The sheet is re-created on
  // each open, so taking the prop's value once is exactly right.
  // svelte-ignore state_referenced_locally
  let d = $state<Command>({ ...draft });
  let busy = $state(false);

  const KINDS: { key: Command['kind']; label: string; hint: string }[] = [
    { key: 'command', label: 'Command', hint: 'A command line, run by a shell' },
    { key: 'file', label: 'File', hint: 'A .bat, .ps1, .sh or .exe to run' },
  ];
  const SHELLS: Shell[] = ['powershell', 'cmd', 'bash'];
  const valid = $derived(d.body.trim().length > 0);

  async function browseFile() {
    try {
      const { path } = await POST('/api/commands/pick-file', {});
      if (path) { d.body = path; if (!d.title.trim()) d.title = path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || ''; }
    } catch (error) { app.fail(error); }
  }

  async function browseFolder() {
    try {
      const { path } = await POST('/api/pick-folder', {});
      if (path) d.cwd = path;
    } catch (error) { app.fail(error); }
  }

  /* Suggest: AI reads the command and fills in the title and description.
     Nothing is saved until Save, so a poor suggestion costs one Cancel. */
  let suggesting = $state(false);
  async function suggestNames() {
    if (!valid || suggesting) return;
    suggesting = true;
    const got = await commands.describe($state.snapshot(d) as Command);
    suggesting = false;
    if (!got) return;
    if (got.title) d.title = got.title;
    if (got.description) d.description = got.description;
    if (!got.title && !got.description) app.say('AI had no title to offer.', 'tan');
  }
  // Opened from "Title and description by AI…": ask straight away.
  // svelte-ignore state_referenced_locally
  if (suggest && app.settings.ai_enabled) suggestNames();

  /* Its group (3.5): one of the place's, none, or a new one named here. */
  // svelte-ignore state_referenced_locally
  let groupPick = $state(d.group_id ? String(d.group_id) : '');
  let newGroup = $state('');

  async function save() {
    if (!valid || busy) return;
    busy = true;
    d.group_id = groupPick && groupPick !== 'new' ? Number(groupPick) : null;
    const saved = await commands.save($state.snapshot(d) as Command, groupPick === 'new' ? newGroup : '');
    busy = false;
    if (saved) app.closeSheet('command-edit');
  }

  function onKey(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); save(); }
  }
</script>

<Sheet title={d.id ? 'Edit command' : 'New command'} width={600} onclose={() => app.closeSheet('command-edit')}>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="px-6 py-5 flex flex-col gap-4" onkeydown={onKey}>
    <div class="seg self-start" role="group" aria-label="Kind">
      {#each KINDS as k (k.key)}
        <button class:is-on={d.kind === k.key} title={k.hint} onclick={() => (d.kind = k.key)}>{k.label}</button>
      {/each}
    </div>

    <div>
      <div class="flex items-end gap-3 mb-1.5">
        <label class="label mb-0!" for="cmd-title">Title</label>
        <span class="flex-1"></span>
        {#if app.settings.ai_enabled}
          <button class="btn btn-sm btn-ghost" disabled={!valid || suggesting} onclick={suggestNames}
                  title={valid ? 'Let AI read the command and suggest a title and a description' : 'Write the command first'}>
            <Icon name="sparkle" size={13} class={suggesting ? 'animate-pulse' : ''} />{suggesting ? 'Thinking…' : 'Suggest'}
          </button>
        {/if}
      </div>
      <input id="cmd-title" class="field" bind:value={d.title} use:autofocus
             placeholder={d.kind === 'file' ? 'Run the installer' : 'Restart the server'}>
    </div>

    <div>
      <label class="label" for="cmd-desc">Description <span class="text-ink-4 normal-case">— optional</span></label>
      <input id="cmd-desc" class="field" bind:value={d.description} placeholder="What it does, and when to run it">
    </div>

    <div>
      <label class="label" for="cmd-group">Group</label>
      <div class="flex gap-2">
        <select id="cmd-group" class="field w-auto! min-w-[200px]" bind:value={groupPick}>
          <option value="">No group - at the top{commands.tabs.length ? ` of ${commands.tabName(d.tab_id)}` : ''}</option>
          {#each commands.groups as g (g.id)}
            <option value={String(g.id)}>{g.name}{commands.tabs.length ? ` · ${commands.tabName(commands.groupTab(g))}` : ''}</option>
          {/each}
          <option value="new">A new group…</option>
        </select>
        {#if groupPick === 'new'}
          <input class="field" bind:value={newGroup} placeholder="Build, Tests, the server…" use:autofocus>
        {/if}
      </div>
    </div>

    {#if d.kind === 'command'}
      <div>
        <div class="flex items-end gap-3 mb-1.5">
          <label class="label mb-0!" for="cmd-body">Command</label>
          <span class="flex-1"></span>
          <div class="seg" role="group" aria-label="Shell">
            {#each SHELLS as s (s)}
              <button class:is-on={d.shell === s} onclick={() => (d.shell = s)}>{SHELL_LABEL[s]}</button>
            {/each}
          </div>
        </div>
        <textarea id="cmd-body" class="field mono text-[12.5px]!" rows="3" dir="ltr" spellcheck="false"
                  bind:value={d.body} placeholder="python manage.py migrate"></textarea>
      </div>
    {:else}
      <div>
        <label class="label" for="cmd-file">File to run</label>
        <div class="flex gap-2">
          <input id="cmd-file" class="field mono text-[12.5px]!" dir="ltr" spellcheck="false"
                 bind:value={d.body} placeholder="C:\path\to\deploy.bat">
          <button class="btn shrink-0" onclick={browseFile}><Icon name="folderOpen" size={14} />Browse…</button>
        </div>
        <p class="text-[11.5px] text-ink-4 mt-1.5">
          A .ps1, .bat or .sh opens in its shell; an .exe runs; anything else opens in its Windows app.
        </p>
      </div>
    {/if}

    <div>
      <label class="label" for="cmd-cwd">Run in</label>
      <div class="flex gap-2">
        <input id="cmd-cwd" class="field mono text-[12.5px]!" dir="ltr" spellcheck="false"
               bind:value={d.cwd} placeholder={`default: ${d.run_in || commands.defaultCwd}`}>
        <button class="btn shrink-0" onclick={browseFolder}><Icon name="folderOpen" size={14} />Browse…</button>
      </div>
      <p class="text-[11.5px] text-ink-4 mt-1.5">
        {#if d.cwd.trim()}
          Runs in this folder.
        {:else}
          Empty runs it in the place's own folder — <span class="mono">{shortPath(d.run_in || commands.defaultCwd)}</span>.
        {/if}
      </p>
    </div>
  </div>

  <div class="px-6 py-4 border-t border-line flex items-center gap-2 shrink-0">
    <span class="flex-1"></span>
    <button class="btn" onclick={() => app.closeSheet('command-edit')}>Cancel</button>
    <button class="btn btn-accent" disabled={!valid || busy} onclick={save}>{d.id ? 'Save' : 'Add command'}</button>
  </div>
</Sheet>
