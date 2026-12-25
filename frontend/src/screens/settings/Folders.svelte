<!--
  The Claude Code folders and the project each feeds: every folder in Tools ›
  Claude projects, one project's in its own sheet (`Sessions`).
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { fmtDate, fmtNum } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { sessions, type Workspace } from './survey.svelte';

  let { scope = 'all', onall }: { scope?: 'all' | 'project'; onall?: () => void } = $props();
  let filter = $state('');
  // Tooling folders that feed nothing - claude-mem's observer makes one per
  // run, 192 of 318 rows on one machine (3.18) - fold behind a line.
  let showTooling = $state(false);
  const tooling = (w: Workspace) => !!w.internal && !w.linked && !w.project_id;

  if (!sessions.survey) sessions.load();

  const visible = $derived.by(() => {
    let list = sessions.survey?.workspaces || [];
    if (scope === 'project' && app.pid) list = list.filter(w => w.project_id === app.pid);
    const q = filter.trim().toLowerCase();
    if (q) return list.filter(w => w.label.toLowerCase().includes(q) || w.cwd.toLowerCase().includes(q));
    return showTooling ? list : list.filter(w => !tooling(w));
  });
  const toolingCount = $derived(filter.trim() ? 0 : (sessions.survey?.workspaces || []).filter(tooling).length);

  /** What the empty choice means for this folder: where its sessions would
   *  go on the next sync. */
  function nowhere(w: Workspace) {
    if (w.nologs) return 'No project';
    return w.suggested_name ? `Into ${w.suggested_name}` : `New project · ${w.label}`;
  }

  function pick(w: Workspace, value: string) {
    sessions.link(w, { project_id: value ? Number(value) : null });
  }
</script>

<div class="flex items-center gap-2 px-4 py-3 border-b border-line">
  <input type="search" class="field flex-1 h-8! min-h-[32px]!" placeholder="Filter folders" bind:value={filter}>
  <button class="btn" onclick={() => sessions.load(true)} disabled={!!sessions.busy}
          title="Read every log again - slower, and finds what a quick look skips">Rescan</button>
  <button class="btn btn-accent" onclick={() => app.syncSessions()} disabled={!!(sessions.busy || app.syncing)}>
    <span class="inline-flex" class:animate-spin={app.syncSpins}><Icon name="refresh" size={14} /></span>Sync now
  </button>
</div>
{#each visible as w (w.cwd)}
  <div class="ws-row" class:ws-off={!w.linked}>
    <input type="checkbox" checked={!!w.linked} disabled={!!w.nologs}
           onchange={e => sessions.link(w, { linked: e.currentTarget.checked ? 1 : 0 })}
           title={w.nologs ? 'Nothing to sync: Claude Code has deleted the session logs of this folder (it keeps them 30 days). Pick a project to see its docs there.' : 'Sync this folder'}>
    <div class="min-w-0">
      <div class="font-semibold truncate text-ink-1">{w.label}</div>
      <div class="text-[11px] text-ink-4 truncate mono" title={w.cwd}>{w.cwd}</div>
    </div>
    <div class="text-[11.5px] text-ink-3 text-right tabular-nums">
      {#if w.nologs}
        <div class="text-ink-4">no logs left</div>
      {:else}
        <div title={w.latest ? `Last session ${fmtDate(w.latest)}` : ''}>{fmtNum(w.stored)} filed</div>
      {/if}
      {#if w.new_responses}<div class="text-accent">+{fmtNum(w.new_responses)} new</div>{/if}
    </div>
    <select class="field min-h-[30px]! h-[30px]! text-[12px]! py-0!" value={w.project_id ? String(w.project_id) : ''}
            onchange={e => pick(w, e.currentTarget.value)}>
      <option value="">{nowhere(w)}</option>
      {#each app.projects as p (p.id)}<option value={String(p.id)}>{p.name}</option>{/each}
    </select>
  </div>
{/each}
{#if toolingCount && scope === 'all'}
  <button class="link-btn mx-6 my-3 text-[12px]" onclick={() => (showTooling = !showTooling)}>
    {showTooling ? 'Hide' : 'Show'} {fmtNum(toolingCount)} tooling folders - claude-mem's and other tools' own sessions, never synced
  </button>
{/if}

{#if sessions.busy && !sessions.survey}
  <div class="py-16 flex flex-col items-center gap-3 text-[12.5px] text-ink-4">
    <span class="spinner"></span>Reading Claude Code's session folders…
  </div>
{:else if sessions.survey && !visible.length}
  {#if scope === 'project' && !filter}
    <div class="empty py-14!">
      <div class="badge w-11! h-11!"><Icon name="link" size={20} /></div>
      <div class="text-[13px] font-semibold text-ink-1">No Claude folder feeds this project yet</div>
      <button class="btn mt-1" onclick={onall}>Show all folders</button>
    </div>
  {:else if filter}
    <div class="py-12 text-center text-[12.5px] text-ink-4">No folder matches “{filter}”.</div>
  {:else if !sessions.survey.exists}
    <div class="py-12 text-center text-[12.5px] text-ink-4">Claude Code has no session folder on this machine yet.</div>
  {/if}
{/if}

<div class="px-4 py-3 border-t border-line flex items-center gap-2 text-[12px] text-ink-4">
  <span class="mono truncate flex-1" title={sessions.survey?.root || ''}>{sessions.survey?.root || ''}</span>
  <button class="btn btn-ghost btn-sm" onclick={() => sessions.forgetDeletions()}>Bring back deleted responses…</button>
</div>
