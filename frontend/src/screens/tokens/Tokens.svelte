<!--
  Token use (3.20): the headline numbers, what would make sessions lighter,
  the tokens of each day, and where they went - by model, by project or by
  session - beside what every session here loads before the first word.

  Every figure of money is what the same work would cost on Anthropic's API:
  the one measure that puts a token read again from the cache and a token
  written on one scale. The page says so where the number stands.
-->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { dirOf, fmtDate, fmtNum, fmtTokens, fmtUsd, modelName, plural, shortPath } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { RANGES, tokens, type Advice, type Part } from './store.svelte';

  /** `head`: what the page around it puts at the end of the first row. */
  let { head }: { head?: Snippet } = $props();

  const data = $derived(tokens.data);
  const total = $derived(data?.total);
  const span = $derived(tokens.days ? `the last ${tokens.days} days` : 'all Sijil knows of');

  // Sessions from before 3.20 are being counted: the numbers fill in.
  $effect(() => {
    if (!data?.counting) return;
    const timer = setTimeout(() => tokens.load({ quiet: true }), 2500);
    return () => clearTimeout(timer);
  });

  /** Against as long before it, when Sijil was counting then. */
  const change = $derived.by(() => {
    const before = data?.before?.tokens;
    if (!before || !total) return '';
    const pct = Math.round(((total.tokens - before) / before) * 100);
    if (Math.abs(pct) < 5) return `about the same as the ${tokens.days} days before`;
    return `${pct > 0 ? '+' : ''}${fmtNum(pct)}% on the ${tokens.days} days before`;
  });

  const top = (rows: { cost: number; tokens: number }[]) => Math.max(1e-9, ...rows.map(r => r.cost));
  const width = (r: { cost: number }, rows: any[]) => Math.round((r.cost / top(rows)) * 100);
  /** No price for any of it: a dash, not a zero. */
  const price = (r: { cost: number }) => (r.cost ? fmtUsd(r.cost) : '–');

  const openSession = (s: any) => app.act('showSession', s.project_id, s.session_id);

  /* ── what would make it lighter ─────────────────────────────────────── */
  /** With every project on one line, the numbers are those of the one it
   *  weighs most in. */
  const where = (a: Advice) => (!a.project ? '' : (a.projects || 1) > 1
    ? `Most in ${a.project}, one of ${fmtNum(a.projects)} projects like it: ` : `In ${a.project}: `);

  function words(a: Advice): { title: string; text: string } {
    const size = `${a.project ? 'about' : 'About'} ${fmtTokens(a.tokens)} tokens`;
    switch (a.key) {
      case 'context': return {
        title: 'Long conversations',
        text: `${where(a)}Claude had about ${fmtTokens(a.tokens)} tokens in front of it at each step on average${a.peak ? `, ${fmtTokens(a.peak)} at the most` : ''}, and reads all of it again at every step. A new session for each piece of work, or /compact when one part is done, keeps it short.`,
      };
      case 'file': return {
        title: `A long ${shortPath(a.name)}`,
        text: `${where(a)}${size}, loaded at every start and kept in front of Claude at every step. Leave in it what every session needs, and move the rest to files Claude opens when a task calls for them.`,
      };
      case 'skills': return {
        title: `${fmtNum(a.n)} skills`,
        text: `${where(a)}${size} at every start, a line for each skill so Claude knows it is there. Switch off the ones you do not use.`,
      };
      case 'agents': return {
        title: `${fmtNum(a.n)} agents`,
        text: `${where(a)}${size} at every start, a line for each agent. Remove the ones you do not use.`,
      };
      case 'mcp': return {
        title: 'What MCP servers say at the start',
        text: `${where(a)}${size}, the most from ${a.name || 'one of them'}. Switch off the servers this work does not need.`,
      };
      default: return {
        title: 'What hooks add at the start',
        text: `${where(a)}${size}. A plugin usually puts it there: its own settings may make it shorter.`,
      };
    }
  }

  const FIX: Record<Advice['key'], { label: string; run: (a: Advice) => void }> = {
    context: { label: 'Context size…', run: () => settings('settings') },
    file: { label: 'Read it', run: a => openFile(a.name || '') },
    skills: { label: 'Skills…', run: () => settings('skills') },
    agents: { label: 'Agents…', run: () => settings('skills') },
    mcp: { label: 'MCP servers…', run: () => settings('mcp') },
    hooks: { label: 'Plugins…', run: () => settings('plugins') },
  };
  const settings = (section: string) => app.act('claudeSettings', !tokens.all, section);
  const openFile = (path: string) => app.openItem('file', { path, name: shortPath(path), label: shortPath(path), group: '' });
  const share = (n: number) => (n < 0.01 ? 'under 1%' : `about ${Math.round(n * 100)}%`);

  /* ── what loads at the start ────────────────────────────────────────── */
  function part(p: Part & { inside?: Part[] }): { label: string; note: string; run?: () => void } {
    const list = (p.inside || []).map(x => `${x.name || 'unnamed'}: ${fmtTokens(x.tokens)}`).join(', ');
    switch (p.kind) {
      case 'file': return { label: shortPath(p.name), note: p.name, run: () => openFile(p.name) };
      case 'skills': return { label: plural(p.n, 'skill'), note: 'A line for each, so Claude knows when to use it', run: () => settings('skills') };
      case 'agents': return { label: plural(p.n, 'agent'), note: 'A line for each one it can start', run: () => settings('skills') };
      case 'tools': return { label: plural(p.n, 'tool name'), note: 'Of tools Claude loads only when it needs them', run: () => settings('mcp') };
      case 'mcp': return { label: plural(p.n, 'MCP server'), note: `What each says about itself - ${list}`, run: () => settings('mcp') };
      case 'hooks': return { label: 'Hooks', note: `Text a hook adds - ${list}`, run: () => settings('plugins') };
      case 'prompt': return { label: 'Your first message', note: 'With what Claude Code adds to it' };
      default: return { label: 'Claude Code itself', note: 'Its own instructions and tools, and what its log does not name' };
    }
  }
</script>

<div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
  <div class="dash mx-auto px-6 py-6 flex flex-col gap-5" aria-busy={tokens.loading}>
    <div class="flex items-center gap-3 text-[12px] text-ink-4">
      <div class="seg" role="group" aria-label="How far back">
        {#each RANGES as r (r.days)}
          <button class:is-on={tokens.days === r.days} aria-pressed={tokens.days === r.days} onclick={() => tokens.setDays(r.days)}>{r.label}</button>
        {/each}
      </div>
      {#if tokens.loading && data}<span class="spinner"></span>{/if}
      {#if data?.counting?.total}
        <span class="flex items-center gap-2"><span class="spinner"></span>Counting older sessions: {fmtNum(data.counting.done)} of {fmtNum(data.counting.total)}</span>
      {:else if data?.since && !tokens.days}
        <span>since {new Date(`${data.since}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}, the oldest log Sijil has read</span>
      {/if}
      <span class="flex-1"></span>
      {@render head?.()}
    </div>

    {#if !data}
      <div class="dash-tiles">{#each Array(5) as _, i (i)}<div class="skeleton h-[104px]"></div>{/each}</div>
      <div class="skeleton h-[220px]"></div>
    {:else if !total?.calls}
      <div class="dash-card dash-empty">No tokens counted in {span}. {tokens.days ? 'Try a longer time.' : 'They come with the first session Sijil reads.'}</div>
    {:else}
      <div class="dash-tiles">
        <div class="dash-tile">
          <div class="dash-label">Tokens</div>
          <div class="dash-value tabular-nums" title={fmtNum(total.tokens)}>{fmtTokens(total.tokens)}</div>
          <div class="dash-sub">{fmtTokens(total.output)} of them written by Claude</div>
          {#if change}<div class="dash-sub">{change}</div>{/if}
        </div>
        <div class="dash-tile">
          <div class="dash-label">On the API it would cost</div>
          <div class="dash-value tabular-nums">{price(total)}</div>
          <div class="dash-sub">An estimate. A subscription is not billed by the token.</div>
        </div>
        <div class="dash-tile">
          <div class="dash-label">In front of Claude at each step</div>
          <div class="dash-value tabular-nums">{fmtTokens(total.context)}</div>
          <div class="dash-sub">tokens on average, {fmtTokens(total.peak)} at the most</div>
        </div>
        {#if tokens.all}
          <div class="dash-tile">
            <div class="dash-label">Sessions</div>
            <div class="dash-value tabular-nums">{fmtNum(data.sessions_total)}</div>
            <div class="dash-sub">in {plural(data.projects?.length || 0, 'project')}, {fmtNum(total.calls)} steps</div>
          </div>
        {:else}
          <div class="dash-tile">
            <div class="dash-label">Loaded at every start</div>
            <div class="dash-value tabular-nums">{data.start ? fmtTokens(data.start.total) : '–'}</div>
            <div class="dash-sub">tokens before the first answer</div>
          </div>
        {/if}
        <div class="dash-tile">
          <div class="dash-label">By agents</div>
          <div class="dash-value tabular-nums">{total.cost ? Math.round((total.agents_cost / total.cost) * 100) : 0}%</div>
          <div class="dash-sub">of the cost, by agents Claude started</div>
        </div>
      </div>

      {#if data.advice.length}
        <div class="dash-card">
          <div class="dash-head"><span>What would make it lighter</span><span class="dash-hint">could save, of the cost</span></div>
          <div class="flex flex-col">
            {#each data.advice as a (a.key + (a.name || ''))}
              {@const w = words(a)}
              <div class="tok-advice">
                <div class="min-w-0">
                  <div class="text-[13px] font-semibold text-ink-1">{w.title}</div>
                  <div class="text-[12.5px] text-ink-3 leading-relaxed">{w.text}</div>
                </div>
                <span class="tabular-nums text-[12.5px] font-semibold text-ink-2 whitespace-nowrap text-end" title="Roughly, over {span}">{share(a.share)}</span>
                <button class="btn btn-sm justify-self-end" onclick={() => FIX[a.key].run(a)}>{FIX[a.key].label}</button>
              </div>
            {/each}
          </div>
        </div>
      {/if}

      <div class="dash-row">
        <div class="dash-card dash-wide">
          <div class="dash-head">
            <span>Tokens a day</span>
            <span class="dash-hint">fullest day <span class="tabular-nums">{fmtTokens(Math.max(...data.days.map(d => d.tokens)))}</span></span>
          </div>
          <div class="dash-bars" role="img" aria-label="Tokens a day over {span}, at most {fmtTokens(Math.max(...data.days.map(d => d.tokens)))}">
            {#each tokens.bars as d (d.day)}
              <div class="dash-bar" class:is-today={d.today} class:is-weekend={d.weekend}>
                <div class="dash-fill" style:height="{d.h}%"></div>
                <div class="dash-tip">
                  <b>{d.label}</b>
                  <span>{fmtTokens(d.tokens)} tokens, {fmtTokens(d.output)} written</span>
                  <span>{fmtNum(d.calls)} step{d.calls === 1 ? '' : 's'}{d.cost ? ` · ${fmtUsd(d.cost)}` : ''}</span>
                </div>
              </div>
            {/each}
          </div>
          <div class="dash-axis">
            {#each tokens.bars as d (d.day)}<span>{d.tick ? (d.today ? 'Today' : d.short) : ''}</span>{/each}
          </div>
        </div>

        <div class="dash-card">
          <div class="dash-head"><span>Models</span></div>
          <div class="tok-table tok-models">
            <div class="tok-row tok-cols"><span>Model</span><span></span><span>Tokens</span><span>Cost</span></div>
            {#each data.models as m (m.model)}
              <div class="tok-row" title="{m.model}: {fmtNum(m.calls)} steps, {fmtTokens(m.context)} tokens in front of it at each">
                <span class="truncate">{modelName(m.model)}</span>
                <span class="dash-meter"><span style:width="{width(m, data.models)}%"></span></span>
                <span>{fmtTokens(m.tokens)}</span>
                <span class="is-main">{price(m)}</span>
              </div>
            {/each}
          </div>
        </div>
      </div>

      <div class="tok-halves">
        {#if data.projects}
          <div class="dash-card">
            <div class="dash-head"><span>Projects</span><span class="dash-hint tabular-nums">{fmtNum(data.projects.length)}</span></div>
            <div class="tok-table tok-projects dash-scroll thin-scroll">
              <div class="tok-row tok-cols"><span>Project</span><span></span><span title="Loaded at every start">Start</span><span title="In front of Claude at each step, on average">Context</span><span>Tokens</span><span>Cost</span></div>
              {#each data.projects as p (p.id)}
                <button class="tok-row" style:--c="var(--c-{p.color})" onclick={() => app.act('openTokens', p.id)}
                        title="{p.name}: {plural(p.sessions, 'session')}, {fmtNum(p.calls)} steps - open its own">
                  <span class="flex items-center gap-2.5 min-w-0"><span class="dot"></span><span class="truncate">{p.name}</span></span>
                  <span class="dash-meter"><span style:width="{width(p, data.projects)}%"></span></span>
                  <span>{p.start ? fmtTokens(p.start) : '–'}</span>
                  <span>{fmtTokens(p.context)}</span>
                  <span>{fmtTokens(p.tokens)}</span>
                  <span class="is-main">{price(p)}</span>
                </button>
              {/each}
            </div>
          </div>
        {:else if data.start}
          <div class="dash-card">
            <div class="dash-head">
              <span>Loaded at every start</span>
              <span class="dash-hint" title="The session that started last here">as of {fmtDate(data.start.at)}</span>
            </div>
            <div class="tok-table tok-start">
              {#each tokens.start as p (p.kind + p.name)}
                {@const w = part(p)}
                <svelte:element this={w.run ? 'button' : 'div'} class="tok-row" role={w.run ? 'button' : undefined} onclick={w.run} title={w.note}>
                  <span class="min-w-0">
                    <span class="block truncate">{w.label}</span>
                    <span class="block truncate text-[11px] text-ink-4" dir="ltr">{w.note}</span>
                  </span>
                  <span class="dash-meter"><span style:width="{Math.max(1, Math.round((p.tokens / data.start.total) * 100))}%"></span></span>
                  <span class="is-main">{fmtTokens(p.tokens)}</span>
                </svelte:element>
              {/each}
            </div>
            <div class="dash-sub mt-2">The total is measured; the parts are worked out from their length. All of it is read again at every step.</div>
          </div>
        {/if}

        <div class="dash-card">
          <div class="dash-head">
            <span>{data.sessions_total > data.sessions.length ? 'The heaviest sessions' : 'Sessions'}</span>
            <span class="dash-hint tabular-nums">{data.sessions_total > data.sessions.length ? `${data.sessions.length} of ${fmtNum(data.sessions_total)}` : fmtNum(data.sessions_total)}</span>
          </div>
          <div class="tok-table tok-sessions dash-scroll thin-scroll">
            <div class="tok-row tok-cols"><span>Session</span><span title="In front of Claude at each step, on average">Context</span><span>Tokens</span><span>Cost</span></div>
            {#each data.sessions as x (x.session_id)}
              {@const p = data.projects?.find(q => q.id === x.project_id)}
              <button class="tok-row" onclick={() => openSession(x)} title="{x.title || 'A Claude session'} - its turns">
                <span class="min-w-0">
                  <span class="block truncate" dir={dirOf(x.title)}>{x.title || 'Untitled session'}</span>
                  <span class="flex items-center gap-1.5 text-[11px] text-ink-4 min-w-0">
                    {#if p}<span class="home-place text-[11px]! min-w-0" style:--c="var(--c-{p.color})"><span class="dot"></span><span class="truncate">{p.name}</span></span><span>·</span>{/if}
                    <span class="whitespace-nowrap">{modelName(x.model)}</span><span>·</span><span class="whitespace-nowrap">{fmtDate(x.ended_at)}</span>
                  </span>
                </span>
                <span>{fmtTokens(x.context)}</span>
                <span>{fmtTokens(x.tokens)}</span>
                <span class="is-main">{price(x)}</span>
              </button>
            {/each}
          </div>
        </div>
      </div>

      <p class="text-[11.5px] text-ink-4 leading-relaxed max-w-[92ch] m-0">
        Counted from Claude Code's own logs on this computer: each answer once, also when a conversation was copied or forked, and with the agents it started.
        Most tokens are the same conversation read again at each step, which costs a small part of the full price.
        Costs use Anthropic's list prices of {new Date(`${data.priced_on}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}.
        {#if total.unpriced}{plural(total.unpriced, 'step')} by a model Sijil has no price for {total.unpriced === 1 ? 'is' : 'are'} not in them.{/if}
      </p>
    {/if}
  </div>
</div>
