<!-- Whether a newer Sijil is out (3.17), putting it in (3.21), and whether to
     look once a day. -->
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

  const now = $derived(app.updating);
  const working = $derived(!!now.stage && now.stage !== 'failed');
  const mb = (n = 0) => (n / 1_000_000).toFixed(0);
  const doing = $derived(
    now.stage === 'download' ? `Downloading · ${mb(now.done)}${now.total ? ` of ${mb(now.total)}` : ''} MB`
      : now.stage === 'check' ? 'Checking that it starts on this computer'
      : now.stage === 'closing' ? 'Closing' : 'Asking GitHub for it');
  const part = $derived(now.stage === 'download' && now.total ? Math.round(90 * (now.done || 0) / now.total)
    : now.stage === 'check' ? 94 : now.stage === 'closing' ? 100 : 2);
</script>

{#if app.updateFailed.to}
  <div class="notice mb-4">
    <div>
      <b>Sijil {app.updateFailed.to} did not start here, so {app.version} is back</b>{#if app.updateFailed.kept}. Your notebook could not be put back: this is how the new version left it. As it was before, it is in <code>{app.updateFailed.kept}</code>; that copy stays.{:else}, with your notebook as it was before.{/if}
      {#if app.updateFailed.why}<div class="text-ink-4 mt-1">What happened: {app.updateFailed.why}.</div>{/if}
    </div>
  </div>
{/if}
{#if app.update.version}
  <div class="panel px-5 py-4 mb-4">
    <div class="text-[14px] font-semibold text-ink-1">{app.update.title || `Sijil ${app.update.version}`}</div>
    {#if app.update.winget}
      <p class="text-[12.5px] text-ink-3 mt-1">You installed Sijil with winget. Quit Sijil, then run this in a terminal:</p>
      <div class="flex items-center gap-2 mt-2.5">
        <code class="mono text-[12px] text-ink-1 px-2.5 py-1.5 rounded-lg bg-surface-0 border border-line">{COMMAND}</code>
        <button class="btn btn-sm" onclick={() => app.copyText(COMMAND)}><Icon name="copy" size={12} />Copy</button>
      </div>
    {:else if app.update.cannot}
      <p class="text-[12.5px] text-ink-3 mt-1">{app.update.cannot}</p>
    {:else}
      <p class="text-[12.5px] text-ink-3 mt-1 leading-relaxed">Sijil downloads it, checks it, copies your notebook, then closes and opens again as the new version. If the new one does not start, this one comes back by itself.</p>
    {/if}
    {#if working}
      <div class="mt-3" role="status">
        <div class="update-bar"><span style:width="{part}%"></span></div>
        <div class="text-[12px] text-ink-3 mt-1.5">{doing}</div>
      </div>
    {:else}
      {#if now.error}<p class="text-[12.5px] text-tone-rose mt-2.5">{now.error}</p>{/if}
      <div class="flex items-center gap-2 mt-3">
        {#if !app.update.winget && !app.update.cannot}
          <button class="btn btn-sm btn-accent" onclick={() => app.installUpdate()}><Icon name="download" size={12} />{now.error ? 'Try again' : 'Update now'}</button>
        {/if}
        <a class="btn btn-sm" href={app.update.url} target="_blank" rel="noreferrer"><Icon name="external" size={12} />What is in it</a>
      </div>
    {/if}
  </div>
{/if}
<div class="panel px-5 py-4 flex flex-col gap-3.5">
  <label class="flex items-start gap-3 cursor-pointer">
    <input type="checkbox" class="mt-[3px] shrink-0" checked={app.settings.update_check === 'on'}
           onchange={e => app.setSetting('update_check', e.currentTarget.checked ? 'on' : 'off')}>
    <span>
      <span class="block text-[13px] text-ink-1">Look once a day</span>
      <span class="block text-[12.5px] text-ink-3 mt-0.5 leading-relaxed">Sijil asks GitHub for the number of the newest version, and the sidebar says when there is one. It is never put in by itself. GitHub sees your IP address, as with any page you open - nothing about you or your notebook.</span>
    </span>
  </label>
  <div class="flex items-center gap-3">
    <button class="btn btn-sm" disabled={busy || working} onclick={check}><Icon name="refresh" size={13} class={busy ? 'animate-spin' : ''} />Look now</button>
    {#if at}<span class="text-[12px] text-ink-4">Last looked {fmtDate(at)}</span>{/if}
  </div>
</div>
