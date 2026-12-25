<!--
  A project's Claude folders: the ones that feed it, and - to add one - all of
  them. Every folder at once is Tools › Claude projects (3.19).
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import Folders from './Folders.svelte';

  let scope = $state<'all' | 'project'>('project');
</script>

<Sheet width={900} class="h-[80vh]">
  <div class="px-6 pt-5 pb-4 border-b border-line shrink-0">
    <div class="flex items-center gap-3">
      <h2 class="font-display text-[17px] font-bold truncate">Claude folders · {app.project?.name || ''}</h2>
      <div class="seg p-[2px]!">
        <button class:is-on={scope === 'project'} onclick={() => (scope = 'project')}>This project</button>
        <button class:is-on={scope === 'all'} onclick={() => (scope = 'all')}>All folders</button>
      </div>
      <span class="flex-1"></span>
      <button class="icon-btn" title="Close  (Esc)" onclick={() => app.closeSheet('sessions')}><Icon name="x" size={16} /></button>
    </div>
    <p class="text-[12.5px] text-ink-3 mt-1.5 leading-relaxed">
      The Claude Code folders whose sessions are filed into this project. To feed it from another folder, find that
      folder under <b>All folders</b> and pick this project beside it.
    </p>
  </div>
  <div class="flex-1 min-h-0 overflow-y-auto thin-scroll"><Folders {scope} onall={() => (scope = 'all')} /></div>
</Sheet>
