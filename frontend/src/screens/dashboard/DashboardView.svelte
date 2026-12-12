<!--
  The Dashboard: a read-only page of counts and charts over every project,
  General, or one. It draws its own head - there is no search box here and
  no tabs. The charts are plain HTML bars: one series each, in the accent,
  so nothing needs a legend; a bar's numbers show on hover.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { dirOf, fmtDate, fmtNum, modelName } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { dashboard as dash } from './store.svelte';

  const data = $derived(dash.data);
  const s = (n: number) => (n === 1 ? '' : 's');
  const two = (h: number) => String(h % 24).padStart(2, '0');

  function openMedia(m: any) {
    app.act('openMedia', m.id, (data?.media || []).map((x: any) => x.id));
  }

  /* Latest notes: eight, then eight more at a time - the server sends 40. */
  const NOTES_STEP = 8;
  let notesShown = $state(NOTES_STEP);
  const notes = $derived((data?.notes || []).slice(0, notesShown));

  // The open sessions, asked again while the page is up.
  $effect(() => {
    const timer = setInterval(() => dash.refreshLive(), 8000);
    return () => clearInterval(timer);
  });

  const live = $derived((data?.live || []) as any[]);

  /** An open session: its turns here, when any are filed; else its project. */
  function openLive(s: any) {
    if (!s.project_id) return app.act('openSessions', 'all');
    if (s.turns && app.has('showSession')) return app.act('showSession', s.project_id, s.session_id);
    return app.go(s.project_id, 'responses');
  }

  /** A repeated command into the place's Commands, under From sessions. */
  function saveCommand(c: any) {
    app.act('saveCommand', { body: c.body, project_id: Number(dash.place),
      shell: c.tool === 'PowerShell' ? 'powershell' : 'bash' });
  }
</script>

<div class="h-[68px] px-7 flex items-center gap-3 border-b border-line bg-surface-0 shrink-0">
  <Icon name="dashboard" size={20} class="text-accent" />
  <div class="min-w-0">
    <div class="font-display text-[20px] font-bold leading-tight truncate">{dash.title}</div>
    <div class="text-[11.5px] text-ink-4">{dash.all ? `${app.projects.length} projects and General` : 'One place'}</div>
  </div>
  <span class="flex-1"></span>
  <label class="flex items-center gap-2 text-[12px] text-ink-3">Show
    <select class="field w-auto! min-h-[30px]! h-[30px]! py-0! text-[12.5px]!"
            bind:value={() => dash.place, v => dash.setPlace(v)}>
      <option value="all">Every project</option>
      <option value="0">General</option>
      {#each app.projects as p (p.id)}<option value={String(p.id)}>{p.name}</option>{/each}
    </select>
  </label>
  <button class="icon-btn" onclick={() => dash.load()} title="Refresh">
    <Icon name="refresh" size={15} class={dash.loading ? 'animate-spin' : ''} />
  </button>
  {#if !dash.all}
    <button class="btn btn-sm" onclick={() => app.go(Number(dash.place))}><Icon name="arrowRight" size={13} />Open it</button>
  {/if}
  {#if app.settings.ai_enabled && app.has('aiDigest')}
    <!-- Claude reads the day: what was asked, answered, written and done. -->
    <button class="btn btn-sm" onclick={() => app.act('aiDigest', dash.all ? null : Number(dash.place) || null)}
            title="A digest of the day's work, by your own Claude Code"><Icon name="sparkle" size={13} />What did I do?</button>
  {/if}
</div>

<div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
  {#if dash.loading}
    <!-- Never the last numbers while the new ones are read (3.14): a page of
         counts that changes under the reader reads as wrong, not as late. -->
    <div class="dash mx-auto px-6 py-6 flex flex-col gap-5" aria-busy="true">
      <div class="flex items-center gap-2.5 text-[12.5px] text-ink-3">
        <span class="spinner"></span>
        <span>Reading {dash.all ? 'every project' : dash.title}…</span>
        {#if dash.slow}<span class="text-ink-4">· a sync is running, so this takes a moment</span>{/if}
      </div>
      <div class="dash-tiles">
        {#each Array(5) as _, i (i)}<div class="skeleton h-[104px]"></div>{/each}
      </div>
      <div class="skeleton h-[220px]"></div>
      <div class="grid grid-cols-2 gap-5"><div class="skeleton h-[260px]"></div><div class="skeleton h-[260px]"></div></div>
    </div>
  {:else if data}
    <div class="dash mx-auto px-6 py-6 flex flex-col gap-5">
      <!-- the headline numbers -->
      <div class="dash-tiles">
        {#each dash.tiles as t (t.key)}
          <div class="dash-tile">
            <div class="dash-label">{t.label}</div>
            <div class="dash-value tabular-nums">{fmtNum(t.value)}</div>
            <div class="dash-sub" class:is-up={t.sub.dir > 0} class:is-down={t.sub.dir < 0}>
              {#if t.sub.dir}<Icon name={t.sub.dir > 0 ? 'arrowUp' : 'arrowDown'} size={11} stroke={2.4} />{/if}
              <span>{t.sub.text}</span>
            </div>
            {#if t.note}<div class="dash-sub">{t.note}</div>{/if}
          </div>
        {/each}
      </div>

      {#if data.pad}
        <div class="notice flex items-center gap-3">
          <Icon name="sparkle" size={16} class="text-tone-plum" />
          <span><b>{data.pad} file{s(data.pad)}</b> in Claude's session scratchpads not kept or skipped yet. Windows clears them in time.</span>
          <span class="flex-1"></span>
          {#if dash.all}
            <span class="text-[11.5px] text-ink-4">Each project's Scratchpad tab has its own.</span>
          {:else if dash.place !== '0'}
            <button class="btn btn-sm" onclick={() => app.go(Number(dash.place), 'pad')}>Open Scratchpad</button>
          {/if}
        </div>
      {/if}

      {#if dash.place !== '0'}
        <!-- the Claude sessions open now (3.6), from Claude Code's own
             per-process files; tooling sessions left out -->
        <div class="dash-card">
          <div class="dash-head">
            <span>Open now</span>
            <span class="dash-hint">Claude sessions running {dash.all ? 'on this machine' : 'here'} · {live.filter(s => s.status === 'busy').length} working</span>
          </div>
          <div class="flex flex-col gap-0.5 dash-scroll thin-scroll">
            {#each live as s (s.pid)}
              <div class="dash-live">
                <button class="dash-live-main" onclick={() => openLive(s)}
                        title={s.project_id ? (s.turns ? `Its ${s.turns} turns in ${s.project_name}` : `Open ${s.project_name}`) : 'Not linked to a project - open Claude sessions & links'}>
                  <span class="live-dot" class:is-busy={s.status === 'busy'} title={s.status === 'busy' ? 'Working' : 'Waiting for you'}></span>
                  <span class="dash-live-name mono" dir="ltr">{s.name || s.session_id.slice(0, 8)}</span>
                  <span class="truncate text-ink-3 min-w-0" dir={dirOf(s.title)}>{s.title || (s.turns ? '' : 'Nothing filed yet')}</span>
                  <span class="flex-1"></span>
                  {#if s.project_id}
                    <span class="dash-live-place" style:--c="var(--c-{s.project_color || 'tan'})"><span class="dot"></span>{s.project_name}</span>
                  {:else}
                    <span class="dash-live-place text-ink-4" title={s.cwd}>{s.label}</span>
                  {/if}
                  {#if s.model}<span class="text-[11px] text-ink-4 shrink-0" title={s.model}>{modelName(s.model)}</span>{/if}
                  <span class="text-[11px] text-ink-4 whitespace-nowrap shrink-0" title="Started {fmtDate(s.started_at)}">{s.status === 'busy' ? 'working' : `idle ${fmtDate(s.updated_at)}`}</span>
                </button>
                <button class="icon-btn icon-btn-sm dash-cmd-tools" title="Copy its name - the one other sessions send messages to"
                        onclick={() => app.copyText(s.name, 'Name copied.')}><Icon name="copy" size={13} /></button>
              </div>
            {/each}
            {#if !live.length}<div class="dash-empty">No Claude session is open {dash.all ? 'right now' : 'in this project'}.</div>{/if}
          </div>
        </div>
      {/if}

      <div class="dash-row">
        <!-- responses a day, the last 30 days -->
        <div class="dash-card dash-wide">
          <div class="dash-head">
            <span>Responses a day</span>
            <span class="dash-hint">last 30 days · busiest <span class="tabular-nums">{fmtNum(dash.busiest)}</span></span>
          </div>
          <div class="dash-bars" role="img" aria-label="Responses a day over the last 30 days, at most {dash.busiest}">
            {#each dash.days as d (d.day)}
              <div class="dash-bar" class:is-today={d.today} class:is-weekend={d.weekend}>
                <div class="dash-fill" style:height="{d.h}%"></div>
                <div class="dash-tip">
                  <b>{d.label}</b>
                  <span>{fmtNum(d.responses)} response{s(d.responses)}</span>
                  <span>{d.notes} note{s(d.notes)} written · {d.done} todo{s(d.done)} done</span>
                </div>
              </div>
            {/each}
          </div>
          <div class="dash-axis">
            {#each dash.days as d (d.day)}<span>{d.tick ? (d.today ? 'Today' : d.short) : ''}</span>{/each}
          </div>
        </div>

        <!-- when in the day -->
        <div class="dash-card">
          <div class="dash-head"><span>When you work</span><span class="dash-hint">last 90 days</span></div>
          <div class="dash-hours" role="img" aria-label={dash.peak}>
            {#each dash.hours as h (h.h)}
              <div class="dash-hour">
                <div class="dash-fill" style:height="{h.size}%"></div>
                <div class="dash-tip"><b>{two(h.h)}:00 – {two(h.h + 1)}:00</b><span>{fmtNum(h.n)} responses · {h.pct}%</span></div>
              </div>
            {/each}
          </div>
          <div class="dash-axis dash-axis-hours"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>
          <div class="dash-sub mt-3">{dash.peak || 'Nothing in the last 90 days.'}</div>
        </div>
      </div>

      <div class="dash-row">
        {#if dash.all}
          <!-- projects this week -->
          <div class="dash-card">
            <div class="dash-head"><span>Projects this week</span><span class="dash-hint">responses · open todos</span></div>
            <div class="flex flex-col gap-0.5">
              {#each dash.projects as p (p.id)}
                <button class="dash-proj" style:--c="var(--c-{p.color})" onclick={() => app.go(p.id)}
                        title="{p.name}: {p.responses_week} responses this week, {p.responses_prev_week} the week before">
                  <span class="dot"></span>
                  <span class="truncate text-start">{p.name}</span>
                  <span class="dash-meter"><span style:width="{p.w}%"></span></span>
                  <span class="tabular-nums text-end">{fmtNum(p.responses_week)}</span>
                  <span class="tabular-nums text-end" class:text-ink-2={p.todos_open} class:text-ink-4={!p.todos_open}>{p.todos_open || '–'}</span>
                </button>
              {/each}
              {#if !dash.projects.length}<div class="dash-empty">A quiet week everywhere.</div>{/if}
              {#if dash.quiet}<div class="dash-sub mt-2">{dash.quiet} more with nothing this week and nothing open.</div>{/if}
            </div>
          </div>
        {/if}

        <!-- open todos, by place -->
        <div class="dash-card" class:dash-full={!dash.all} class:dash-wide={dash.all}>
          <div class="dash-head"><span>Open todos</span><span class="dash-hint tabular-nums">{fmtNum(data.totals.todos_open)}</span></div>
          <div class="flex flex-col gap-3 dash-scroll thin-scroll">
            {#each dash.todoGroups as g (g.key)}
              <div>
                {#if dash.all}
                  <button class="dash-group" style:--c="var(--c-{g.color})" onclick={() => app.go(g.key, 'todos')}>
                    <span class="dot"></span><span>{g.name}</span><span class="text-ink-4 tabular-nums">{g.items.length}</span>
                  </button>
                {/if}
                {#each g.items.slice(0, 6) as t (t.id)}
                  <button class="dash-item" onclick={() => app.openItem('todo', t)}>
                    <span class="todo-check w-[14px]! h-[14px]! shrink-0"></span>
                    <span class="truncate" dir={dirOf(t.text)}>{t.text.split('\n')[0]}</span>
                    {#if t.links}<span class="shrink-0 text-ink-4 inline-flex" title="{t.links} linked"><Icon name="link" size={11} /></span>{/if}
                    <span class="flex-1"></span>
                    <span class="text-[11px] text-ink-4 whitespace-nowrap">{fmtDate(t.created_at)}</span>
                  </button>
                {/each}
                {#if g.items.length > 6}
                  <button class="dash-more" onclick={() => app.go(g.key, 'todos')}>{g.items.length - 6} more</button>
                {/if}
              </div>
            {/each}
            {#if !dash.todoGroups.length}<div class="dash-empty">Nothing open.</div>{/if}
          </div>
        </div>
      </div>

      <div class="dash-row">
        <div class="dash-card dash-wide">
          <div class="dash-head"><span>Latest notes</span><span class="dash-hint">by last edit</span></div>
          <div class:dash-scroll={notesShown > NOTES_STEP} class="thin-scroll">
          {#each notes as n (n.id)}
            <button class="dash-item" onclick={() => app.openItem('note', n)}>
              <Icon name="note" size={13} class="text-ink-4 shrink-0" />
              <span class="truncate" dir={dirOf(n.title)}>{n.title}</span>
              <span class="flex-1"></span>
              {#if dash.all}
                <span class="dash-place" title={n.project_name || 'General'} style:--c="var(--c-{n.project_color || 'sky'})"><span class="dot"></span></span>
              {/if}
              <span class="text-[11px] text-ink-4 whitespace-nowrap">{fmtDate(n.updated_at)}</span>
            </button>
          {/each}
          </div>
          {#if data.notes.length > notesShown}
            <button class="dash-more" onclick={() => (notesShown += NOTES_STEP)}>Show more</button>
          {:else if notesShown > NOTES_STEP}
            <button class="dash-more" onclick={() => (notesShown = NOTES_STEP)}>Show fewer</button>
          {/if}
          {#if !data.notes.length}<div class="dash-empty">No notes yet.</div>{/if}
        </div>

        <div class="dash-card">
          <div class="dash-head"><span>Latest pictures</span><span class="dash-hint tabular-nums">{fmtNum(data.totals.media)}</span></div>
          <div class="dash-shots">
            {#each data.media as m (m.id)}
              <button class="dash-shot" onclick={() => openMedia(m)} title={m.title || (m.project_name || 'General')}>
                <img src="/api/media/{m.id}/thumb" alt="" loading="lazy" draggable="false">
              </button>
            {/each}
          </div>
          {#if !data.media.length}<div class="dash-empty">No pictures yet.</div>{/if}
        </div>
      </div>

      <!-- What Claude runs most here (3.5): counted by the command itself,
           without the cd in front or the pipe after. -->
      <div class="dash-row">
      {#if data.top_commands?.length}
        <div class="dash-card dash-wide">
          <div class="dash-head">
            <span>Most run commands</span>
            <span class="dash-hint">by Claude, {dash.all ? 'in every project' : 'here'} · without the cd before or the pipe after</span>
          </div>
          <div class="flex flex-col gap-0.5">
            {#each data.top_commands as c, i (c.body)}
              <div class="dash-cmd">
                <span class="text-[11px] text-ink-4 tabular-nums w-5 text-end shrink-0">{i + 1}</span>
                <span class="mono text-[12px] text-ink-1 truncate flex-1" dir="ltr" title={c.body}>{c.body}</span>
                {#if c.failed}<span class="text-[11px] text-tone-rose shrink-0" title="Times it failed">{c.failed} failed</span>{/if}
                <span class="text-[11px] text-ink-4 whitespace-nowrap shrink-0" title="Last run">{fmtDate(c.last_at)}</span>
                <span class="tabular-nums text-[12px] font-semibold text-ink-2 w-10 text-end shrink-0" title="Times run">{fmtNum(c.n)}×</span>
                <span class="dash-cmd-tools flex items-center shrink-0">
                  <button class="icon-btn icon-btn-sm" title="Copy" onclick={() => app.copyText(c.body)}><Icon name="copy" size={13} /></button>
                  {#if !dash.all && dash.place !== '0' && app.has('saveCommand')}
                    <button class="icon-btn icon-btn-sm" title="Save to Commands - under From sessions" onclick={() => saveCommand(c)}><Icon name="terminal" size={13} /></button>
                  {/if}
                </span>
              </div>
            {/each}
          </div>
        </div>
      {/if}

        <!-- which models answered (3.6), by turns -->
        <div class="dash-card" class:dash-full={!data.top_commands?.length}>
          <div class="dash-head"><span>Models</span><span class="dash-hint">turns answered · last 30 days</span></div>
          <div class="flex flex-col gap-1">
            {#each dash.models as m (m.model)}
              <div class="dash-model" title="{m.model}: {fmtNum(m.n)} turns, {m.pct}% - {fmtNum(m.recent)} in the last 30 days, last {fmtDate(m.last_at)}">
                <span class="truncate">{modelName(m.model)}</span>
                <span class="dash-meter"><span style:width="{m.w}%"></span></span>
                <span class="tabular-nums text-end text-ink-2">{fmtNum(m.n)}</span>
                <span class="tabular-nums text-end text-ink-4">{m.recent ? fmtNum(m.recent) : '–'}</span>
              </div>
            {/each}
            {#if !dash.models.length}<div class="dash-empty">No model recorded yet.</div>{/if}
          </div>
        </div>
      </div>
    </div>
  {/if}
</div>
