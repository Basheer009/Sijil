<!--
  Move a project, or copy what Claude knows about it to another folder (3.19).
  Two folders, a look at what would happen, then the doing: nothing changes
  before the last press. A folder that is gone was moved by hand: the same
  page then only points everything at its new place.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import { GET, POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { fmtDate, fmtFull, plural } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { shelf } from '../tools/store.svelte';

  interface Known { path: string; name: string; gone: boolean }
  interface Part { key: string; label: string; about: string; on: boolean; must: boolean; locked: string; warn: string }
  interface Plan { action: string; old: string; new: string; by_hand: boolean; ok: boolean; stops: string[]; notes: string[]; parts: Part[] }
  interface Mention { path: string; count: number; on: boolean; lines: { line: number; text: string }[] }
  interface Run { id: string; action: string; old: string; new: string; at: number; status: string; steps: { label: string; ok: boolean; said: string }[]; left: string[]; can_undo: boolean; can_return: boolean }

  let known = $state<Known[]>([]);
  let runs = $state<Run[]>([]);
  let action = $state<'move' | 'copy'>(shelf.given.action || 'move');
  let old = $state<string>(shelf.given.old || '');
  let to = $state<string>(shelf.given.new || '');
  let plan = $state<Plan | null>(null);
  let files = $state<Mention[] | null>(null);
  let cut = $state(false);
  let done = $state<Run | null>(null);
  let busy = $state<'' | 'look' | 'do'>('');
  const parts = new SvelteSet<string>();
  const picked = new SvelteSet<string>();
  const nl = String.fromCharCode(10);

  onMount(async () => {
    try {
      const [a, b] = await Promise.all([GET('/api/move/folders'), GET('/api/move/runs')]);
      known = a.items; runs = b.items;
    } catch (error) { app.fail(error); }
  });

  const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
  const gone = $derived(known.some(k => k.gone && same(k.path, old)));
  const slash = $derived(old.includes('/') && !old.includes('\\') ? '/' : '\\');
  const nameOf = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() || '';

  /** What was looked at is not what is asked any more. */
  function forget() { plan = null; files = null; done = null; parts.clear(); picked.clear(); }

  async function browse(which: 'old' | 'to') {
    try {
      const { path } = await POST('/api/pick-folder', {});
      if (!path) return;
      forget();
      if (which === 'old') old = path;
      // A folder that moves goes *into* the one picked, under its own name.
      else to = action === 'move' && !gone && old ? path.replace(/[\\/]$/, '') + slash + nameOf(old) : path;
    } catch (error) { app.fail(error); }
  }

  async function look() {
    forget();
    busy = 'look';
    const asked = { action, old, new: to };
    try {
      const p: Plan = await POST('/api/move/plan', asked);
      plan = p;
      parts.clear();
      for (const x of p.parts) if (x.on) parts.add(x.key);
      if (p.ok && action === 'move') {
        const m = await POST('/api/move/mentions', asked);
        if (plan !== p && plan?.old !== p.old) return;
        files = m.items; cut = m.cut;
        picked.clear();
        for (const f of m.items) if (f.on) picked.add(f.path);
      }
    } catch (error) { app.fail(error); } finally { busy = ''; }
  }

  const verb = $derived(!plan ? '' : plan.action === 'copy' ? 'Copy it' : plan.by_hand ? 'Point everything at the new place' : 'Move the project');

  async function go() {
    if (!plan) return;
    const p = plan;
    const what = p.parts.filter(x => x.must || parts.has(x.key));
    const lines = [...what.map(x => `•  ${x.label}`), ...(picked.size ? [`•  The path, in ${plural(picked.size, 'file')}`] : [])];
    const warns = what.map(x => x.warn).filter(Boolean);
    if (!confirm([`${verb}?`, `${p.old}${nl}to ${p.new}`, lines.join(nl), ...warns].join(nl + nl))) return;
    busy = 'do';
    try {
      done = await POST('/api/move/apply', { action: p.action, old: p.old, new: p.new, parts: [...parts], files: [...picked] });
      plan = null; files = null;
      await after();
    } catch (error) { app.fail(error); } finally { busy = ''; }
  }

  async function after() {
    const [a, b] = await Promise.all([GET('/api/move/folders'), GET('/api/move/runs'), app.refreshProjects(), app.loadOverview()]);
    known = a.items; runs = b.items;
  }

  async function undo(r: Run) {
    if (!confirm(`Take this copy back?${nl}${nl}What was copied to ${r.new} is removed. A conversation that went on there stays.`)) return;
    busy = 'do';
    try {
      const { left } = await POST(`/api/move/runs/${r.id}/undo`);
      app.say(left.length ? left.join(' ') : 'Taken back.', left.length ? 'amber' : 'sage');
      if (done?.id === r.id) done = null;
      await after();
    } catch (error) { app.fail(error); } finally { busy = ''; }
  }
  /** The same page, the other way round: looked at first, like any move. */
  function back(r: Run) { action = 'move'; old = r.new; to = r.old; look(); }
  const flip = (set: SvelteSet<string>, key: string) => { if (set.has(key)) set.delete(key); else set.add(key); };
</script>

<div class="panel px-5 py-5">
  <div class="seg mb-4">
    <button class:is-on={action === 'move'} aria-pressed={action === 'move'} onclick={() => { action = 'move'; forget(); }}>Move the project</button>
    <button class:is-on={action === 'copy'} aria-pressed={action === 'copy'} onclick={() => { action = 'copy'; forget(); }}>Copy what Claude knows</button>
  </div>
  {#if action === 'copy'}
    <p class="text-[12.5px] text-ink-3 mb-4 leading-relaxed">For working on it from another folder, the one above it say. The project's files stay where they are, and so does everything Claude has there now. It can be taken back.</p>
  {/if}
  <form class="grid gap-3" onsubmit={e => { e.preventDefault(); look(); }}>
    <label class="line">
      <span>{action === 'copy' ? 'From' : gone ? 'It was in' : 'The folder'}</span>
      <input class="field mono text-[12px]!" list="known-folders" placeholder="Choose a project's folder" bind:value={old} oninput={forget} spellcheck="false">
      <button type="button" class="btn" onclick={() => browse('old')}>Browse…</button>
    </label>
    <label class="line">
      <span>{action === 'copy' ? 'To' : gone ? 'It is now in' : 'Its new place'}</span>
      <input class="field mono text-[12px]!" placeholder={gone ? 'The folder, where it is now' : 'The whole path, its new name included'} bind:value={to} oninput={forget} spellcheck="false">
      <button type="button" class="btn" onclick={() => browse('to')}>Browse…</button>
    </label>
    <datalist id="known-folders">
      {#each known as k (k.path)}<option value={k.path}>{k.name}{k.gone ? ' - not there any more' : ''}</option>{/each}
    </datalist>
    <div class="flex items-center gap-3">
      <button class="btn" class:btn-accent={!plan?.ok} disabled={!old.trim() || !to.trim() || !!busy}>
        {#if busy === 'look'}<span class="spinner spinner-sm"></span>{/if}See what happens
      </button>
      <span class="text-[12px] text-ink-4">{gone && action === 'move' ? 'That folder is not there any more: if you moved it yourself, say where it is now.' : 'This only looks. Nothing changes yet.'}</span>
    </div>
  </form>
</div>

{#if plan}
  <div class="panel px-5 py-4 mt-4">
    {#each plan.stops as s (s)}
      <div class="flex gap-2.5 py-1.5 text-[13px] text-ink-1 leading-relaxed"><span class="mark is-bad"></span><span class="min-w-0 break-words">{s}</span></div>
    {/each}
    {#if plan.ok}
      {#each plan.parts as p (p.key)}
        <label class="part" class:opacity-60={!!p.locked}>
          <input type="checkbox" class="mt-[3px] shrink-0" checked={p.must || parts.has(p.key)} disabled={p.must || !!p.locked || !!busy} onchange={() => flip(parts, p.key)}>
          <span class="min-w-0">
            <span class="block text-[13px] text-ink-1">{p.label}</span>
            <span class="block text-[12.5px] text-ink-3 leading-relaxed break-words">{p.about}</span>
            {#if p.locked}<span class="block text-[12.5px] text-ink-3">{p.locked}</span>
            {:else if p.warn}<span class="block text-[12.5px] text-tone-amber">{p.warn}</span>{/if}
          </span>
        </label>
      {/each}
      {#each plan.notes as n (n)}<p class="text-[12.5px] text-ink-3 py-1">{n}</p>{/each}
      {#if plan.action === 'move'}
        {#if files === null}
          {#if busy === 'look'}<div class="flex items-center gap-2 py-2 text-[12.5px] text-ink-4"><span class="spinner spinner-sm"></span>Looking for files that mention the folder…</div>{/if}
        {:else if files.length}
          <div class="label mt-3">Files that mention the folder</div>
          <p class="text-[12.5px] text-ink-3 mt-1 mb-2">The path is changed in the ticked ones. Other projects' files start unticked.{cut ? ' There were too many to read them all.' : ''}</p>
          <div class="files thin-scroll">
            {#each files as f (f.path)}
              <label class="file">
                <input type="checkbox" class="mt-[3px] shrink-0" checked={picked.has(f.path)} disabled={!!busy} onchange={() => flip(picked, f.path)}>
                <span class="min-w-0">
                  <span class="block mono text-[11.5px] text-ink-2 break-all">{f.path}</span>
                  {#each f.lines as l (l.line)}<span class="block text-[11.5px] text-ink-4 truncate" title={l.text}>{l.line}: {l.text}</span>{/each}
                </span>
                <span class="ms-auto text-[11.5px] text-ink-4 shrink-0">{plural(f.count, 'time')}</span>
              </label>
            {/each}
          </div>
        {/if}
      {/if}
      <div class="flex items-center gap-3 pt-4">
        <button class="btn btn-accent" disabled={!!busy || (plan.action === 'copy' && !parts.size)} onclick={go}>
          {#if busy === 'do'}<span class="spinner spinner-sm"></span>{/if}{verb}…
        </button>
        <span class="text-[12px] text-ink-4">{busy === 'do' ? 'Working. Leave Sijil open.' : 'You are asked once more. Every file is copied before it is changed.'}</span>
      </div>
    {/if}
  </div>
{/if}

{#if done}
  <div class="panel px-5 py-4 mt-4">
    <div class="flex items-center gap-2.5 text-[13.5px] font-semibold text-ink-1">
      <Icon name={done.status === 'done' ? 'check' : 'bell'} size={16} class={done.status === 'done' ? 'text-tone-sage' : 'text-tone-amber'} />
      {done.status === 'done' ? 'Done' : 'It stopped before the end'}
    </div>
    {@render steps(done)}
    {#if done.status !== 'done' && done.steps.length > 1}
      <p class="text-[12.5px] text-ink-3 mt-2">What is listed first is done. Put the last one right, then press <b>See what happens</b> again: it goes on from there.</p>
    {/if}
  </div>
{/if}

{#if runs.length}
  <div class="label mt-8 mb-2">Earlier</div>
  <div class="panel overflow-hidden">
    {#each runs as r (r.id)}
      <div class="run">
        <div class="min-w-0 flex-1">
          <div class="text-[13px] text-ink-1">{r.action === 'copy' ? 'Copied' : 'Moved'} {nameOf(r.old)}{r.status === 'undone' ? ', then taken back' : r.status === 'done' ? '' : ', but it stopped before the end'}</div>
          <div class="mono text-[11px] text-ink-4 break-all">{r.old} → {r.new}</div>
        </div>
        <span class="text-[12px] text-ink-4 shrink-0" title={fmtFull(r.at)}>{fmtDate(r.at)}</span>
        {#if r.can_undo}<button class="btn btn-sm" disabled={!!busy} onclick={() => undo(r)}>Take back…</button>{/if}
        {#if r.can_return}<button class="btn btn-sm" disabled={!!busy} onclick={() => back(r)}>Move back…</button>{/if}
      </div>
    {/each}
  </div>
{/if}

{#snippet steps(r: Run)}
  {#each r.steps as s (s.label)}
    <div class="flex gap-2.5 py-1 text-[12.5px] leading-relaxed"><span class="mark" class:is-ok={s.ok} class:is-bad={!s.ok}></span><span class="min-w-0 break-words"><span class="text-ink-1">{s.label}:</span> <span class="text-ink-3">{s.said}</span></span></div>
  {/each}
  {#each r.left || [] as l (l)}<div class="flex gap-2.5 py-1 text-[12.5px] text-tone-amber"><span class="mark"></span>{l}</div>{/each}
{/snippet}

<style>
  .line { display: grid; grid-template-columns: 96px minmax(0, 1fr) auto; align-items: center; gap: 12px; font-size: 13px; color: rgb(var(--text-2)); }
  .part { display: flex; gap: 12px; padding: 7px 0; cursor: pointer; }
  .files { max-height: 300px; overflow-y: auto; border: 1px solid rgb(var(--line)); border-radius: 10px; background: rgb(var(--surface-0)); }
  .file { display: flex; gap: 11px; padding: 7px 12px; border-bottom: 1px solid rgb(var(--line)); cursor: pointer; }
  .file:last-child { border-bottom: 0; }
  .run { display: flex; align-items: center; gap: 12px; padding: 10px 16px; border-bottom: 1px solid rgb(var(--line)); }
  .run:last-child { border-bottom: 0; }
  .mark { width: 7px; height: 7px; margin-top: 7px; border-radius: 99px; flex: none; background: rgb(var(--c-amber)); }
  .mark.is-bad { background: rgb(var(--c-rose)); }
  .mark.is-ok { background: rgb(var(--c-sage)); }
</style>
