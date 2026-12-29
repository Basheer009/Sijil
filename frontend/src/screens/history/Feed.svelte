<!--
  The Sessions tab (History until 3.16): a project's turns, newest first,
  in the Claude sessions they belong to, which fold. A search ranks by best match, marks every
  hit, and says what the filters are hiding. *Commands* (3.5) lists the
  commands Claude ran instead of the turns; *Every command* is in sessions
  too.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { icon } from '$lib/icons';
  import { fmtDate, fmtFull, fmtNum, fmtTokens, fmtUsd } from '$lib/format';
  import { autofocus } from '$lib/dom';
  import { firstLine } from '$lib/text';
  import Menu from '../../ui/Menu.svelte';
  import MenuItem from '../../ui/MenuItem.svelte';
  import Card from './Card.svelte';
  import CardMenu from './CardMenu.svelte';
  import CommandStep from './CommandStep.svelte';
  import ReuseRow from './ReuseRow.svelte';
  import ReuseMenu from './ReuseMenu.svelte';
  import { history, modelName } from './store.svelte';

  const HAS_LABEL: Record<string, string> = { commands: 'Ran commands', agents: 'Launched agents', messages: 'Sent messages' };
  const cmdView = $derived(history.commandsOnly);
  // The commands worth running again (3.7), not the log of every one.
  const reuseView = $derived(cmdView && !history.cmdAll);
  const canGroup = $derived(!history.session && !reuseView);
  const rows = $derived(cmdView ? history.cmdCount : history.items.length);
  const rowsTotal = $derived(cmdView ? history.cmdTotal : history.total);
  const info = $derived(history.sessionInfo);
  const infoModels = $derived((info?.models || info?.model || '').split(',').filter(Boolean).map(modelName));

  let moveQ = $state('');
  const moveTargets = $derived(app.projects.filter(p => !p.archived && p.id !== app.pid
    && (!moveQ.trim() || p.name.toLowerCase().includes(moveQ.trim().toLowerCase()))));

  const emptyIcon = $derived(history.searching ? 'search' : 'responses');
  const emptyTitle = $derived(history.searching ? 'Nothing matches here'
    : history.hiddenByRange ? `Nothing ${history.rangeLabel.toLowerCase()}` : 'No responses yet');
  const emptyText = $derived(history.searching ? 'Try fewer words, or widen the search above.'
    : history.hiddenByRange ? 'Claude has not said anything here in this window.'
        : 'Responses arrive from Claude Code by themselves. Link this project to a Claude folder, then Refresh.');
  const shown = $derived(app.view === 'place' && app.tab === 'responses');
</script>

<div class="px-7 py-2.5 flex items-center gap-2 border-b border-line bg-surface-0 shrink-0 flex-wrap">
  <!-- Turns, or only the commands Claude ran (3.5). -->
  <div class="seg" role="tablist" aria-label="What to list">
    <button class:is-on={!cmdView} role="tab" aria-selected={!cmdView} onclick={() => history.setView('turns')}
            title="Your prompts and what Claude answered">Turns</button>
    <button class:is-on={cmdView} role="tab" aria-selected={cmdView} onclick={() => history.setView('commands')}
            title="Only the commands Claude ran - nothing else">
      <span class="ico">{@html icon('terminal', 12, 2)}</span><span>Commands</span>
    </button>
  </div>
  {#if cmdView}
    <!-- Worth running again (3.7), or the log of everything Claude ran. -->
    <div class="seg" role="tablist" aria-label="Which commands">
      <button class:is-on={!history.cmdAll} role="tab" aria-selected={!history.cmdAll} onclick={() => history.setCmdAll(false)}
              title="Builds, tests, servers, your project's tools - each once, however often it ran">Worth running again</button>
      <button class:is-on={history.cmdAll} role="tab" aria-selected={history.cmdAll} onclick={() => history.setCmdAll(true)}
              title="Everything Claude ran, in order - looking around, git, its own scripts too">Every command</button>
    </div>
    {#if reuseView && !history.searching}
      <div class="seg" title="The order of the list">
        <button class:is-on={history.cmdSort === 'runs'} onclick={() => history.setCmdSort('runs')}>Most run</button>
        <button class:is-on={history.cmdSort === 'recent'} onclick={() => history.setCmdSort('recent')}>Latest</button>
      </div>
    {/if}
  {/if}
  <div class="flex-1"></div>
  {#if history.has && !cmdView}
    <span class="chip" style="--c: var(--c-sky)">
      {HAS_LABEL[history.has]}
      <button onclick={() => history.setHas(history.has)} class="ico -mr-1" title="Show every turn">{@html icon('x', 11, 2.4)}</button>
    </span>
  {/if}
  {#if history.tag && !cmdView}
    <span class="chip" style="--c: var(--c-plum)">
      #{history.tag}
      <button onclick={() => history.setTagFilter(history.tag)} class="ico -mr-1" title="Stop filtering by this tag">{@html icon('x', 11, 2.4)}</button>
    </span>
  {/if}
  {#if !history.session}
    <div class="seg" title="How far back to look">
      {#each app.ranges as rg (rg.key)}
        <button class:is-on={history.range === rg.key} onclick={() => history.setRange(rg.key)}>{(rg as any).short || rg.label}</button>
      {/each}
    </div>
  {/if}
  <!-- Only the turns that launched agents or sent messages (3.9). What
       Claude did is a folded bar under every card; *Commands* above lists
       the commands. Grouping by day went in 3.11: sessions only. -->
  {#if !cmdView}
    <button class="icon-btn" data-menu class:is-on={!!history.has || !!history.tag}
            onclick={e => { history.loadTags(); app.openMenu('history-group', e); }}
            title={history.has ? HAS_LABEL[history.has] : history.tag ? `Tagged #${history.tag}` : 'Which turns'}>
      <span class="ico">{@html icon('history', 16)}</span>
    </button>
  {/if}
  {#if canGroup && !history.searching && rows}
    <button class="icon-btn" class:is-on={history.foldAll}
            onclick={() => history.setFoldAll(history.anyUnfolded)}
            title={history.anyUnfolded ? 'Fold every session' : 'Unfold every session'}>
      <span class="ico">{@html icon(history.anyUnfolded ? 'fold' : 'unfold', 16)}</span>
    </button>
  {/if}
  {#if history.anyLong && !cmdView}
    <button class="icon-btn" onclick={() => history.chooseExpandAll(!history.expandAll)}
            title={history.expandAll ? 'Collapse long responses' : 'Expand long responses'}>
      <span class="ico">{@html icon(history.expandAll ? 'collapse' : 'expand', 16)}</span>
    </button>
  {/if}
</div>

<div class="flex-1 min-h-0 relative flex flex-col">
{#if history.newAbove}
  <!-- New turns from the live sync wait here (3.18): nothing moves under the reader. -->
  <button class="to-top is-new pop" onclick={() => history.backToTop()}>
    <span class="ico">{@html icon('chevronUp', 14, 2.2)}</span><span>{history.newAbove === 1 ? 'A new turn' : `${history.newAbove} new turns`}</span>
  </button>
{:else if history.scrolledDown}
  <button class="to-top pop" onclick={() => history.backToTop()}>
    <span class="ico">{@html icon('chevronUp', 14, 2.2)}</span><span>Back to top</span>
  </button>
{/if}
<div bind:this={history.scroller} class="flex-1 min-h-0 overflow-y-auto thin-scroll" onscroll={() => history.onScroll()}>
  <div bind:this={history.root} class="read-col mx-auto px-6 pb-16">

    <!-- one session's turns, in order, under what it was -->
    {#if history.session}
      <div class="session-head">
        <div class="flex items-start gap-3">
          <span class="ico text-ink-3 mt-0.5">{@html icon('session', 16)}</span>
          <div class="flex-1 min-w-0">
            <div class="text-[14px] font-semibold text-ink-1 truncate">{info?.title || 'Claude session'}</div>
            <div class="text-[12px] text-ink-3 mt-0.5 flex items-center gap-x-2 gap-y-0.5 flex-wrap">
              {#if info}
                {#if info.started_at || info.first_at}
                  <span title={fmtFull(info.started_at || info.first_at)}>{fmtDate(info.started_at || info.first_at)}</span>
                  {#if (info.ended_at || info.last_at) - (info.started_at || info.first_at) > 600}
                    <span>→ {fmtDate(info.ended_at || info.last_at)}</span>
                  {/if}
                {/if}
                {#each infoModels as m, i (m + i)}<span class="chip chip-quiet" title="The model that answered">{m}</span>{/each}
                {#if info.branch}<span class="mono text-[11.5px]" title="Git branch">{info.branch}</span>{/if}
                <span>{fmtNum(info.turns)} turn{info.turns === 1 ? '' : 's'} here</span>
                {#if info.commands}<span>· {fmtNum(info.commands)} commands</span>{/if}
                {#if info.agents}<span>· {fmtNum(info.agents)} agent{info.agents === 1 ? '' : 's'}</span>{/if}
                {#if info.tokens}<span title="{fmtNum(info.tokens.tokens)} tokens, its agents' too. On average Claude had {fmtTokens(info.tokens.context)} in front of it at each step, {fmtTokens(info.tokens.peak)} at the most.{info.tokens.cost ? ` On the API it would cost about ${fmtUsd(info.tokens.cost)}.` : ''}">· {fmtTokens(info.tokens.tokens)} tokens</span>{/if}
              {/if}
            </div>
          </div>
          <!-- 3.8: back into it, in the folder it ran in (claude --resume). -->
          <button class="btn btn-sm" onclick={() => app.openClaude({ resume: history.session })}
                  title="Open this session in Claude Code again - claude --resume, in the folder it ran in">
            <span class="ico">{@html icon('claude', 12, 2.2)}</span>Resume in Claude
          </button>
          <button class="btn btn-sm" onclick={() => history.leaveSession()} title="Back to every turn">
            <span class="ico">{@html icon('x', 12, 2.2)}</span>All turns
          </button>
        </div>
      </div>
    {/if}

    <!-- what the search found, and what the filters are hiding -->
    {#if history.searching && cmdView}
      <div class="pt-4 text-[12.5px] text-ink-3">
        <span class="text-ink-1 font-semibold">{fmtNum(history.cmdTotal)} command{history.cmdTotal === 1 ? '' : 's'}</span>
        <span>with every word in the line or its description</span>
      </div>
    {:else if history.searching}
      <div class="flex items-center gap-2 flex-wrap pt-4 text-[12.5px] text-ink-3">
        <span class="text-ink-1 font-semibold">{fmtNum(history.count)} match{history.count === 1 ? '' : 'es'}</span>
        <span>in {fmtNum(history.total)} response{history.total === 1 ? '' : 's'}</span>
        {#if history.matched === 'substring'}
          <span class="chip chip-quiet" title="No whole word matched, so this matched inside words">matched inside words</span>
        {/if}
        {#if history.global}<span class="chip" style="--c: var(--c-sky)">all projects</span>{/if}
        <div class="flex-1"></div>
        {#if history.counts}
          {@const c = history.counts}
          <div class="flex items-center gap-1.5">
            {#if c.all_time > c.here && history.range !== 'all'}
              <button class="chip chip-quiet" onclick={() => history.widen('range')}>+{fmtNum(c.all_time - c.here)} older</button>
            {/if}
            {#if c.untagged > c.all_time && history.tag}
              <button class="chip chip-quiet" onclick={() => history.widen('tag')}>+{fmtNum(c.untagged - c.all_time)} without the tag</button>
            {/if}
            {#if !history.global && c.everywhere > c.untagged}
              <button class="chip chip-quiet" onclick={() => history.widen('projects')}>+{fmtNum(c.everywhere - c.untagged)} in other projects</button>
            {/if}
          </div>
        {/if}
        <div class="flex items-center">
          <button class="icon-btn icon-btn-sm" onclick={() => history.gotoHit(-1)} title="Previous (Shift+Enter)"><span class="ico">{@html icon('chevronUp', 15)}</span></button>
          <button class="icon-btn icon-btn-sm" onclick={() => history.gotoHit(1)} title="Next (Enter / F3)"><span class="ico">{@html icon('chevronDown', 15)}</span></button>
        </div>
      </div>
    {/if}

    {#if reuseView && !history.searching && (rows || history.cmdHidden)}
      <!-- What the list is, and what it leaves out (3.7). -->
      <div class="flex items-center gap-x-2 gap-y-1 pt-4 text-[12px] text-ink-4 flex-wrap">
        <span class="ico">{@html icon('eyeOff', 13)}</span>
        <span>{fmtNum(history.cmdHidden)} of {fmtNum(history.cmdLines)} lines Claude ran are left out: looking around, git, moving files, scripts it wrote for the moment.</span>
        <button class="link-btn" onclick={() => history.setCmdAll(true)}>Every command</button>
        <span>·</span>
        <button class="link-btn" onclick={() => app.openSheet('settings', { section: 'commands' })}
                title="Settings › Commands: what is left out">What is left out…</button>
      </div>
    {/if}

    {#if reuseView}
      <div class="step-list pt-4">
        {#each history.reuse as c (c.key)}
          <ReuseRow {c} />
        {/each}
      </div>
      {#if !history.loading && (history.cmdOnce || history.showOnce) && rows >= rowsTotal}
        <button class="step-more mt-3" onclick={() => history.toggleOnce()}>
          {history.showOnce ? 'Only the ones that ran more than once' : `${fmtNum(history.cmdOnce)} more that ran only once`}
        </button>
      {/if}
    {:else if cmdView}
      <!-- Only the commands: each with the turn it was part of. -->
      {#each history.cmdGroups as g (g.key)}
        {@const folded = history.isFolded(g.key)}
        <div class="day-group" class:is-folded={folded}>
          {#if g.label}
            <button class="day-head" onclick={() => history.toggleFold(g.key)} title={folded ? 'Unfold' : 'Fold'}>
              <span class="ico day-chev" class:is-open={!folded}>{@html icon('chevronRight', 12, 2.4)}</span>
              <span class="day-head-label truncate">{g.label}</span>
              <span class="day-head-hint shrink-0">{g.hint}</span>
              <span class="flex-1"></span>
              <span class="day-head-count">{fmtNum(g.count)} command{g.count === 1 ? '' : 's'}</span>
            </button>
          {/if}
          {#if !folded}
            <div class="step-list" class:pt-4={!g.label}>
              {#each g.items as c (c.id)}
                <CommandStep s={c} pid={c.project_id}>
                  {#snippet turn()}
                    <button class="step-turn" onclick={() => history.openPeek(c.response_id)}
                            title="Open the turn it was part of{c.prompt ? `: ${c.prompt}` : ''}">
                      <span class="truncate">{c.prompt ? firstLine(c.prompt, 140) : 'the turn'}</span>
                    </button>
                    {#if c.session_id && !history.session && history.searching}
                      <button class="step-turn shrink-0" onclick={() => history.showSession(c.session_id)} title="Only this session's commands, in order">
                        <span class="ico">{@html icon('session', 11)}</span>
                      </button>
                    {/if}
                    <span class="text-[11px] text-ink-4 tabular-nums shrink-0" title={fmtFull(c.at)}>{fmtDate(c.at)}</span>
                  {/snippet}
                </CommandStep>
              {/each}
            </div>
          {/if}
        </div>
      {/each}
    {/if}

    {#each cmdView ? [] : history.groups as g (g.key)}
      {@const folded = history.isFolded(g.key)}
      <div class="day-group" class:is-folded={folded}>
        {#if g.label}
          <!-- Click a session to fold it away. -->
          <button class="day-head" onclick={() => history.toggleFold(g.key)}
                  title={folded ? 'Unfold this session' : 'Fold this session'}>
            {#if !history.searching}
              <span class="ico day-chev" class:is-open={!folded}>{@html icon('chevronRight', 12, 2.4)}</span>
            {/if}
            <span class="day-head-label truncate">{g.label}</span>
            <span class="day-head-hint shrink-0">{g.hint}</span>
            <span class="flex-1"></span>
            <span class="day-head-count">{fmtNum(g.count)} {g.count === 1 ? 'response' : 'responses'}</span>
          </button>
        {/if}
        {#if !folded}
          <div class="flex flex-col gap-3" class:pt-4={!g.label}>
            {#each g.items as r (r.id)}
              <Card {r} />
            {/each}
          </div>
        {/if}
      </div>
    {/each}

    <!-- loading and empty states -->
    {#if history.loading && !rows}
      <div class="flex flex-col gap-3 pt-6">
        <div class="skeleton h-40"></div><div class="skeleton h-28"></div><div class="skeleton h-36"></div>
      </div>
    {:else if history.loading}
      <div class="py-6 grid place-items-center"><span class="spinner"></span></div>
    {/if}

    {#if cmdView && !history.loading && !rows && app.booted}
      {@const nothingKept = reuseView && !history.searching && history.cmdHidden > 0}
      <div class="empty">
        <div class="badge"><span class="ico">{@html icon(history.searching ? 'search' : 'terminal', 24)}</span></div>
        <div class="text-[15px] font-semibold text-ink-1">
          {history.searching ? 'No command matches' : nothingKept ? 'Nothing worth running again' : `No commands ${history.session ? 'in this session' : history.rangeLabel.toLowerCase()}`}
        </div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">
          {history.searching ? 'Every word has to be in the command or its description.'
            : nothingKept ? `Claude ran ${fmtNum(history.cmdHidden)} lines ${history.session ? 'in this session' : history.rangeLabel.toLowerCase()}, all of them looking around, git, files or scripts for the moment.`
              : 'The commands Claude runs here are read from its session logs.'}
        </div>
        <div class="flex gap-2 mt-1">
          {#if nothingKept}<button class="btn" onclick={() => history.setCmdAll(true)}>Every command</button>{/if}
          {#if !history.searching && history.range !== 'all' && !history.session}
            <button class="btn" onclick={() => history.setRange('all')}>Show all time</button>
          {/if}
        </div>
      </div>
    {:else if !cmdView && !history.loading && !history.items.length && app.booted}
      <div class="empty">
        <div class="badge"><span class="ico">{@html icon(emptyIcon, 24)}</span></div>
        <div class="text-[15px] font-semibold text-ink-1">{emptyTitle}</div>
        <div class="text-[12.5px] max-w-sm leading-relaxed">{emptyText}</div>
        <div class="flex gap-2 mt-1">
          {#if history.hiddenByRange}
            <button class="btn" onclick={() => history.setRange('all')}>Show all time</button>
          {:else if !history.searching}
            <button class="btn" onclick={() => app.act('openSessions')}>Link a Claude folder</button>
          {/if}
        </div>
      </div>
    {/if}

    {#if !history.loading && rows && rows >= rowsTotal}
      <div class="pt-8 text-center text-[11.5px] text-ink-4">
        {fmtNum(rowsTotal)} {cmdView ? 'command' : 'response'}{rowsTotal === 1 ? '' : 's'} · {history.session ? 'this session' : history.rangeLabel.toLowerCase()}
      </div>
    {/if}
  </div>
</div>
</div>

<!-- the bulk bar -->
{#if history.selected.size && shown}
  <div class="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 toast px-3 py-2 flex items-center gap-2 pop">
    <span class="text-[12.5px] font-semibold px-1">{history.selected.size} selected</span>
    <span class="w-px h-4 bg-line-2"></span>
    <button class="btn btn-sm" data-menu onclick={e => { moveQ = ''; app.openMenu('history-bulk-move', e); }}>
      <span class="ico">{@html icon('move', 13)}</span><span>Move</span>
    </button>
    <button class="btn btn-sm btn-danger" onclick={() => history.bulkDelete()}><span class="ico">{@html icon('trash', 13)}</span>Delete</button>
    <button class="icon-btn icon-btn-sm" onclick={() => history.clearSelection()} title="Clear (Esc)"><span class="ico">{@html icon('x', 13)}</span></button>
  </div>
{/if}

{#if (app.menu?.id === 'response-card' || app.menu?.id === 'response-ai') && app.menu.item}
  <CardMenu r={app.menu.item} />
{/if}

{#if app.menu?.id === 'reuse-command' && app.menu.item}
  <ReuseMenu c={app.menu.item} />
{/if}

{#if app.menu?.id === 'history-group'}
  <Menu anchor={app.menu.anchor} width={250}>
    <div class="px-2 pt-1 pb-1 label mb-0!">Only the turns that</div>
    <MenuItem checked={history.has === 'agents'} label="Launched agents" onclick={() => history.setHas('agents')} />
    <MenuItem checked={history.has === 'messages'} label="Sent messages to other sessions" onclick={() => history.setHas('messages')} />
    {#if history.placeTags.length}
      <div class="menu-sep"></div>
      <div class="px-2 pt-1 pb-1 label mb-0!">Tagged</div>
      <div class="max-h-[260px] overflow-y-auto thin-scroll">
        {#each history.placeTags as t (t.name)}
          <MenuItem checked={history.tag === t.name} label={`#${t.name}`} keys={fmtNum(t.n)} onclick={() => history.setTagFilter(t.name)} />
        {/each}
      </div>
    {/if}
  </Menu>
{/if}

{#if app.menu?.id === 'history-bulk-move'}
  <Menu anchor={app.menu.anchor} width={250}>
    <div class="px-1.5 pt-1 pb-1.5">
      <input class="field h-7! min-h-[28px]! text-[12px]!" bind:value={moveQ} placeholder="Move {history.selected.size} to…" use:autofocus
             onkeydown={e => { if (e.key === 'Enter' && moveTargets[0]) { app.closeMenu(); history.bulkMove(moveTargets[0]); } }}>
    </div>
    <div class="max-h-[300px] overflow-y-auto thin-scroll">
      {#each moveTargets as p (p.id)}
        <button class="menu-item" onclick={() => { app.closeMenu(); history.bulkMove(p); }}>
          <span class="dot" style="--c: var(--c-{p.color})"></span><span class="truncate">{p.name}</span>
        </button>
      {:else}
        <div class="px-2.5 py-2 text-[12px] text-ink-4">No other project matches.</div>
      {/each}
    </div>
  </Menu>
{/if}
