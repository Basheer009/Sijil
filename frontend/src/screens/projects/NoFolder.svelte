<!-- Projects no folder feeds any more (3.19): moved, cleaned up, or never
     more than a name. The empty ones first - those go in one press. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { DELETE, GET } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { fmtDate, plural } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';

  interface Row { id: number; name: string; color: string; holds: Record<string, number>; total: number; last_activity: number; gone: string; folders: string[] }
  let items = $state<Row[] | null>(null);
  let busy = $state(false);
  const empty = $derived((items || []).filter(p => !p.total));
  const nl = String.fromCharCode(10);

  async function load() {
    try { items = (await GET('/api/projects-without-folder')).items; } catch (error) { items = []; app.fail(error); }
  }
  onMount(load);

  const WORDS: Record<string, string> = { history: 'turn', notes: 'note', todos: 'todo', commands: 'command', media: 'picture' };
  const holds = (p: Row) => Object.entries(WORDS).filter(([k]) => p.holds[k]).map(([k, w]) => plural(p.holds[k], w)).join(', ');

  async function remove(rows: Row[]) {
    const kept = rows.filter(p => p.total);
    const text = kept.length
      ? `Delete ${kept[0].name} for good, with its ${holds(kept[0])}?`
      : [`Delete ${plural(rows.length, 'empty project')}?`, ...rows.map(p => `•  ${p.name}`)].join(nl);
    if (!confirm(text)) return;
    busy = true;
    try {
      for (const p of rows) await DELETE(`/api/projects/${p.id}`);
      if (rows.some(p => p.id === app.pid)) app.pid = 0;
      app.say(rows.length === 1 ? `${rows[0].name} is deleted.` : `${plural(rows.length, 'project')} deleted.`, 'sage');
    } catch (error) { app.fail(error); }
    await Promise.all([load(), app.refreshProjects(), app.loadOverview()]);
    busy = false;
  }
</script>

{#if items === null}
  <div class="skeleton h-[160px]"></div>
{:else if !items.length}
  <div class="empty py-14!">
    <div class="badge w-11! h-11!"><Icon name="check" size={20} /></div>
    <div class="text-[13px] font-semibold text-ink-1">Every project has its folder</div>
  </div>
{:else}
  {#if empty.length > 1}
    <div class="flex items-center gap-3 mb-3">
      <button class="btn btn-sm btn-danger" disabled={busy} onclick={() => remove(empty)}><Icon name="trash" size={13} />Delete the {empty.length} empty ones…</button>
      <span class="text-[12px] text-ink-4">Nothing is in them. The list is shown once more first.</span>
    </div>
  {/if}
  <div class="panel overflow-hidden">
    {#each items as p (p.id)}
      <div class="row" style="--c: var(--c-{p.color})">
        <span class="dot"></span>
        <button class="min-w-0 flex-1 text-start" title="Open {p.name}" onclick={() => app.go(p.id)}>
          <span class="block text-[13px] text-ink-1 truncate">{p.name}</span>
          <span class="block text-[12px] text-ink-3 truncate">{p.total ? holds(p) : 'Empty'}{p.last_activity ? ` · last from Claude ${fmtDate(p.last_activity)}` : ''}</span>
          {#if p.gone}<span class="block mono text-[11px] text-ink-4 truncate" title={p.gone}>{p.gone} is not there</span>{/if}
        </button>
        {#if p.gone}
          <button class="btn btn-sm" title="The folder is somewhere else now" onclick={() => app.act('openTool', 'move', { old: p.gone })}>It moved…</button>
          <button class="btn btn-sm" title="See what is still kept about it, and choose what goes" onclick={() => app.act('openTool', 'gone', { path: p.gone })}>Clean up…</button>
        {:else}
          <button class="btn btn-sm" disabled={busy} onclick={() => remove([p])}><Icon name="trash" size={13} />Delete…</button>
        {/if}
      </div>
    {/each}
  </div>
{/if}

<style>
  .row { display: flex; align-items: center; gap: 12px; padding: 10px 16px; border-bottom: 1px solid rgb(var(--line)); }
  .row:last-child { border-bottom: 0; }
  .dot { width: 8px; height: 8px; border-radius: 99px; background: rgb(var(--c)); flex: none; }
</style>
