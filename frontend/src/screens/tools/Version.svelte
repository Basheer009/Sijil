<!-- Whether a newer Sijil is out (3.17), and whether to look once a day. -->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { fmtDate } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';

  const COMMAND = 'winget upgrade Basheer009.Sijil';
  const at = $derived(Number(app.settings.update_checked_at || 0));
  let busy = $state(false);
  async function check() {
    busy = true;
    await app.checkUpdate();
    busy = false;
  }
</script>

{#if app.update.version}
  <div class="panel px-5 py-4 mb-4">
    <div class="text-[14px] font-semibold text-ink-1">{app.update.title || `Sijil ${app.update.version}`}</div>
    {#if app.update.winget}
      <p class="text-[12.5px] text-ink-3 mt-1">You installed Sijil with winget. Quit Sijil, then run this in a terminal:</p>
      <div class="flex items-center gap-2 mt-2.5">
        <code class="mono text-[12px] text-ink-1 px-2.5 py-1.5 rounded-lg bg-surface-0 border border-line">{COMMAND}</code>
        <button class="btn btn-sm" onclick={() => app.copyText(COMMAND)}><Icon name="copy" size={12} />Copy</button>
      </div>
    {:else}
      <p class="text-[12.5px] text-ink-3 mt-1">Download the zip, quit Sijil, and put the new files in place of the old ones. Your notebook stays as it is.</p>
    {/if}
    <a class="btn btn-sm btn-accent mt-3" href={app.update.url} target="_blank" rel="noreferrer"><Icon name="external" size={12} />{app.update.winget ? 'What is in it' : 'Open its page'}</a>
  </div>
{/if}
<div class="panel px-5 py-4 flex flex-col gap-3.5">
  <label class="flex items-start gap-3 cursor-pointer">
    <input type="checkbox" class="mt-[3px] shrink-0" checked={app.settings.update_check === 'on'}
           onchange={e => app.setSetting('update_check', e.currentTarget.checked ? 'on' : 'off')}>
    <span>
      <span class="block text-[13px] text-ink-1">Look once a day</span>
      <span class="block text-[12.5px] text-ink-3 mt-0.5 leading-relaxed">Sijil asks GitHub for the number of the newest version, and the sidebar says when there is one. GitHub sees your IP address, as with any page you open - nothing about you or your notebook.</span>
    </span>
  </label>
  <div class="flex items-center gap-3">
    <button class="btn btn-sm" disabled={busy} onclick={check}><Icon name="refresh" size={13} class={busy ? 'animate-spin' : ''} />Look now</button>
    {#if at}<span class="text-[12px] text-ink-4">Last looked {fmtDate(at)}</span>{/if}
  </div>
</div>
