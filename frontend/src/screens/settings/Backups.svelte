<!--
  Backup & restore. The notebook is one SQLite file; a backup is a copy of
  it. The webview has no download manager, so the server writes every copy -
  into the backups folder, or wherever the window's save dialog says.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { GET, POST } from '$lib/api';
  import { fmtBytes, fmtFull, shortPath } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  interface Backup { path: string; name: string; bytes: number; created_at: number; label: string }

  let items = $state<Backup[]>([]);
  let folder = $state('');
  let loaded = $state(false);
  let busy = $state(false);

  const LABELS: Record<string, string> = {
    launch: 'On launch', manual: 'Manual', 'before-restore': 'Before a restore', 'pre-v2': 'Before the v2 upgrade',
    'pre-library': 'Before 2.1 moved old notes', 'pre-3.17': 'Before 3.17 made things simpler', 'pre-notes': 'Before scratch moved into Notes',
  };
  const labelOf = (b: Backup) => LABELS[b.label] || b.label || 'Backup';

  async function load() {
    try {
      const r = await GET('/api/backups');
      items = r.items || [];
      folder = r.folder || '';
    } catch (error) { app.fail(error); } finally { loaded = true; }
  }
  load();

  async function backupNow(choose = false) {
    busy = true;
    try {
      const result = await POST('/api/backups', { choose });
      if (result.cancelled) return;
      await load();
      app.say('Backup saved.', 'sage', () => app.reveal(result.path), 'Show file');
    } catch (error) { app.fail(error); } finally { busy = false; }
  }

  async function restore(path = '') {
    const what = path ? shortPath(path) : 'a file you choose';
    if (!confirm(`Replace everything in Sijil with ${what}?\n\nThe current state is backed up first, so this can be undone by restoring that backup.`)) return;
    busy = true;
    try {
      const result = await POST('/api/backups/restore', { path });
      if (result.cancelled) return;
      app.closeSheet('backups');
      // Everything on screen came from the old file: start over from the new one.
      await app.boot();
      app.say('Restored. The previous state was saved as a backup.', 'sage');
    } catch (error) { app.fail(error); } finally { busy = false; }
  }
</script>

<Sheet width={680}>
  <div class="px-6 pt-5 pb-4 border-b border-line shrink-0">
    <div class="flex items-center gap-3">
      <Icon name="database" size={18} class="text-accent" />
      <h2 class="font-display text-[17px] font-bold flex-1">Backup &amp; restore</h2>
      <button class="icon-btn" title="Close  (Esc)" onclick={() => app.closeSheet('backups')}><Icon name="x" size={16} /></button>
    </div>
    <p class="mt-1.5 text-[12.5px] text-ink-3 leading-relaxed">
      Everything - responses, notes, todos, settings - is one file; pictures sit beside it in <span class="mono">media</span>.
      A copy is taken every time Sijil opens; restoring always backs up the current state first.
    </p>
    <div class="flex gap-2 mt-4">
      <button class="btn btn-accent" onclick={() => backupNow(false)} disabled={!!busy}><Icon name="database" size={14} />Back up now</button>
      <button class="btn" onclick={() => backupNow(true)} disabled={!!busy}><Icon name="download" size={14} />Save a copy as…</button>
      <span class="flex-1"></span>
      <button class="btn" onclick={() => restore('')} disabled={!!busy}><Icon name="undo" size={14} />Restore from a file…</button>
    </div>
  </div>

  <div class="flex-1 min-h-0 overflow-y-auto thin-scroll p-3">
    {#each items as b (b.path)}
      <div class="flex items-center gap-3 px-3 py-2.5 rounded-xl hover:bg-surface-2 group">
        <Icon name="database" size={15} class="text-ink-4" />
        <div class="flex-1 min-w-0">
          <div class="text-[13px] font-medium text-ink-1">{fmtFull(b.created_at)}</div>
          <div class="text-[11.5px] text-ink-4">{labelOf(b)} · {fmtBytes(b.bytes)}</div>
        </div>
        <button class="btn btn-sm opacity-0 group-hover:opacity-100 focus:opacity-100" onclick={() => app.reveal(b.path)}>Show</button>
        <button class="btn btn-sm" onclick={() => restore(b.path)} disabled={!!busy}>Restore</button>
      </div>
    {:else}
      {#if loaded}
        <div class="py-10 text-center text-[12.5px] text-ink-4">No backups yet.</div>
      {:else}
        <div class="py-10 grid place-items-center"><span class="spinner"></span></div>
      {/if}
    {/each}
  </div>

  <div class="shrink-0 px-6 py-3 border-t border-line flex items-center gap-2 text-[11.5px] text-ink-4">
    <span class="mono truncate flex-1" title={folder}>{folder}</span>
    <button class="btn btn-ghost btn-sm" onclick={() => app.reveal(folder)}>Open folder</button>
  </div>
</Sheet>
