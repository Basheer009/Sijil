<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { plural } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import Toggle from '../settings/Toggle.svelte';
  import Line from './Line.svelte';
  import { conf, type Server } from './store.svelte';

  const v = $derived(conf.view!);
  const GROUPS: [Server['source'], string][] = [
    ['project', "The project's, in its .mcp.json"], ['local', 'Yours, in this project'], ['user', 'Yours, in every project'],
    ['plugin', 'From plugins'], ['connector', 'From claude.ai'], ['builtin', 'Built into Claude Code'],
  ];
  const groups = $derived(GROUPS.map(([source, label]) => ({ source, label, items: v.mcp.servers.filter(s => s.source === source) })).filter(g => g.items.length));
  /** Everywhere: the server whose projects are listed. */
  let open = $state('');
  const places = $derived(v.mcp.folders.filter(f => !f.archived));
  const offIn = (s: Server) => places.filter(f => f.off.includes(s.name));

  async function remove(s: Server) {
    const where = s.source === 'user' ? 'every project' : s.source === 'project' ? "this project's .mcp.json, which is shared" : 'this project';
    if (!confirm(`Take “${s.label}” out of ${where}? To have it again you would add it again. To only stop it loading in a project, switch it off there.`)) return;
    if (await conf.change('mcp/remove', { name: s.name, scope: s.source })) app.say(`${s.label} was taken out.`, 'sage');
  }
  const summary = (s: Server) => {
    const n = offIn(s).length;
    return !n ? 'On in every project' : n === places.length ? 'Off in every project' : `Off in ${n} of ${plural(places.length, 'project')}`;
  };
</script>

{#if v.mcp.error}<div class="text-[12.5px] text-tone-rose mb-3">{v.mcp.error}</div>{/if}
{#if v.mcp.repo}<p class="text-[12px] text-ink-4 mb-3">Claude Code keeps most of these for the whole repository: what is switched here is switched for all of <span class="mono">{v.mcp.repo}</span>.</p>{/if}

{#each groups as g (g.source)}
  {@const allOff = g.source === 'connector' && !!v.mcp.connectors.value}
  <div class="label">{g.label}</div>
  <div class="panel mb-6">
    {#if g.source === 'connector'}
      {@const c = v.mcp.connectors}
      <Line label="All of them" hint={conf.place ? 'Every connector of your claude.ai account, in this project.' : 'Every connector of your claude.ai account, in every project.'} note={c.locked}>
        {#key conf.tick}<Toggle checked={!c.value} disabled={v.view_only || !!c.locked || conf.busy} label="Connectors from claude.ai" onchange={on => conf.change('set', { key: c.key, value: on ? null : true })} />{/key}
      </Line>
    {/if}
    {#each g.items as s (s.name)}
      <Line label={s.label} tag={s.plugin || ''} hint={s.line} clamp note={s.locked || s.note}>
        {#if conf.place ? s.source === 'local' || s.source === 'project' : s.source === 'user'}
          <button class="icon-btn" title="Take it out…" disabled={conf.busy} onclick={() => remove(s)}><Icon name="trash" size={14} /></button>
        {/if}
        {#if conf.place}
          {#key conf.tick}<Toggle checked={s.on} disabled={!!s.locked || conf.busy || allOff} label={s.label} onchange={on => conf.server(s.name, on)} />{/key}
        {:else}
          <button class="btn btn-sm" aria-expanded={open === s.name} onclick={() => (open = open === s.name ? '' : s.name)}>
            {summary(s)}<Icon name={open === s.name ? 'chevronUp' : 'chevronDown'} size={13} />
          </button>
        {/if}
      </Line>
      {#if !conf.place && open === s.name}
        <div class="places">
          <div class="flex gap-2 mb-2">
            <button class="btn btn-sm" disabled={conf.busy || !offIn(s).length} onclick={() => conf.server(s.name, true, offIn(s).map(f => f.folder))}>On in all</button>
            <button class="btn btn-sm" disabled={conf.busy || offIn(s).length === places.length} onclick={() => conf.server(s.name, false, places.filter(f => !f.off.includes(s.name)).map(f => f.folder))}>Off in all</button>
          </div>
          <div class="grid grid-cols-2 gap-x-6">
            {#each places as f (f.folder)}
              <div class="flex items-center gap-2 py-1 min-w-0" title={f.folder}>
                <span class="dot" style="--c: var(--c-{f.color})"></span>
                <span class="flex-1 truncate text-[12.5px] text-ink-2">{f.name}</span>
                {#key conf.tick}<Toggle checked={!f.off.includes(s.name)} disabled={conf.busy} label="{s.label} in {f.name}" onchange={on => conf.server(s.name, on, [f.folder])} />{/key}
              </div>
            {/each}
          </div>
        </div>
      {/if}
    {/each}
  </div>
{:else}
  <p class="text-[12.5px] text-ink-4">No MCP servers.</p>
{/each}
<p class="text-[12px] text-ink-4">A session already open keeps what it started with.</p>

<style>
  .places { padding: 12px 16px 14px; border-bottom: 1px solid rgb(var(--line)); background: rgb(var(--surface-0)); }
  .places:last-child { border-bottom: 0; }
</style>
