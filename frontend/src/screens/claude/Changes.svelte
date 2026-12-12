<!-- What changed in Claude Code's files, newest first (3.15): kept by Sijil,
     since most of them are outside git. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { GET, POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { fmtDate, fmtFull, fmtNum } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { conf } from './store.svelte';

  interface Change { id: number; at: number; kind: string; path: string; folder: string; place: string; keys: string[]; old: string | null; new: string | null; by_sijil: number; can_undo: boolean }
  let items = $state<Change[] | null>(null);
  let total = $state(0);

  async function load() {
    try {
      const r = await GET(`/api/claude/changes?folder=${encodeURIComponent(conf.folder)}`);
      items = r.items; total = r.total;
    } catch (error) { items = []; app.fail(error); }
  }
  onMount(load);

  /* The same change to several projects at once - a server switched off in
   * all of them - is one entry. */
  const tail = (c: Change) => (c.kind === 'claude' && c.keys[0] === 'projects' ? c.keys.slice(2) : c.keys).join('.');
  const groups = $derived.by(() => {
    const out: Change[][] = [];
    for (const c of items || []) {
      const last = out.at(-1)?.[0];
      const d = last && diff(last), e = diff(c);
      if (last && d && last.at === c.at && last.kind === c.kind && tail(last) === tail(c) && String(d.out) === String(e.out) && String(d.in) === String(e.in)) out.at(-1)!.push(c);
      else out.push([c]);
    }
    return out;
  });
  function where(g: Change[]): string {
    const places = [...new Set(g.map(c => (c.folder ? c.place || c.folder : 'Everywhere')))];
    return places.length > 1 ? `${fmtNum(places.length)} projects` : places[0];
  }

  let undoing = $state(false);
  async function undo(g: Change[]) {
    undoing = true;
    try {
      for (const c of g) await POST(`/api/claude/changes/${c.id}/undo`, {});
      app.say('Put back.', 'sage');
    } catch (error) { app.fail(error); }
    await Promise.all([load(), conf.load()]);
    undoing = false;
  }

  const FILE: Record<string, string> = { user: 'your settings', project: 'shared settings', local: "the project's own settings", mcp: '.mcp.json', claude: '.claude.json', plugins: 'plugins' };
  const LABEL: Record<string, string> = {
    disabledMcpServers: 'MCP servers switched off', disabledMcpjsonServers: 'Project MCP servers refused',
    enabledMcpjsonServers: 'Project MCP servers approved', enabledMcpServers: 'Built-in servers switched on', mcpServers: 'MCP server',
    enabledPlugins: 'Plugin', skillOverrides: 'Skill', 'permissions.allow': 'Allowed without asking', 'permissions.deny': 'Not allowed', 'permissions.ask': 'Asks first',
    disableClaudeAiConnectors: 'Connectors from claude.ai off',
  };
  function title(c: Change): string {
    const keys = c.kind === 'claude' && c.keys[0] === 'projects' ? c.keys.slice(2) : c.keys;
    if (!keys.length) return 'The file';
    if (c.kind === 'plugins') return `Plugin version › ${keys[0].split('@')[0]}`;
    if (keys[0] === 'modelSettings' && keys.length === 3) {
      const key = `${keys[2] === 'effortLevel' ? 'effort' : 'window'}:${keys[1]}`;
      const saved = conf.view?.groups.flatMap(g => g.rows).find(r => r.key === key);
      return saved?.label || `${keys[2] === 'effortLevel' ? 'Effort' : 'Context size'} - ${keys[1]}`;
    }
    const whole = keys.join('.');
    const row = conf.view?.groups.flatMap(g => g.rows).find(r => r.key === whole);
    if (row) return row.label;
    if (LABEL[whole]) return LABEL[whole];
    return [LABEL[keys[0]] || keys[0], ...keys.slice(1)].join(' › ');
  }
  /** A kept value: its JSON, less the mark that part of it is hidden. */
  function value(text: string | null): any {
    if (text === null) return undefined;
    try { return JSON.parse(text.replace(/ #[0-9a-f]{8}$/, '')); } catch { return text; }
  }
  const words = (x: any): string => (typeof x === 'string' ? x : x === true ? 'on' : x === false ? 'off' : typeof x === 'number' ? fmtNum(x) : JSON.stringify(x));
  /** What went and what came: item by item for a list. */
  function diff(c: Change): { out: string[]; in: string[] } {
    const a = value(c.old), b = value(c.new);
    if ([a, b].some(Array.isArray) && [a, b].every(x => x === undefined || Array.isArray(x))) {
      const x: string[] = (a || []).map(words), y: string[] = (b || []).map(words);
      return { out: x.filter(i => !y.includes(i)), in: y.filter(i => !x.includes(i)) };
    }
    return { out: a === undefined ? [] : [words(a)], in: b === undefined ? [] : [words(b)] };
  }
</script>

{#if items === null}
  <div class="skeleton h-[120px]"></div>
{:else if !items.length}
  <div class="empty py-14!">
    <div class="badge w-11! h-11!"><Icon name="history" size={20} /></div>
    <div class="text-[13px] font-semibold text-ink-1">Nothing has changed yet</div>
    <div class="text-[12px] leading-relaxed max-w-[420px]">Sijil looks at Claude Code's files while it is open. From now on, what changes in them shows up here, with what it was before.</div>
  </div>
{:else}
  <div class="panel">
    {#each groups as g (g[0].id)}
      {@const c = g[0]}
      {@const d = diff(c)}
      <div class="change">
        <div class="min-w-0 flex-1">
          <div class="flex items-baseline gap-2 text-[13px]">
            <span class="font-[550] text-ink-1 truncate" title={c.keys.join(' › ')}>{title(c)}</span>
            <span class="text-[11.5px] text-ink-4 shrink-0" title={g.length > 1 ? g.map(x => x.place || x.folder).join(', ') : ''}>{where(g)}</span>
          </div>
          <div class="mt-1 flex flex-col gap-0.5 mono text-[11.5px]" dir="ltr">
            {#each d.out.slice(0, 6) as x}<div class="went">− {x}</div>{/each}
            {#each d.in.slice(0, 6) as x}<div class="came">+ {x}</div>{/each}
            {#if d.out.length > 6 || d.in.length > 6}<div class="text-ink-4">and {fmtNum(Math.max(0, d.out.length - 6) + Math.max(0, d.in.length - 6))} more</div>{/if}
            {#if !d.out.length && !d.in.length}<div class="text-ink-4">in another order</div>{/if}
          </div>
          <div class="mt-1 text-[11px] text-ink-4" title={c.path}><span title={fmtFull(c.at)}>{fmtDate(c.at)}</span> · {FILE[c.kind] || c.kind}{c.by_sijil ? ' · from Sijil' : ''}</div>
        </div>
        {#if g.every(x => x.can_undo)}<button class="btn btn-sm shrink-0" disabled={undoing} title="Back to what it was before this" onclick={() => undo(g)}><Icon name="undo" size={12} />Put back</button>{/if}
      </div>
    {/each}
  </div>
  {#if total > items.length}<p class="text-[12px] text-ink-4 mt-3">The newest {fmtNum(items.length)} of {fmtNum(total)}.</p>{/if}
{/if}

<style>
  .change { display: flex; align-items: center; gap: 14px; padding: 11px 16px; border-bottom: 1px solid rgb(var(--line)); }
  .change:last-child { border-bottom: 0; }
  .went, .came { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; overflow: hidden; overflow-wrap: anywhere; }
  .went { color: rgb(var(--c-rose)); }
  .came { color: rgb(var(--c-sage)); }
</style>
