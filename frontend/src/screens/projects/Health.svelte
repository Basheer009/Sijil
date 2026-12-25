<!-- Health check (3.19): what is wrong, and the one step that helps. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { GET, POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { plural } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';

  interface Found { level: 'bad' | 'warn'; area: string; title: string; about: string; path: string; tool: string; fix: { key: string; label: string; sure: string } | null }
  let items = $state<Found[] | null>(null);
  let projects = $state(0);
  let busy = $state(false);

  async function run(ask: () => Promise<any>) {
    busy = true;
    try { const r = await ask(); items = r.items; projects = r.projects; } catch (error) { items ??= []; app.fail(error); } finally { busy = false; }
  }
  const look = () => run(() => GET('/api/checkup'));
  onMount(look);

  function fix(f: Found) {
    if (f.fix && confirm(f.fix.sure)) run(() => POST('/api/checkup/fix', { path: f.path, fix: f.fix!.key }));
  }
  async function open(f: Found) {
    try { await POST('/api/checkup/open', { path: f.path }); } catch (error) { app.fail(error); }
  }
  const go = (f: Found) => (f.tool === 'mcp' ? app.act('claudeSettings', false, 'mcp') : app.act('openTool', f.tool));
</script>

{#if items === null}
  <div class="skeleton h-[160px]"></div>
{:else}
  {#if !items.length}
    <div class="panel px-5 py-4 flex items-center gap-3 text-[13px] text-ink-1">
      <Icon name="check" size={16} class="text-tone-sage" />Nothing is wrong. Looked at your settings and {plural(projects, 'project')}.
    </div>
  {:else}
    <div class="panel overflow-hidden">
      {#each items as f (f.title + f.path)}
        <div class="row">
          <span class="mark" class:is-bad={f.level === 'bad'} title={f.level === 'bad' ? 'Broken' : 'Worth a look'}></span>
          <div class="min-w-0 flex-1">
            <div class="text-[13px] font-semibold text-ink-1 break-words">{f.title}</div>
            <div class="text-[12.5px] text-ink-3 mt-0.5 leading-relaxed break-words">{f.about}</div>
          </div>
          {#if f.fix}<button class="btn btn-sm btn-accent" disabled={busy} onclick={() => fix(f)}>{f.fix.label}…</button>{/if}
          {#if f.path}<button class="btn btn-sm" title={f.path} onclick={() => open(f)}>Open the file</button>{/if}
          {#if f.tool}<button class="btn btn-sm" onclick={() => go(f)}>Show</button>{/if}
        </div>
      {/each}
    </div>
  {/if}
  <button class="btn btn-sm mt-4" disabled={busy} onclick={look}><Icon name="refresh" size={13} class={busy ? 'animate-spin' : ''} />Look again</button>
{/if}

<style>
  .row { display: flex; align-items: flex-start; gap: 12px; padding: 13px 16px; border-bottom: 1px solid rgb(var(--line)); }
  .row:last-child { border-bottom: 0; }
  .mark { width: 8px; height: 8px; margin-top: 6px; border-radius: 99px; flex: none; background: rgb(var(--c-amber)); }
  .mark.is-bad { background: rgb(var(--c-rose)); }
</style>
