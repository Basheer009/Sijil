<!--
  Claude Code's own settings, as sections of Settings (3.16; a sheet of their
  own in 3.15): the form /config, /mcp, /plugin and /skills never were.
  Everywhere writes the user's files; This project writes the project's own
  `settings.local.json`, which git leaves alone.
-->
<script lang="ts">
  import { untrack } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { POST } from '$lib/api';
  import Icon from '../../ui/Icon.svelte';
  import SettingRows from './SettingRows.svelte';
  import Servers from './Servers.svelte';
  import Plugins from './Plugins.svelte';
  import Skills from './Skills.svelte';
  import { conf, type Section } from './store.svelte';

  let { section, place }: { section: Section; place: boolean } = $props();

  // The folders of the project on screen that are there. Most have one; with
  // several, each has settings of its own and the user says which.
  const folders = $derived(app.overview.workspaces.filter(w => w.exists));
  let chosen = $state('');
  const folder = $derived(!place ? '' : (folders.find(w => w.cwd === chosen) || folders[0])?.cwd || '');
  const nowhere = $derived(place && !folder);

  $effect(() => {
    const at = folder;
    if (!nowhere) untrack(() => conf.show(at));
  });

  // What is on screen follows the files: at once when the window comes back
  // from a terminal, and every few seconds while it stays in front.
  $effect(() => {
    const look = () => { conf.follow(); };
    const timer = setInterval(look, 5000);
    window.addEventListener('focus', look);
    return () => { clearInterval(timer); window.removeEventListener('focus', look); };
  });

  const v = $derived(conf.view);
  // The answer for another folder is never drawn as this one's.
  const ready = $derived(!!v && v.folder === conf.folder && conf.folder === folder);

  function openFile(file: string) {
    POST('/api/claude/config/open', { folder: conf.folder, file }).catch(e => app.fail(e));
  }
  const FILE: Record<string, string> = { user: 'Yours, for every project', project: 'Shared with the project, in git', local: "This project's own" };
</script>

{#if nowhere}
  <p class="text-[12.5px] text-ink-3">No folder of this project is on this computer, so Claude Code has no settings of its own for it.</p>
{:else}
  {#if place && folders.length > 1}
    <label class="flex items-center gap-2 mb-4 text-[12.5px] text-ink-3">
      <Icon name="folder" size={14} />
      <select class="field w-auto! max-w-[460px] min-h-[30px]! h-[30px]! py-0! text-[12.5px]!" aria-label="Which of its folders"
              value={folder} onchange={e => (chosen = e.currentTarget.value)}>
        {#each folders as w (w.cwd)}<option value={w.cwd}>{w.cwd}</option>{/each}
      </select>
    </label>
  {/if}
  {#if v && ready}
    {#each v.broken as b (b.path)}
      <div class="warn"><Icon name="important" size={14} class="mt-[2px] shrink-0" />
        <div class="min-w-0"><b class="mono text-[12px] break-all">{b.path}</b><br>{b.error}{b.file === v.writes ? ' Until it is fixed, nothing here can be changed.' : ''}</div>
      </div>
    {/each}
    {#if section === 'settings'}
      <SettingRows />
      <div class="label mt-6">The files</div>
      <div class="panel px-4 py-2.5 flex flex-col gap-1.5 text-[12px]">
        {#each v.files as f (f.file)}
          <div class="flex items-center gap-3">
            <span class="text-ink-2 shrink-0 w-[190px]">{FILE[f.file]}</span>
            <span class="mono text-[11.5px] text-ink-4 truncate flex-1" title={f.path}>{f.path}</span>
            <button class="btn btn-sm" disabled={!f.exists} title={f.exists ? '' : 'Not there: nothing is set in it'} onclick={() => openFile(f.file)}>Open</button>
          </div>
        {/each}
      </div>
    {:else if section === 'mcp'}<Servers />
    {:else if section === 'plugins'}<Plugins />
    {:else}<Skills />{/if}
  {:else}
    <div class="skeleton h-[180px]"></div>
  {/if}
{/if}

<style>
  .warn {
    display: flex; gap: 10px; margin-bottom: 16px; padding: 10px 12px; border-radius: 11px;
    font-size: 12.5px; line-height: 1.5; color: rgb(var(--text-2));
    background: rgb(var(--c-rose) / .08); border: 1px solid rgb(var(--c-rose) / .35);
  }
</style>
