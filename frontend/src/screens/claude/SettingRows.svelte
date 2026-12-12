<script lang="ts">
  import { app } from '$lib/app.svelte';
  import Icon from '../../ui/Icon.svelte';
  import Toggle from '../settings/Toggle.svelte';
  import Line from './Line.svelte';
  import { conf, type Setting } from './store.svelte';

  const v = $derived(conf.view!);
  const set = (key: string, value: any) => conf.change('set', { key, value });
  const FILE: Record<string, string> = { user: 'yours', project: "the project's, shared", local: "this project's own" };

  /** A value as its control names it. */
  function named(row: Setting, x: any): string {
    if (row.type === 'bool') return x ? 'On' : 'Off';
    const label = row.options?.find(o => o.value === x)?.label;
    if (label && label !== String(x)) return label;
    return row.number && typeof x === 'number' ? x.toLocaleString() : label || String(x);
  }
  const standard = (row: Setting) => (row.type === 'bool' ? named(row, row.default) : row.guide?.default || '');
  /** What applies when this file says nothing. */
  const without = (row: Setting) => (row.base === null || row.base === undefined ? standard(row) : named(row, row.base));
  /** Set, and to what it would be anyway. */
  const same = (row: Setting) => named(row, row.value) === without(row);

  function choose(row: Setting, text: string) {
    if (text === '') set(row.key, null);
    else set(row.key, row.number ? Number(text) : text);
  }
</script>

{#each v.groups as g (g.label)}
  <div class="label">{g.label}</div>
  <div class="panel mb-6">
    {#each g.rows as row (row.key)}
      {@const shut = v.view_only || !!row.locked}
      <Line label={row.label} hint={row.hint} note={row.locked || row.note} guide={row.guide} standard={standard(row)}>
        {#snippet status()}
          {#if conf.place}
            {#if row.here}<b>Changed here</b><span>·</span><span>everywhere: {without(row)}</span><span>·</span><button disabled={shut} onclick={() => set(row.key, null)}>Use that</button>
            {:else if row.source === 'project'}<span title=".claude/settings.json, which goes into git">From the project's shared settings</span>{/if}
          {:else if row.here && !same(row)}<b>Changed</b><span>·</span><span>default: {standard(row)}</span><span>·</span><button disabled={shut} onclick={() => set(row.key, null)}>Reset</button>{/if}
        {/snippet}
        {#key conf.tick}
          {#if row.type === 'bool'}
            <Toggle checked={!!(row.value ?? row.default)} disabled={shut || conf.busy} label={row.label} onchange={on => set(row.key, on)} />
          {:else if row.type === 'choice'}
            <select class="field w-[210px]! min-h-[30px]! h-[30px]! py-0! text-[12.5px]!" aria-label={row.label} disabled={shut || conf.busy}
                    value={String(conf.place && !row.here ? '' : row.value ?? '')} onchange={e => choose(row, e.currentTarget.value)}>
              <option value="">{conf.place ? `Same as everywhere${row.base == null ? '' : ` (${named(row, row.base)})`}` : `Default (${standard(row)})`}</option>
              {#each row.options || [] as o (o.value)}<option value={String(o.value)}>{named(row, o.value)}</option>{/each}
            </select>
          {:else}
            <input class="field w-[210px]! min-h-[30px]! h-[30px]! py-0! text-[12.5px]!" aria-label={row.label} disabled={shut || conf.busy}
                   placeholder={conf.place && row.base ? String(row.base) : 'Not set'} value={conf.place && !row.here ? '' : row.value ?? ''} onchange={e => set(row.key, e.currentTarget.value.trim() || null)}>
          {/if}
        {/key}
      </Line>
    {/each}
  </div>
{/each}

{#if v.other.length}
  <div class="label">Also in the files</div>
  <p class="text-[12px] text-ink-4 mb-2">Shown, not changed here. Anything that looks like a key or a password is hidden.</p>
  <div class="panel">
    {#each v.other as o (o.file + o.key)}
      <details class="other">
        <summary>
          <Icon name="chevronRight" size={13} class="chev" />
          <span class="mono text-[12px] text-ink-1">{o.key}</span>
          <span class="flex-1 truncate text-[12px] text-ink-3">{o.about}</span>
          {#if conf.place}<span class="text-[11px] text-ink-4 shrink-0">{FILE[o.file]}</span>{/if}
          <button class="icon-btn icon-btn-sm" title="Copy" onclick={e => { e.preventDefault(); app.copyText(o.value, 'Copied.'); }}><Icon name="copy" size={12} /></button>
        </summary>
        {#if o.default || o.lines.length}
          <div class="plain">
            {#each o.lines as l}<div>{l.when}, it runs <span class="mono text-[11.5px] text-ink-1" dir="ltr">{l.runs}</span></div>{/each}
            {#if o.default}<div>Claude Code's default: <b>{o.default}</b></div>{/if}
          </div>
        {/if}
        <pre class="mono thin-scroll">{o.value}</pre>
      </details>
    {/each}
  </div>
{/if}

<style>
  .other { border-bottom: 1px solid rgb(var(--line)); }
  .other:last-child { border-bottom: 0; }
  .other summary { display: flex; align-items: center; gap: 10px; padding: 8px 12px; cursor: pointer; list-style: none; }
  .other summary :global(.chev) { transition: transform .12s; color: rgb(var(--text-4)); }
  .other[open] summary :global(.chev) { transform: rotate(90deg); }
  .plain { display: flex; flex-direction: column; gap: 4px; padding: 2px 16px 8px 35px; font-size: 12px; color: rgb(var(--text-3)); overflow-wrap: anywhere; }
  .plain b { color: rgb(var(--text-1)); font-weight: 600; }
  .other pre { margin: 0; padding: 4px 16px 12px 35px; max-height: 300px; overflow: auto; font-size: 11.5px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; color: rgb(var(--text-2)); }
</style>
