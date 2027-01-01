<!--
  What's new: on the first launch of a new version, and from Settings or the
  search box. Opened by hand it shows every
  release; on launch the unseen ones are marked New, with the one-time
  welcome of a converted v1 notebook and the Old notes move above them.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { fmtNum } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  // What the launch handed out, read once: the bootstrap gives each of these
  // only once, and the sheet opened again later is the plain list.
  const { news: fresh, migrated: welcome } = app.firstRun;
  const isNew = (version: string) => fresh.includes(version);
  const day = (date: string) => new Date(date).toLocaleDateString([], { day: 'numeric', month: 'long', year: 'numeric' });

  // However it closes - Got it, Esc, the scrim, another sheet - the launch
  // news is spent and this version is seen.
  $effect(() => () => {
    app.firstRun = { ...app.firstRun, news: [], migrated: null };
    if (app.settings.last_seen_version !== app.version) app.setSetting('last_seen_version', app.version);
  });

  const close = () => app.closeSheet('news');
</script>

<Sheet width={640} class="overflow-hidden" onclose={close}>
  <div class="px-7 pt-6 pb-4 border-b border-line flex items-start gap-4 shrink-0">
    <div class="w-11 h-11 rounded-2xl grid place-items-center shrink-0 badge-grad">
      <Icon name="sparkle" size={20} stroke={2} class="text-accent-on" />
    </div>
    <div class="flex-1 min-w-0">
      <h2 class="font-display text-[20px] font-bold tracking-tight">What's new in Sijil</h2>
      <p class="text-[12.5px] text-ink-3 mt-0.5">You are on <span class="ver-pill cursor-default!">v{app.version}</span></p>
    </div>
    <button class="icon-btn" title="Close  (Esc)" onclick={close}><Icon name="x" size={16} /></button>
  </div>

  <div class="flex-1 min-h-0 overflow-y-auto thin-scroll px-7 py-5 flex flex-col gap-6">
    {#if welcome}
      <div class="panel px-4 py-3.5">
        <div class="text-[13px] font-semibold text-ink-1">Your notebook was converted — nothing was lost</div>
        <div class="grid grid-cols-4 gap-2 mt-3 text-[12px]">
          {#each [['responses', welcome.responses], ['notes', welcome.notes], ['folders', welcome.folders], ['todos', welcome.todos]] as [what, n] (what)}
            <div><div class="text-[17px] font-bold">{fmtNum(n)}</div><div class="text-ink-3">{what}</div></div>
          {/each}
        </div>
        <p class="text-[12px] text-ink-3 mt-2.5">A copy of the old file is in Backup &amp; restore.</p>
      </div>
    {/if}
    {#if app.settings.update_check === 'ask'}
      <!-- Asked once (3.17): Sijil makes no request nobody agreed to. -->
      <div class="panel px-4 py-3.5">
        <div class="text-[13px] font-semibold text-ink-1">Tell you when there is a newer Sijil?</div>
        <p class="text-[12.5px] text-ink-3 mt-1 leading-relaxed">Once a day it would ask GitHub for the number of the newest version. GitHub sees your IP address - nothing about you or your notebook. You can change this in Tools.</p>
        <div class="flex gap-2 mt-3">
          <button class="btn btn-sm btn-accent" onclick={async () => { await app.setSetting('update_check', 'on'); app.checkUpdate({ quiet: true }); }}>Yes, look once a day</button>
          <button class="btn btn-sm" onclick={() => app.setSetting('update_check', 'off')}>No</button>
        </div>
      </div>
    {/if}
    {#if app.settings.morning_summary === 'ask' && !welcome}
      <!-- Offered once (4.0); Settings has the switch. -->
      <div class="panel px-4 py-3.5">
        <div class="text-[13px] font-semibold text-ink-1">Open Home with the day before?</div>
        <p class="text-[12.5px] text-ink-3 mt-1 leading-relaxed">What you worked on, by project, at the top of Home.{app.settings.ai_enabled ? ` ${app.settings.ai_provider === 'ollama' ? 'Your local model' : 'Claude'} writes a few sentences over it once a day, from your prompts and how the answers began.` : ' With "Ask AI" on in Settings, a few sentences over it too.'}</p>
        <div class="flex gap-2 mt-3">
          <button class="btn btn-sm btn-accent" onclick={() => app.setSetting('morning_summary', 'on')}>Yes, each morning</button>
          <button class="btn btn-sm" onclick={() => app.setSetting('morning_summary', 'off')}>No</button>
        </div>
      </div>
    {/if}
    {#each app.releases as r (r.version)}
      <div>
        <div class="flex items-center gap-2">
          <span class="ver-pill cursor-default!">v{r.version}</span>
          {#if isNew(r.version)}<span class="chip" style:--c="var(--c-sage)">New</span>{/if}
          <span class="text-[11.5px] text-ink-4">{day(r.date)}</span>
        </div>
        <h3 class="text-[15px] font-semibold text-ink-1 mt-2">{r.title}</h3>
        {#each r.sections as sec (sec.heading)}
          <div class="mt-3">
            <div class="label mb-1.5!">{sec.heading}</div>
            <ul class="text-[12.5px] text-ink-2 space-y-1.5 leading-relaxed list-disc pl-5 marker:text-ink-4">
              {#each sec.items as item, i (i)}<li>{item}</li>{/each}
            </ul>
          </div>
        {/each}
      </div>
    {/each}
  </div>

  <div class="px-7 py-4 border-t border-line flex items-center shrink-0">
    <span class="text-[11.5px] text-ink-4">Open this again from Settings › About.</span>
    <span class="flex-1"></span>
    <button class="btn btn-accent" onclick={close}>Got it</button>
  </div>
</Sheet>

<style>
  .badge-grad { background: linear-gradient(145deg, rgb(var(--accent-hi)), rgb(var(--accent-lo))); }
</style>
