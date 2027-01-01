<!--
  Home (3.18): "what needs me, and where did I stop?" across every project.
  Top to bottom: Needs you, Running, Pick up where you left off, Todos -
  each only when it has something (empty means hidden). Activity, the
  switch in the head, is the charts of every project (the Dashboard's, less
  what Home already shows), and Tokens (3.20) what they all used.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { dirOf, fmtDate, fmtNum, modelName } from '$lib/format';
  import { liveSentence, liveState } from '$lib/live';
  import Icon from '../../ui/Icon.svelte';
  import DashboardView from '../dashboard/DashboardView.svelte';
  import Tokens from '../tokens/Tokens.svelte';
  import { remindLabel } from '../todos/store.svelte';
  import { home, type Pickup } from './store.svelte';
  import Morning from './Morning.svelte';

  const TITLES = { home: 'Home', activity: 'Activity', tokens: 'Token use' };
  const today = new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });

  const asks = $derived(app.live.filter(s => liveState(s) === 'asks'));
  const pickup = $derived(home.data?.pickup || []);
  const todos = $derived(home.data?.todos || { items: [], total: 0, due: [] });
  // Todos whose reminder has come (3.18): they need you too.
  const due = $derived(todos.due || []);
  /** Todos Claude answered (4.0): to read, and tick or go on from. */
  const answers = $derived<any[]>(home.data?.todos?.answers || []);
  // One whose todo is answered stands in Needs you, by its todo.
  const running = $derived(app.live.filter(s => liveState(s) !== 'asks' && !answers.some(a => a.session_id === s.session_id)));
  const needs = $derived(asks.length + due.length + answers.length);
  const quiet = $derived(!needs && !running.length && !pickup.length && !todos.total);

  /** A session's turns in its project, when any are filed; else the project. */
  function openLive(s: any) {
    if (s.todo) return app.openItem('todo', { id: s.todo.id, project_id: s.project_id });
    if (!s.project_id) return app.act('openSessions', 'all');
    if (s.turns && app.has('showSession')) return app.act('showSession', s.project_id, s.session_id);
    return app.go(s.project_id, 'responses');
  }

  /** The session a project was left in is still open: no second Resume. */
  const openHere = (p: Pickup) => app.live.find(s => s.session_id === p.session_id);

  function resume(p: Pickup) {
    app.openClaude({ pid: p.id, resume: p.session_id });
  }

  function lastTurn(p: Pickup) {
    if (p.session_id && app.has('showSession')) return app.act('showSession', p.id, p.session_id);
    return app.go(p.id, 'responses');
  }

  const s = (n: number) => (n === 1 ? '' : 's');
  /** A session's name; a todo given to Claude is called what the todo is. */
  const nameOf = (x: any) => (x.todo ? String(x.todo.text).split(String.fromCharCode(10))[0] : x.title || x.name || 'A Claude session');

  // A reminder that comes while Home is up moves to Needs you; the git counts
  // and the last turns follow too. Once a minute, only while it is in sight.
  $effect(() => {
    const timer = setInterval(() => { if (!document.hidden && home.mode === 'home') home.load({ quiet: true }); }, 60_000);
    return () => clearInterval(timer);
  });
</script>

<div class="h-[68px] px-7 flex items-center gap-3 border-b border-line bg-surface-0 shrink-0">
  <Icon name="home" size={20} class="text-accent" />
  <div class="min-w-0">
    <div class="font-display text-[20px] font-bold leading-tight truncate">{TITLES[home.mode]}</div>
    <div class="text-[11.5px] text-ink-4">{home.mode === 'home' ? today : `Every project · ${app.projects.length} of them`}</div>
  </div>
  <span class="flex-1"></span>
  <button class="icon-btn" class:is-on={!!app.settings.notify} onclick={() => app.toggleSetting('notify')}
          title={app.settings.notify ? 'Notifications are on: a session waiting for you, a long turn finished, a reminder due. Click to turn them off.' : 'Notifications are off. Click to be told when a session waits for you, a long turn finishes or a reminder is due.'}>
    <Icon name={app.settings.notify ? 'bell' : 'bellOff'} size={16} />
  </button>
  <div class="seg">
    <button class:is-on={home.mode === 'home'} onclick={() => home.setMode('home')}>Home</button>
    <button class:is-on={home.mode === 'activity'} onclick={() => home.setMode('activity')} title="Counts and charts of every project">Activity</button>
    <button class:is-on={home.mode === 'tokens'} onclick={() => home.setMode('tokens')} title="How much of Claude every project used, and what would make it lighter">Tokens</button>
  </div>
</div>

{#if home.mode === 'activity'}
  <DashboardView />
{:else if home.mode === 'tokens'}
  <Tokens />
{:else}
<div class="flex-1 min-h-0 overflow-y-auto thin-scroll">
  <div class="home mx-auto px-7 pt-7 pb-16 flex flex-col gap-8">

    {#if home.morning}<Morning m={home.morning} />{/if}

    {#if needs}
      <section>
        <h2 class="home-h is-asks">Needs you<span class="n">{needs}</span></h2>
        <div class="home-list">
          {#each due as t (t.id)}
            <button class="home-row" onclick={() => app.openItem('todo', t)} title="A todo's reminder has come - open it">
              <Icon name="alarm" size={15} class="text-tone-amber shrink-0" />
              <span class="home-main">
                <span class="home-title" dir={dirOf(t.text)}>{t.text.split(String.fromCharCode(10))[0]}</span>
                <span class="home-sub">
                  <span class="home-place" style:--c="var(--c-{t.project_color || 'sky'})"><span class="dot"></span>{t.project_name || 'General'}</span>
                  <span class="text-tone-amber font-semibold">{remindLabel(t.remind_at)}</span>
                </span>
              </span>
            </button>
          {/each}
          {#each answers as t (t.id)}
            <button class="home-row" onclick={() => app.openItem('todo', t)} title="A todo you gave to Claude - read its answer">
              <Icon name="claude" size={15} class="{t.state === 'answered' ? 'text-tone-sage' : 'text-tone-amber'} shrink-0" />
              <span class="home-main">
                <span class="home-title" dir={dirOf(t.text)}>{t.text.split(String.fromCharCode(10))[0]}</span>
                <span class="home-sub">
                  <span class="home-place" style:--c="var(--c-{t.project_color || 'sky'})"><span class="dot"></span>{t.project_name || 'General'}</span>
                  <span class="font-semibold {t.state === 'answered' ? 'text-tone-sage' : 'text-tone-amber'}">{t.state === 'answered' ? 'Claude answered' : 'Claude could not do it'}</span>
                </span>
              </span>
              <span class="home-when">{fmtDate(t.ended_at)}</span>
            </button>
          {/each}
          {#each asks as x (x.pid)}
            <button class="home-row" onclick={() => openLive(x)} title={x.todo ? `${liveSentence(x)} - open the todo to answer` : `${liveSentence(x)} - switch to its terminal to answer`}>
              <span class="live-dot is-asks"></span>
              <span class="home-main">
                <span class="home-title" dir={dirOf(nameOf(x))}>{nameOf(x)}</span>
                <span class="home-sub">
                  {#if x.project_id}<span class="home-place" style:--c="var(--c-{x.project_color || 'tan'})"><span class="dot"></span>{x.project_name}</span>{:else}<span>{x.label}</span>{/if}
                  <span class="text-tone-amber font-semibold">{x.waiting_for ? `waits on a ${x.waiting_for}` : 'waits for you'}</span>
                </span>
              </span>
              <span class="home-when">{fmtDate(x.updated_at)}</span>
            </button>
          {/each}
        </div>
      </section>
    {/if}

    {#if running.length}
      <section>
        <h2 class="home-h">Running<span class="n">{running.length}</span></h2>
        <div class="home-list">
          {#each running as x (x.pid)}
            {@const busy = liveState(x) === 'busy'}
            <button class="home-row" onclick={() => openLive(x)} title={liveSentence(x)}>
              <span class="live-dot" class:is-busy={busy}></span>
              <span class="home-main">
                <span class="home-title" dir={dirOf(nameOf(x))}>{nameOf(x)}</span>
                <span class="home-sub">
                  {#if x.project_id}<span class="home-place" style:--c="var(--c-{x.project_color || 'tan'})"><span class="dot"></span>{x.project_name}</span>{:else}<span>{x.label}</span>{/if}
                  {#if x.todo}<span>a todo you gave it</span>{/if}
                  {#if x.model}<span>{modelName(x.model)}</span>{/if}
                  {#if x.turns}<span>{fmtNum(x.turns)} turn{s(x.turns)}</span>{/if}
                </span>
              </span>
              <span class="home-when" class:text-tone-sage={busy}>{busy ? 'working' : `idle ${fmtDate(x.updated_at)}`}</span>
            </button>
          {/each}
        </div>
      </section>
    {/if}

    {#if pickup.length}
      <section>
        <h2 class="home-h">Pick up where you left off</h2>
        <div class="home-list">
          {#each pickup as p (p.id)}
            {@const open = openHere(p)}
            <div class="home-row home-pick" style:--c="var(--c-{p.color})">
              <button class="home-main" onclick={() => app.go(p.id)} title="Open {p.name}">
                <span class="home-title"><span class="dot"></span>{p.name}<span class="home-ago">{fmtDate(p.last_at)}</span></span>
                {#if p.prompt}<span class="home-quote" dir={dirOf(p.prompt)}>{p.prompt}</span>{/if}
                <span class="home-sub">
                  {#if p.todos_open}<span>{p.todos_open} open todo{s(p.todos_open)}</span>{/if}
                  {#if p.uncommitted}<span title="In {p.folder}, by git status">{p.uncommitted} file{s(p.uncommitted)} not committed</span>{/if}
                  {#if p.session_title}<span class="truncate" title="The session it was in">{p.session_title}</span>{/if}
                </span>
              </button>
              <div class="flex items-center gap-1 shrink-0">
                <button class="icon-btn icon-btn-sm" title="Its last turn" onclick={() => lastTurn(p)}><Icon name="responses" size={14} /></button>
                {#if open}
                  <span class="home-open" title="That session is open now">open</span>
                {:else if p.session_id && p.folder}
                  <button class="btn btn-sm" onclick={() => resume(p)} title="Open Claude Code in {p.folder}, in that session">
                    <Icon name="claude" size={13} />Resume
                  </button>
                {/if}
              </div>
            </div>
          {/each}
        </div>
      </section>
    {/if}

    {#if todos.items.length}
      <section>
        <h2 class="home-h">Todos<span class="n">{fmtNum(todos.total - due.length)}</span></h2>
        <div class="home-list">
          {#each todos.items as t (t.id)}
            <button class="home-row" onclick={() => app.openItem('todo', t)}>
              <span class="todo-check w-[14px]! h-[14px]! shrink-0"></span>
              <span class="home-main">
                <span class="home-title font-normal!" dir={dirOf(t.text)}>{t.text.split(String.fromCharCode(10))[0]}</span>
              </span>
              <span class="home-place shrink-0" style:--c="var(--c-{t.project_color || 'sky'})"><span class="dot"></span>{t.project_name || 'General'}</span>
              {#if t.remind_at}
                <span class="home-when inline-flex items-center gap-1" title="Its reminder"><Icon name="alarm" size={11} />{remindLabel(t.remind_at)}</span>
              {:else}
                <span class="home-when">{fmtDate(t.created_at)}</span>
              {/if}
            </button>
          {/each}
        </div>
        {#if todos.total - due.length > todos.items.length}
          <div class="home-foot">The newest {todos.items.length}. Each project's Todos tab has the rest.</div>
        {/if}
      </section>
    {/if}

    {#if home.loading && !home.data}
      <div class="flex items-center gap-2.5 text-[12.5px] text-ink-3"><span class="spinner"></span>Reading every project…</div>
    {:else if quiet && home.data}
      <div class="home-quiet">
        <Icon name="check" size={18} class="text-tone-sage" />
        <div>
          <div class="text-[14px] font-semibold text-ink-1">Nothing needs you</div>
          <div class="text-[12.5px] text-ink-3 mt-0.5">No Claude session is open, and nothing was worked on in the last two weeks.</div>
        </div>
      </div>
    {/if}
  </div>
</div>
{/if}
