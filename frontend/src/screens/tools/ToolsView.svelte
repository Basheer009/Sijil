<!--
  The Tools page (3.17): a list, and the tool picked from it in the same
  place. It draws its own head - there is nothing to search here.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { text, tools } from '$lib/registry';
  import Icon from '../../ui/Icon.svelte';
  import { shelf } from './store.svelte';

  const list = [...tools.values()].sort((a, b) => a.order - b.order);
  const open = $derived(tools.get(shelf.key));
  // Each tool starts at its top.
  let page: HTMLElement | undefined = $state();
  $effect(() => { void shelf.key; page?.scrollTo(0, 0); });
</script>

<div class="flex-1 min-h-0 overflow-y-auto thin-scroll" bind:this={page}>
  <div class="max-w-[780px] mx-auto px-7 pt-9 pb-14">
    {#if open?.component}
      <button class="btn btn-sm btn-ghost -ml-2 mb-3" onclick={() => (shelf.key = '')}><Icon name="chevronLeft" size={13} />Tools</button>
      <h1 class="font-display text-[22px] font-bold tracking-tight">{open.label}</h1>
      <p class="text-[13px] text-ink-3 mt-1 mb-6">{text(open.blurb)}</p>
      <open.component />
    {:else}
      {#if app.focused}
        <!-- A project window has no sidebar to leave by. -->
        <button class="btn btn-sm btn-ghost -ml-2 mb-3" onclick={() => app.setTab(app.tab)}><Icon name="chevronLeft" size={13} />{app.placeName(app.pid)}</button>
      {/if}
      <h1 class="font-display text-[22px] font-bold tracking-tight">Tools</h1>
      <p class="text-[13px] text-ink-3 mt-1 mb-6">Jobs you need now and then. They cover every project.</p>
      <div class="panel overflow-hidden">
        {#each list as t (t.key)}
          <button class="tool" onclick={() => app.act('openTool', t.key)}>
            <Icon name={t.icon} size={17} class="text-ink-3 mt-[2px] shrink-0" />
            <span class="min-w-0 flex-1">
              <span class="block text-[13.5px] font-semibold text-ink-1">{t.label}</span>
              <span class="block text-[12.5px] text-ink-3 mt-0.5">{text(t.blurb)}</span>
            </span>
            <Icon name="chevronRight" size={13} class="text-ink-4 self-center shrink-0" />
          </button>
        {/each}
      </div>
    {/if}
  </div>
</div>

<style>
  .tool {
    display: flex; align-items: flex-start; gap: 14px;
    width: 100%; padding: 14px 18px; text-align: start;
    border-bottom: 1px solid rgb(var(--line));
    transition: background-color .12s;
  }
  .tool:last-child { border-bottom: 0; }
  .tool:hover { background: rgb(var(--surface-3) / .6); }
</style>
