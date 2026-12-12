<!--
  Export a place (3.9): what goes in, each with how much it holds, then a
  folder to put it in. Until 3.8 the project menu's *Export to markdown…*
  wrote the notes and one long responses.md at once, and read as "export the
  notes". The choice is remembered (`export_parts`).
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { GET, POST } from '$lib/api';
  import { fmtNum } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  let { pid = 0 }: { pid?: number } = $props();

  interface Plan { notes: number; archived: number; history: number; sessions: number; todos: number;
    todos_done: number; commands: number; media: number }

  const place = $derived(pid ? (app.projects.find(p => p.id === pid)?.name || 'this project') : 'General');
  let plan = $state<Plan | null>(null);
  let busy = $state(false);
  let picked = $state(new Set<string>(((app.settings.export_parts as string[]) || []).length
    ? app.settings.export_parts as string[] : ['notes', 'history', 'todos', 'commands', 'media']));

  $effect(() => {
    GET<Plan>(`/api/export/plan?project_id=${pid}`).then(p => (plan = p)).catch(error => app.fail(error));
  });

  const n = (x: number) => `${fmtNum(x)}`;
  const parts = $derived.by(() => {
    const p = plan;
    return [
      { key: 'notes', icon: 'note', label: 'Notes', count: p?.notes,
        hint: `Each its own file, in a folder per note folder, pictures beside it${p?.archived ? ` - ${n(p.archived)} archived ones apart` : ''}` },
      ...(pid ? [{ key: 'history', icon: 'responses', label: 'Sessions', count: p?.history,
        hint: p ? `A file per Claude session (${n(p.sessions)}): what you asked and what Claude answered, in order` : 'A file per Claude session' }] : []),
      { key: 'todos', icon: 'todo', label: 'Todos', count: p?.todos,
        hint: `One checklist, open first${p?.todos_done ? `, then the ${n(p.todos_done)} done` : ''}` },
      { key: 'commands', icon: 'terminal', label: 'Commands', count: p?.commands, hint: 'By group, each with its folder, ready to copy' },
      { key: 'media', icon: 'image', label: 'Pictures', count: p?.media, hint: 'The Media tab\'s pictures, and a page showing them with their captions' },
    ];
  });
  const chosen = $derived(parts.filter(x => picked.has(x.key) && (x.count ?? 1) > 0));

  function flip(key: string) {
    const next = new Set(picked);
    if (next.has(key)) next.delete(key); else next.add(key);
    picked = next;
  }

  const LABEL: Record<string, string> = { notes: 'note', history: 'turn', todos: 'todo', commands: 'command', media: 'picture' };

  async function run() {
    if (!chosen.length || busy) return;
    busy = true;
    const keys = chosen.map(x => x.key);
    try {
      app.setSetting('export_parts', [...picked]);
      const result = await POST('/api/export', { project_id: pid, parts: keys });
      if (result.cancelled) return;
      app.closeSheet('export');
      const said = Object.entries(result.written as Record<string, number>).filter(([, v]) => v)
        .map(([k, v]) => `${fmtNum(v)} ${LABEL[k]}${v === 1 ? '' : 's'}`);
      app.say(said.length ? `Exported ${said.join(', ')}.` : 'Exported - there was nothing in it yet.',
        'sage', () => app.reveal(result.path), 'Show folder');
    } catch (error) { app.fail(error); } finally { busy = false; }
  }
</script>

<Sheet title="Export {place}" width={500}>
  <div class="px-6 py-4">
    <p class="text-[12.5px] text-ink-3 leading-relaxed mb-3">
      Copied out as files you can open anywhere - Markdown, and the pictures beside it - into a new folder inside the one you choose. Nothing in Sijil changes.
    </p>
    <div class="flex flex-col gap-1">
      {#each parts as x (x.key)}
        {@const empty = plan !== null && !x.count}
        <label class="flex items-start gap-3 panel px-3 py-2.5 cursor-pointer" class:opacity-55={empty}>
          <input type="checkbox" class="mt-[3px]" checked={picked.has(x.key) && !empty} disabled={empty} onchange={() => flip(x.key)}>
          <Icon name={x.icon} size={15} class="text-ink-3 mt-[2px]" />
          <span class="flex-1 min-w-0">
            <span class="flex items-baseline gap-2">
              <span class="text-[13px] text-ink-1 font-medium">{x.label}</span>
              {#if x.count !== undefined}<span class="text-[11.5px] text-ink-4 tabular-nums">{fmtNum(x.count)}</span>{/if}
            </span>
            <span class="block text-[11.5px] text-ink-4 leading-snug mt-0.5">{empty ? 'Nothing here yet' : x.hint}</span>
          </span>
        </label>
      {/each}
    </div>
    <div class="flex justify-end gap-2 mt-4">
      <button class="btn btn-ghost" onclick={() => app.closeSheet('export')}>Cancel</button>
      <button class="btn btn-accent" disabled={!chosen.length || busy || !plan} onclick={run}>
        {#if busy}<span class="spinner"></span>{/if}
        Choose a folder…
      </button>
    </div>
  </div>
</Sheet>
