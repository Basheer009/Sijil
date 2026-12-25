<!-- Folders that were moved or deleted (3.15; one at a time since 3.16). Each
     opens to what Claude Code, claude-mem and Sijil still keep about it, to
     look through; what goes is ticked there, part by part, and confirmed. -->
<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import { slide } from 'svelte/transition';
  import { GET, POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { dirOf, fmtBytes, fmtDate, fmtFull, fmtNum, plural } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { shelf } from '../tools/store.svelte';

  interface Item { path: string; claude: boolean; sessions: number; memory: number; noted: number; away: boolean; linked: boolean; project: string }
  interface Piece { title: string; at: number; note: string; text?: string }
  interface Part { key: string; owner: string; label: string; about: string; count: number; unit?: string; bytes?: number;
                   items: Piece[]; more: number; warn: string; locked: string; note?: string }

  let items = $state<Item[] | null>(null);
  let open = $state('');
  let parts = $state<Part[] | null>(null);
  let busy = $state(false);
  let list: HTMLElement | undefined = $state();
  const ticked = new SvelteSet<string>();
  const shown = new SvelteSet<string>();
  const read = new SvelteSet<string>();

  onMount(async () => {
    try { items = (await GET('/api/claude/gone')).items; } catch (error) { items = []; app.fail(error); }
    const asked = items?.find(i => i.path === shelf.given.path);
    if (asked && !asked.away) look(asked);
  });

  function fresh(of: Part[] | null) { parts = of; ticked.clear(); shown.clear(); read.clear(); }
  async function look(g: Item) {
    if (busy) return;
    if (open === g.path) { open = ''; return; }
    open = g.path; fresh(null);
    try {
      const answer = await GET(`/api/claude/gone/parts?path=${encodeURIComponent(g.path)}`);
      if (open !== g.path) return;
      parts = answer.parts;
      await tick();
      list?.querySelector('.is-open')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    } catch (error) { if (open === g.path) open = ''; app.fail(error); }
  }

  // The whole project takes its sessions and its links along.
  const within = (p: Part) => ticked.has('project') && (p.key === 'turns' || p.key === 'link');
  const chosen = $derived((parts || []).filter(p => !p.locked && (ticked.has(p.key) || within(p))));
  const owners = $derived([...new Set((parts || []).map(p => p.owner))]);
  const flip = (set: SvelteSet<string>, key: string) => { if (set.has(key)) set.delete(key); else set.add(key); };
  const amount = (p: Part) => [p.count && p.unit !== undefined ? plural(p.count, p.unit) : p.count ? fmtNum(p.count) : '', p.bytes && fmtBytes(p.bytes)].filter(Boolean).join(' · ');

  async function clean(g: Item) {
    const of = chosen;
    const lines = of.map(p => `•  ${p.owner}: ${p.label}${amount(p) ? ` (${amount(p)})` : ''}`);
    const warns = of.map(p => p.warn).filter(Boolean);
    const text = [`Delete this for good?`, g.path, lines.join(String.fromCharCode(10)), ...warns].join(String.fromCharCode(10, 10));
    if (!confirm(text)) return;
    busy = true;
    try {
      const r = await POST('/api/claude/gone/clean', { path: g.path, parts: of.map(p => p.key) });
      items = r.items;
      if ((items || []).some(i => i.path === g.path)) fresh(r.parts); else { open = ''; fresh(null); }
      if (r.problems.length) app.say(r.problems.join(' '), 'amber');
      else app.say('Deleted.', 'sage');
      app.refreshProjects(); app.loadOverview();
    } catch (error) { app.fail(error); }
    finally { busy = false; }
  }

  const about = (g: Item) => [
    g.sessions && plural(g.sessions, 'conversation'),
    g.memory && plural(g.memory, 'memory file'),
    g.noted && `${plural(g.noted, 'note')} in claude-mem`,
    g.linked && `linked to ${g.project || 'a project'}`,
  ].filter(Boolean).join(' · ') || 'Claude Code remembers the folder, and nothing more';
</script>

{#if items === null}
  <div class="skeleton h-[160px]"></div>
{:else if !items.length}
  <div class="empty py-14!">
    <div class="badge w-11! h-11!"><Icon name="check" size={20} /></div>
    <div class="text-[13px] font-semibold text-ink-1">Nothing to clean up</div>
    <div class="text-[12px]">Every folder Claude Code and Sijil know is still there.</div>
  </div>
{:else}
  <div class="panel overflow-hidden" bind:this={list}>
    {#each items as g (g.path)}
      <div class="folder" class:is-open={open === g.path}>
        <button class="head" disabled={g.away || busy} aria-expanded={open === g.path} onclick={() => look(g)}>
          <Icon name="chevronRight" size={13} class="turn mt-[3px] shrink-0 text-ink-4" />
          <span class="min-w-0 flex-1">
            <span class="block mono text-[12px] text-ink-1 break-all">{g.path}</span>
            <span class="block text-[12px] text-ink-3 mt-0.5">{g.away ? 'Its drive is not connected, so it may not be gone.' : about(g)}</span>
          </span>
          {#if !g.away}<span class="text-[12px] text-ink-3 shrink-0 mt-[1px]">{open === g.path ? 'Close' : 'Look inside'}</span>{/if}
        </button>
        {#if open === g.path}
          <div class="inside" transition:slide={{ duration: 140 }}>
            {#if !parts}
              <div class="skeleton h-[90px]"></div>
            {:else}
              {#each owners as owner (owner)}
                <div class="label mt-1">{owner}</div>
                <div class="flex flex-col mb-3">
                  {#each parts.filter(p => p.owner === owner) as p (p.key)}
                    <div class="part">
                      <label class="flex items-start gap-3 min-w-0 flex-1" class:opacity-60={!!p.locked}>
                        <input type="checkbox" class="mt-[5px] shrink-0" checked={!p.locked && (ticked.has(p.key) || within(p))}
                               disabled={!!p.locked || busy || within(p)} onchange={() => flip(ticked, p.key)}>
                        <span class="min-w-0">
                          <span class="text-[13px] text-ink-1">{p.label}</span>{#if amount(p)}<span class="text-[12px] text-ink-4 ms-2">{amount(p)}</span>{/if}
                          <span class="block text-[12px] text-ink-3 leading-[1.5]">{p.about}{p.note ? ` ${p.note}` : ''}</span>
                          {#if p.locked}<span class="block text-[12px] text-ink-3">{p.locked}</span>
                          {:else if p.warn}<span class="block text-[12px] text-tone-amber">{p.warn}</span>{/if}
                        </span>
                      </label>
                      {#if p.items.length}
                        <button class="btn btn-sm shrink-0" aria-expanded={shown.has(p.key)} onclick={() => flip(shown, p.key)}>{shown.has(p.key) ? 'Hide' : 'Preview'}</button>
                      {/if}
                    </div>
                    {#if shown.has(p.key)}
                      <div class="pieces scroll-thin">
                        {#each p.items as it, i (i)}
                          {@const key = `${p.key}:${i}`}
                          <svelte:element this={it.text ? 'button' : 'div'} class="piece" class:can={!!it.text} role={it.text ? 'button' : undefined}
                                          onclick={it.text ? () => flip(read, key) : undefined}>
                            <span class="min-w-0 flex-1 truncate" dir={dirOf(it.title)} title={it.title}>{it.title}</span>
                            {#if it.note}<span class="text-ink-4 shrink-0">{it.note}</span>{/if}
                            {#if it.at}<span class="text-ink-4 shrink-0 w-[76px] text-end" title={fmtFull(it.at)}>{fmtDate(it.at)}</span>{/if}
                          </svelte:element>
                          {#if it.text && read.has(key)}<pre class="text" dir={dirOf(it.text)}>{it.text}</pre>{/if}
                        {/each}
                        {#if p.more}<div class="piece text-ink-4">and {fmtNum(p.more)} more</div>{/if}
                      </div>
                    {/if}
                  {/each}
                </div>
              {/each}
              <div class="flex items-center gap-3 pt-1">
                <button class="btn btn-sm btn-danger" disabled={!chosen.length || busy} onclick={() => clean(g)}>
                  {#if busy}<span class="spinner spinner-sm"></span>{:else}<Icon name="trash" size={13} />{/if}Delete what is ticked…
                </button>
                <button class="btn btn-sm" disabled={busy} title="The folder is somewhere else now: point everything at its new place"
                        onclick={() => app.act('openTool', 'move', { old: g.path })}><Icon name="move" size={13} />It moved…</button>
                <span class="text-[12px] text-ink-4">{chosen.length ? 'You are asked once more before anything goes.' : 'Nothing is ticked.'}</span>
              </div>
            {/if}
          </div>
        {/if}
      </div>
    {/each}
  </div>
{/if}

<style>
  .folder { border-bottom: 1px solid rgb(var(--line)); }
  .folder:last-child { border-bottom: 0; }
  .head { display: flex; align-items: flex-start; gap: 11px; width: 100%; padding: 11px 16px; text-align: start; }
  .head:not(:disabled):hover { background: rgb(var(--surface-2)); }
  .head:disabled { cursor: default; opacity: .65; }
  .head :global(.turn) { transition: transform .14s ease; }
  .is-open .head :global(.turn) { transform: rotate(90deg); }
  .inside { padding: 4px 16px 16px 40px; }
  .part { display: flex; align-items: flex-start; gap: 12px; padding: 8px 0; }
  .part label { cursor: pointer; }
  .pieces { max-height: 260px; overflow-y: auto; margin: 2px 0 8px 25px; border: 1px solid rgb(var(--line)); border-radius: 10px; background: rgb(var(--surface-0)); }
  .piece { display: flex; gap: 12px; width: 100%; padding: 5px 11px; font-size: 12px; text-align: start; color: rgb(var(--text-2)); }
  .piece.can { cursor: pointer; }
  .piece.can:hover { background: rgb(var(--surface-2)); color: rgb(var(--text-1)); }
  .text { margin: 0; padding: 8px 12px 10px; font-size: 11.5px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; color: rgb(var(--text-2)); background: rgb(var(--surface-1)); border-block: 1px solid rgb(var(--line)); }
</style>
