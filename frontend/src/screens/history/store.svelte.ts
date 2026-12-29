/* The Sessions tab: a project's turns - what the user asked and what Claude answered -
 * filed by the session sync. Read-only on purpose: a response is a record of
 * what Claude said. It can be tagged, moved or deleted; "edit
 * it" means copy it into a note.
 *
 * The tab key stays `responses` (stored settings use it) and so does the
 * `response` kind; only the label changed. */

import { tick } from 'svelte';
import { DELETE, GET, PATCH, POST, qs } from '$lib/api';
import { app } from '$lib/app.svelte';
import { fmtDate, modelName } from '$lib/format';
import { firstLine } from '$lib/text';

export { modelName };

export interface Response {
  id: number;
  project_id: number;
  body: string;
  prompt: string;
  session: string;
  origin: string;
  char_count: number;
  occurred_at: number;
  updated_at: number;
  project_name: string;
  project_color: string;
  copies?: number;
  tags: string[];
  media: { id: number }[];
  copied_to?: { kind: string; id: number; title: string }[];
  /** 3.4: the Claude session it came from, the model that answered, and how
   *  many commands and agents the turn ran - the steps themselves are loaded
   *  only when asked for. */
  session_id?: string;
  model?: string;
  commands?: number;
  agents?: number;
  /** 3.5: messages it sent to other sessions. */
  messages?: number;
  [key: string]: any;
}

/** A command Claude ran, an agent it launched or a message it sent (3.5),
 *  in one turn. A message's `tool` is who it went to, `report` what came
 *  back, `status` where it went - or, `failed`, why it did not. */
export interface Step {
  id: number;
  kind: 'command' | 'agent' | 'message';
  tool: string;
  title: string;
  body: string;
  background: number;
  status: string;
  report: string;
  /** A command's output: its start and its end. */
  output: string;
  failed: number;
  at: number;
  /** A command the hidden_commands setting keeps out of sight (3.6). */
  hidden?: boolean;
}

/** A command in History's *Only the commands* (3.5): a step with the turn
 *  it was part of. */
export interface CommandRow extends Step {
  response_id: number;
  project_id: number;
  session_id: string;
  occurred_at: number;
  prompt: string;
}

/** A command worth running again, in History's *Commands* (3.7): one row
 *  however often it ran, as it can be typed again - without the `cd` (that
 *  is `cwd`), the `| tail` and the commits around it. The rest is its last
 *  run's step. */
export interface Reusable {
  key: string;
  body: string;
  cwd: string;
  /** How often it ran in the window, how often that failed, and when last. */
  n: number;
  failed: number;
  last_failed: number;
  at: number;
  /** The step of its last run. */
  step: number;
  title: string;
  tool: string;
  output: string;
  status: string;
  response_id: number;
  project_id: number;
  session_id: string;
  prompt: string;
}

/** What a command row needs to be explained or saved. */
type CommandLike = { body: string; title?: string; cwd?: string; tool?: string };

/** Ask AI what a command does - asked at once in the Ask sheet, where a
 *  follow-up question can go after it (3.7). With AI off, say where it is. */
export function explainCommand(c: CommandLike, pid: number, question = 'Explain what this does') {
  if (!app.settings.ai_enabled) {
    app.say('AI is off. Switch it on in Settings › Thinking with you.', 'tan',
      () => app.openSheet('settings', { section: 'smart' }), 'Open');
    return;
  }
  const project = app.projects.find(p => p.id === pid)?.name;
  const text = [c.title ? `Claude's own description of it: ${c.title}` : '',
    `Command (${c.tool === 'PowerShell' ? 'PowerShell' : 'bash'}):\n${c.body}`,
    `Run in: ${c.cwd || 'the project folder'}${project ? ` (the project is called ${project})` : ''}`].join('\n\n').trim();
  app.act('aiAsk', { kind: 'command', label: firstLine(c.body, 80), project_id: pid, text }, question);
}

/** The command with its folder, as one line to paste in a terminal. */
export function withFolder(c: CommandLike) {
  if (!c.cwd) return c.body;
  const to = /\s/.test(c.cwd) ? `"${c.cwd}"` : c.cwd;
  return `cd ${to}${c.tool === 'PowerShell' ? ';' : ' &&'} ${c.body}`;
}

/** Into the Commands tab, under "From sessions". A full path becomes the
 *  command's folder; a folder inside the project stays in the line. */
export function saveCommand(c: CommandLike, pid: number) {
  const full = !!c.cwd && /^([a-z]:|[\\/~])/i.test(c.cwd);
  app.act('saveCommand', {
    title: c.title || '', body: full ? c.body : withFolder(c), project_id: pid,
    shell: c.tool === 'PowerShell' ? 'powershell' : 'bash', cwd: full ? c.cwd : '',
  });
}

/** A session's heading in a feed grouped by session: its turns (or
 *  commands) in the window, its title, its first and last. */
export interface SessionHead { n: number; first_at: number; last_at: number; title: string; model?: string }

/** Who a message went to, as a person reads it: a session's name stays; an
 *  address (a pipe) is "another session", an agent's raw id "an agent". */
export function peerName(to: string): string {
  if (!to) return 'someone';
  if (/^uds:|\\pipe\\/i.test(to)) return 'another session';
  if (/^a[0-9a-f]{12,}$/i.test(to)) return 'an agent';
  return to;
}

/** A Claude session, as the feed heads it while showing only that session. */
export interface SessionInfo {
  session_id: string;
  title: string;
  model: string;
  models: string;
  branch: string;
  cwd: string;
  started_at: number;
  ended_at: number;
  turns: number;
  commands: number;
  agents: number;
  messages?: number;
  first_at: number;
  last_at: number;
  /** What it used, its agents too (3.20); null when nothing is counted. */
  tokens?: { tokens: number; cost: number; unpriced: number; context: number; peak: number } | null;
}


/** Only the turns that ran commands, launched agents, or sent messages. */
export type StepFilter = '' | 'commands' | 'agents' | 'messages';

/** What the feed lists: turns, or only the commands Claude ran (3.5). */
export type HistoryView = 'turns' | 'commands';

export interface DayGroup<T = Response> { key: string; label: string; hint: string; count: number; items: T[] }

/** Rows in Claude sessions - by key, never by run: clearing a search puts
 *  the sort back a moment before the re-ordered rows arrive, and a run-based
 *  grouping produced the same heading twice. A heading counts its whole
 *  session, not just the part loaded. Days went in 3.11: once sessions were
 *  there, a day heading only cut a session in two. */
function buildGroups<T>(rows: T[], at: (r: T) => number, sid: (r: T) => string,
  heads: Record<string, SessionHead>): DayGroup<T>[] {
  const groups = new Map<string, DayGroup<T>>();
  for (const r of rows) {
    const id = sid(r);
    const h = heads[id];
    const key = `s:${id || 'none'}`;
    let g = groups.get(key);
    if (!g) {
      g = { key, items: [], count: 0, ...(id ? { label: h?.title || 'Untitled session', hint: sessionHint(h, at(r)) }
        : { label: 'Not from a session', hint: '' }) };
      groups.set(key, g);
    }
    g.items.push(r);
  }
  return [...groups.values()].map(g => ({ ...g, count: heads[g.key.slice(2)]?.n || g.items.length }));
}

/** "yesterday · 3 h 40 min" - when a session started, and how long it ran
 *  (from its first turn here to its last). */
function sessionHint(h: SessionHead | undefined, fallback: number): string {
  if (!h) return fmtDate(fallback);
  const mins = Math.round((h.last_at - h.first_at) / 60);
  const span = mins < 10 ? '' : mins < 60 ? `${mins} min`
    : mins < 48 * 60 ? `${Math.floor(mins / 60)} h${mins % 60 ? ` ${mins % 60} min` : ''}`
      : `${Math.round(mins / 1440)} days`;
  return span ? `${fmtDate(h.first_at)} · ${span}` : fmtDate(h.first_at);
}

interface Counts { here: number; all_time: number; untagged: number; everywhere: number }

/** Where the reader was (3.9): the row at the top of the pane and how far
 *  above the pane's edge it started, the scroll offset as a fallback, how
 *  many rows were loaded, and which list it was. */
interface Place { row: string; off: number; top: number; n: number; view: string; query: string }

/** Past this far down the feed (px), *Back to top* shows: a screen or so. */
const TO_TOP_AFTER = 800;

/** Characters before a response shows its start and a Show all. */
const FOLD_AFTER = 1400;

class History {
  items = $state<Response[]>([]);
  total = $state(0);
  loading = $state(false);
  range = $state('week');
  tag = $state('');
  /** Searching every project, after "+N in other projects". */
  global = $state(false);
  /** "substring" when no whole word matched and the server fell back. */
  matched = $state('');
  /** The query the items on screen were loaded with. Marks, excerpts and the
   *  grouping read this, not the box: the box runs ahead of the results by
   *  a debounce and a round trip, and marks for words the list was not
   *  searched for mark nothing useful. */
  query = $state('');

  // Sets are reassigned, never mutated.
  selected = $state(new Set<number>());
  /* Expanded is a default plus exceptions: `expandAll` is the default and
   * `expanded` holds the cards flipped against it. */
  expanded = $state(new Set<number>());
  expandAll = $state(false);
  // Folded session headings: a default plus exceptions, the way `expandAll`
  // and `expanded` work for cards. For the place, never a setting (3.5).
  foldAll = $state(false);
  foldFlip = $state(new Set<string>());
  /** Cards whose whole prompt is showing. */
  promptOpen = $state(new Set<number>());

  /* The hits the header box steps through. The list is read back out of the
   * DOM rather than counted from the text: a card that is collapsed,
   * excerpted or not loaded yet draws a different number of marks than its
   * body contains, and a counter that disagrees with what it counts is worse
   * than none. */
  count = $state(0);
  pos = $state(-1);
  counts = $state<Counts | null>(null);
  private hits: HTMLElement[] = [];

  /** A response opened whole, read-only (the peek sheet). */
  peek = $state<Response | null>(null);

  /** One Claude session's turns, in the order they happened (3.4). */
  session = $state('');
  sessionInfo = $state<SessionInfo | null>(null);
  /** Only turns that ran commands / launched agents / sent messages. */
  has = $state<StepFilter>('');
  /** Turns, or only the commands Claude ran (3.5) - for the place. */
  view = $state<HistoryView>('turns');
  /** The session headings of the feed: from the first page. */
  heads = $state<Record<string, SessionHead>>({});
  /** *Commands*: the ones worth running again, each once (`reuse`, 3.7) -
   *  or with `cmdAll` every command Claude ran, in order (`cmds`). */
  reuse = $state<Reusable[]>([]);
  cmds = $state<CommandRow[]>([]);
  cmdTotal = $state(0);
  /** Lines with nothing worth running again in them (the hidden_commands
   *  setting, and the one-off scripts), and how many lines there were. */
  cmdHidden = $state(0);
  cmdLines = $state(0);
  cmdAll = $state(false);
  /** Commands left out of a long list for having run only once - and
   *  whether to show them anyway. */
  cmdOnce = $state(0);
  showOnce = $state(false);
  cmdHeads = $state<Record<string, SessionHead>>({});
  /** Cards whose steps are open, and the steps loaded so far. Reassigned. */
  stepsOpen = $state(new Set<number>());
  steps = $state(new Map<number, Step[]>());

  /** The feed's column (where the marks are) and its scroller. */
  root: HTMLElement | null = null;
  scroller: HTMLElement | null = null;
  /** Far enough down that *Back to top* is worth showing. */
  scrolledDown = $state(false);
  /** Turns a sync put above the reader (3.18): the button offers them, and
   *  nothing on screen moves. Cleared at the top. */
  newAbove = $state(0);

  private seq = 0;
  private rangeBefore = '';
  /** Where the reader was when the tab was left (3.9). */
  private place: Place | null = null;

  get searching() { return !!this.query.trim(); }
  get commandsOnly() { return this.view === 'commands'; }
  /** The rows of *Commands* on screen, whichever list it is. */
  get cmdCount() { return this.cmdAll ? this.cmds.length : this.reuse.length; }
  /** Most run first, or the latest first. */
  get cmdSort(): 'runs' | 'recent' { return app.setting('commands_sort') === 'recent' ? 'recent' : 'runs'; }
  /** Newest first for reading; a search ranks by best match. */
  get sort() { return this.searching ? 'relevance' : this.session ? 'oldest' : 'newest'; }
  get rangeLabel() {
    return app.ranges.find(r => r.key === this.range)?.label || 'All time';
  }

  /** True when the window, and not a filter, is what emptied the screen. */
  get hiddenByRange() {
    return !this.loading && !this.items.length && this.range !== 'all'
      && !this.searching && !!app.pid && (app.overview.summary.responses || 0) > 0;
  }

  /* In sessions - a search ranks, and one session reads in order, ungrouped. */
  groups = $derived.by<DayGroup[]>(() => {
    if (this.sort !== 'newest') return [{ key: 'all', label: '', hint: '', count: this.items.length, items: this.items }];
    return buildGroups(this.items, r => r.occurred_at, r => r.session_id || '', this.heads);
  });

  /** *Every command*, in sessions - one session's in order. */
  cmdGroups = $derived.by<DayGroup<CommandRow>[]>(() => {
    if (this.searching || this.session) return [{ key: 'all', label: '', hint: '', count: this.cmds.length, items: this.cmds }];
    return buildGroups(this.cmds, r => r.at, r => r.session_id, this.cmdHeads);
  });

  get anyUnfolded() {
    if (this.commandsOnly && !this.cmdAll) return false;
    return (this.commandsOnly ? this.cmdGroups : this.groups).some(g => g.label && !this.isFolded(g.key));
  }
  get anyLong() { return this.items.some(r => this.isLong(r)); }

  /* ── loading ──────────────────────────────────────────────────────────── */
  /** The query string for a page. `q` is the box for a fresh load, and the
   *  query already on screen for the next page of it. */
  params(offset = 0, q = this.query) {
    q = q.trim() ? q : '';
    return {
      limit: 40, offset, sort: q ? 'relevance' : 'newest', range: this.range,
      ...(q ? { q } : { heads: true }),
      tag: this.tag, has: this.has,
      ...(this.global ? {} : { project_id: app.pid }),
      // A session is read whole and in order, whatever the window says.
      ...(this.session ? { session: this.session, range: 'all', sort: q ? 'relevance' : 'oldest' } : {}),
    };
  }

  /** A new place: its own window, filters and folds. */
  reset() {
    this.seq += 1;
    this.scrolledDown = false;
    this.newAbove = 0;
    this.place = null;
    this.items = [];
    this.total = 0;
    this.query = '';
    this.range = app.setting('default_range') || 'week';
    this.tag = '';
    this.global = false;
    this.rangeBefore = '';
    this.expandAll = !!app.setting('entries_expanded');
    this.expanded = new Set();
    this.foldAll = false;
    this.foldFlip = new Set();
    this.promptOpen = new Set();
    this.selected = new Set();
    this.counts = null;
    this.pos = -1;
    this.session = '';
    this.sessionInfo = null;
    this.has = '';
    this.stepsOpen = new Set();
    this.steps = new Map();
    this.view = 'turns';
    this.heads = {};
    this.cmds = [];
    this.reuse = [];
    this.cmdTotal = 0;
    this.cmdHidden = 0;
    this.cmdLines = 0;
    this.cmdOnce = 0;
    this.showOnce = false;
    this.cmdAll = false;
  }

  async reload() {
    if (this.commandsOnly) return this.reloadCommands();
    if (!app.pid && !this.global) { this.items = []; this.total = 0; this.query = ''; return; }
    const seq = ++this.seq;
    const asked = app.q;
    this.loading = true;
    this.pos = -1;
    try {
      const page = await GET(`/api/responses${qs(this.params(0, asked))}`);
      if (seq !== this.seq) return;
      this.items = page.items;
      this.total = page.total;
      this.matched = page.matched || '';
      this.heads = page.sessions || {};
      this.query = asked.trim() ? asked : '';
      this.selected = new Set();
      this.scroller?.scrollTo({ top: 0 });
    } catch (error) { app.fail(error); } finally {
      if (seq === this.seq) this.loading = false;
    }
    if (seq !== this.seq) return;
    this.loadCounts();
    await this.afterHitsChange();
    if (this.foldAll || this.foldFlip.size) this.fillFeed();
  }

  /* ── keeping the reader's place (3.9) ─────────────────────────────────── */
  /* The tab is only hidden while another shows, but a hidden scroller loses
   * its scrollTop, and coming back reloaded the feed and scrolled it to the
   * top - wherever the user had been reading. The place is kept as the row
   * at the top of the pane and how far above the pane's edge it started: a
   * scroll offset alone would slide by every turn a sync puts above it. */

  /** The row at the top of the pane, now - null with nothing on screen. */
  private measure(): Place | null {
    const el = this.scroller;
    const n = this.commandsOnly ? this.cmdCount : this.items.length;
    if (!el || !this.root || !el.clientHeight || !n) return null;
    const top = el.getBoundingClientRect().top;
    let row = '';
    let off = 0;
    for (const it of this.root.querySelectorAll<HTMLElement>('[data-row]')) {
      const box = it.getBoundingClientRect();
      if (box.bottom > top) { row = it.dataset.row || ''; off = box.top - top; break; }
    }
    return { row, off, top: el.scrollTop, n, view: `${this.view}|${this.cmdAll}`, query: this.query };
  }

  /** Leaving the tab: remember where the reader was. */
  remember() { this.place = this.measure() || this.place; }

  /** Back to the tab - or the feed asked again while on it, by a sync:
   *  the rows asked again (new turns too), and the same place. */
  async enter() {
    const at = this.place || this.measure();
    this.place = null;
    // A search cleared by the tab switch, or another list: a fresh feed.
    if (!at || at.query !== (app.q.trim() ? app.q : '') || at.view !== `${this.view}|${this.cmdAll}`) { this.newAbove = 0; return this.reload(); }
    await tick();
    this.restore(at);
    return this.refresh(at);
  }

  private restore(at: Place) {
    const el = this.scroller;
    if (!el) return;
    const row = at.row ? this.root?.querySelector<HTMLElement>(`[data-row="${CSS.escape(at.row)}"]`) : null;
    if (row) el.scrollTop += row.getBoundingClientRect().top - el.getBoundingClientRect().top - at.off;
    else el.scrollTop = at.top;
    this.scrolledDown = el.scrollTop > TO_TOP_AFTER;
  }

  /** The first page again, as long as what was loaded, without the scroll
   *  to the top that a new filter means. */
  private async refresh(at: Place) {
    const seq = ++this.seq;
    const had = new Set(this.items.map(r => r.id));
    const limit = Math.min(300, Math.max(40, at.n));
    this.loading = true;
    try {
      if (this.commandsOnly) {
        if (!app.pid) return;
        const page = await GET(`${this.cmdUrl}${qs({ ...this.cmdParams(0), limit })}`);
        if (seq !== this.seq) return;
        if (this.cmdAll) {
          this.cmds = page.items;
          this.cmdHeads = page.sessions || {};
        } else {
          this.reuse = page.items;
          this.cmdHidden = page.hidden || 0;
          this.cmdLines = page.lines || 0;
          this.cmdOnce = page.once || 0;
        }
        this.cmdTotal = page.total;
      } else {
        if (!app.pid && !this.global) return;
        const page = await GET(`/api/responses${qs({ ...this.params(0), limit })}`);
        if (seq !== this.seq) return;
        this.items = page.items;
        this.total = page.total;
        this.matched = page.matched || '';
        this.heads = page.sessions || {};
        const ids = new Set(this.items.map(r => r.id));
        if ([...this.selected].some(id => !ids.has(id))) this.selected = new Set([...this.selected].filter(id => ids.has(id)));
      }
    } catch (error) { app.fail(error); } finally {
      if (seq === this.seq) this.loading = false;
    }
    if (seq !== this.seq) return;
    // At the top, new turns just appear; further down they wait behind the
    // button. A list in time order (one session) grows at its end: no button.
    const atTop = at.top < 40;
    const fresh = this.commandsOnly || this.session || this.query.trim() || !had.size ? 0 : this.items.filter(r => !had.has(r.id)).length;
    if (!atTop && fresh) this.newAbove += fresh;
    await tick();
    if (atTop) {
      if (this.scroller) this.scroller.scrollTop = 0;
      this.newAbove = 0;
      await this.afterHitsChange();
      return;
    }
    // Further down than one request reaches: the pages after it, a few.
    for (let i = 0; i < 4 && at.row && !this.root?.querySelector(`[data-row="${CSS.escape(at.row)}"]`)
      && (this.commandsOnly ? this.cmdCount < this.cmdTotal : this.items.length < this.total); i += 1) {
      await this.loadMore();
      await tick();
    }
    this.restore(at);
    await this.afterHitsChange();
  }

  /* ── the commands (3.5; worth running again since 3.7) ────────────────── */
  private get cmdUrl() { return this.cmdAll ? '/api/steps/commands' : '/api/steps/reusable'; }

  private cmdParams(offset = 0, q = this.query) {
    return {
      project_id: app.pid, offset, limit: 60, range: this.session ? 'all' : this.range,
      ...(q.trim() ? { q: q.trim() } : this.cmdAll ? { heads: true } : {}),
      ...(this.session ? { session: this.session } : {}),
      ...(this.cmdAll ? {} : { sort: this.cmdSort, once: this.showOnce }),
    };
  }

  async reloadCommands() {
    if (!app.pid) { this.cmds = []; this.reuse = []; this.cmdTotal = 0; return; }
    const seq = ++this.seq;
    const asked = app.q;
    this.loading = true;
    try {
      const page = await GET(`${this.cmdUrl}${qs(this.cmdParams(0, asked))}`);
      if (seq !== this.seq) return;
      if (this.cmdAll) {
        this.cmds = page.items;
        this.reuse = [];
        this.cmdHeads = page.sessions || {};
      } else {
        this.reuse = page.items;
        this.cmds = [];
        this.cmdHidden = page.hidden || 0;
        this.cmdLines = page.lines || 0;
        this.cmdOnce = page.once || 0;
      }
      this.cmdTotal = page.total;
      this.query = asked.trim() ? asked : '';
      this.count = 0;
      this.scroller?.scrollTo({ top: 0 });
    } catch (error) { app.fail(error); } finally {
      if (seq === this.seq) this.loading = false;
    }
    if (seq === this.seq) this.fillFeed();
  }

  async moreCommands() {
    if (this.loading || this.cmdCount >= this.cmdTotal) return;
    const seq = this.seq;
    this.loading = true;
    try {
      const page = await GET(`${this.cmdUrl}${qs(this.cmdParams(this.cmdCount))}`);
      if (seq !== this.seq) return;
      if (this.cmdAll) {
        const have = new Set(this.cmds.map(c => c.id));
        this.cmds = [...this.cmds, ...page.items.filter((c: CommandRow) => !have.has(c.id))];
      } else {
        const have = new Set(this.reuse.map(c => c.key));
        this.reuse = [...this.reuse, ...page.items.filter((c: Reusable) => !have.has(c.key))];
      }
      this.cmdTotal = page.total;
    } catch (error) { app.fail(error); } finally {
      if (seq === this.seq) this.loading = false;
    }
  }

  /** The commands worth running again, or every command Claude ran. */
  setCmdAll(all: boolean) {
    if (this.cmdAll === all) return undefined;
    this.cmdAll = all;
    return this.reloadCommands();
  }

  /** The ones that ran only once, in a long list or out of it. */
  toggleOnce() {
    this.showOnce = !this.showOnce;
    return this.reloadCommands();
  }

  setCmdSort(sort: 'runs' | 'recent') {
    if (sort === this.cmdSort) return;
    // Global, not per project: how a person likes a list read.
    app.setSetting('commands_sort', sort).then(() => this.reloadCommands());
  }

  /** Never show commands like this one again: an entry in the
   *  hidden_commands setting, with an Undo. The settings hook reloads. */
  async hideCommands(entry: string) {
    entry = entry.trim();
    const have = (app.settings.hidden_commands || []) as string[];
    if (!entry || have.some(h => h.toLowerCase() === entry.toLowerCase())) return;
    await app.setSetting('hidden_commands', [...have, entry]);
    app.say(`Hidden: ${entry}. Settings › Commands has the list.`, 'tan',
      () => app.setSetting('hidden_commands', ((app.settings.hidden_commands || []) as string[]).filter(h => h !== entry)), 'Undo');
  }

  /** The hidden_commands setting changed: every turn's steps are marked
   *  again, and the commands view asks again. */
  hiddenChanged() {
    this.steps = new Map();
    this.stepsAsked.clear();
    if (this.commandsOnly && app.view === 'place' && app.tab === 'responses') this.reloadCommands();
  }

  setView(view: HistoryView) {
    if (this.view === view) return undefined;
    this.view = view;
    return this.reload();
  }

  async loadMore() {
    if (this.commandsOnly) return this.moreCommands();
    if (this.loading || this.items.length >= this.total) return;
    const seq = this.seq;
    this.loading = true;
    try {
      const page = await GET(`/api/responses${qs(this.params(this.items.length))}`);
      if (seq !== this.seq) return;
      const have = new Set(this.items.map(r => r.id));
      this.items = [...this.items, ...page.items.filter((r: Response) => !have.has(r.id))];
      this.total = page.total;
    } catch (error) { app.fail(error); } finally {
      if (seq === this.seq) this.loading = false;
    }
    await this.afterHitsChange();
  }

  onScroll() {
    const el = this.scroller;
    if (!el) return;
    this.scrolledDown = el.scrollTop > TO_TOP_AFTER;
    if (el.scrollTop < 40) this.newAbove = 0;
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 500) this.loadMore();
  }

  backToTop() {
    this.newAbove = 0;
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.scroller?.scrollTo({ top: 0, behavior: calm ? 'auto' : 'smooth' });
  }

  /** Folded sessions are short, and a feed shorter than its pane never scrolls
   *  - so it would never ask for the next page. Ask here instead. */
  async fillFeed(rounds = 8) {
    await tick();
    const el = this.scroller;
    const done = this.commandsOnly ? this.cmdCount >= this.cmdTotal : this.items.length >= this.total;
    if (!el || rounds <= 0 || this.loading || done) return;
    // Hidden (another tab is showing): it measures as zero and would load
    // every page.
    if (!el.clientHeight) return;
    if (el.scrollHeight - el.clientHeight > 500) return;
    await this.loadMore();
    return this.fillFeed(rounds - 1);
  }

  /* ── filters ──────────────────────────────────────────────────────────── */
  setRange(key: string) { this.range = key; this.rangeBefore = ''; return this.reload(); }

  setTagFilter(tag: string) {
    this.tag = this.tag === tag ? '' : tag;
    this.stepAside();
    return this.reload();
  }

  /** Only the turns that ran commands, or launched agents - their steps open. */
  setHas(has: StepFilter) {
    this.has = this.has === has ? '' : has;
    this.stepAside();
    return this.reload();
  }

  /** A tag, or the turns that launched agents: a question about all time, so
   *  the window steps aside while one is on. */
  private stepAside() {
    const asked = !!(this.has || this.tag);
    if (asked && this.range !== 'all') { this.rangeBefore ||= this.range; this.range = 'all'; }
    else if (!asked && this.rangeBefore) { this.range = this.rangeBefore; this.rangeBefore = ''; }
  }

  /** The tags on this place's responses, for the view menu (3.16). */
  placeTags = $state<{ name: string; n: number }[]>([]);
  async loadTags() {
    const pid = app.pid;
    this.placeTags = [];
    if (!pid) return;
    try { const tags = await GET(`/api/tags?project_id=${pid}`); if (pid === app.pid) this.placeTags = tags; } catch { /* the menu goes without */ }
  }

  /** One session's turns, oldest first, under a heading that says what it
   *  was. Leaving it puts the feed back as it was. */
  async showSession(sessionId: string) {
    if (!sessionId) return;
    if (app.tab !== 'responses') await app.setTab('responses');
    this.session = sessionId;
    this.sessionInfo = null;
    const loading = this.reload();
    try { this.sessionInfo = await GET(`/api/claude-sessions/${encodeURIComponent(sessionId)}`); } catch { /* the heading waits */ }
    await loading;
  }

  leaveSession() { this.session = ''; this.sessionInfo = null; return this.reload(); }

  /* ── what Claude did: commands and agents (3.4) ─────────────────────── */
  hasSteps(r: Response) { return !!(r.commands || r.agents || r.messages); }

  async toggleSteps(r: Response, open = !this.stepsOpen.has(r.id)) {
    const next = new Set(this.stepsOpen);
    if (open) next.add(r.id); else next.delete(r.id);
    this.stepsOpen = next;
    if (open) await this.loadSteps(r.id);
  }

  /** One request per turn, however many ask: every card's effect re-runs
   *  when any card's steps arrive (the Map is reassigned), and without this
   *  forty open cards asked again and again until the browser ran out. */
  private stepsAsked = new Map<number, Promise<Step[]>>();

  loadSteps(id: number): Promise<Step[]> {
    const have = this.steps.get(id);
    if (have) return Promise.resolve(have);
    let asked = this.stepsAsked.get(id);
    if (!asked) {
      asked = GET(`/api/responses/${id}/steps`).then(({ items }) => {
        this.steps = new Map(this.steps).set(id, items);
        return items as Step[];
      }).catch((error) => { app.fail(error); return [] as Step[]; })
        .finally(() => this.stepsAsked.delete(id));
      this.stepsAsked.set(id, asked);
    }
    return asked;
  }

  async loadCounts() {
    if (!this.searching) { this.counts = null; return; }
    const asked = this.query;
    try {
      const counts = await GET(`/api/responses/counts${qs(this.params(0))}`);
      if (this.query === asked) this.counts = counts;
    } catch { this.counts = null; }
  }

  widen(what: 'range' | 'tag' | 'projects') {
    this.range = 'all';
    this.rangeBefore = '';
    if (what !== 'range') this.tag = '';
    if (what === 'projects') this.global = true;
    return this.reload();
  }

  /* ── hits ─────────────────────────────────────────────────────────────── */
  refreshHits() {
    this.hits = this.root
      ? Array.from(this.root.querySelectorAll<HTMLElement>('mark.hit')).filter(el => el.getClientRects().length)
      : [];
    this.count = this.hits.length;
    if (this.pos >= this.hits.length) this.pos = -1;
    this.paintHit();
  }

  async afterHitsChange() {
    await tick();
    this.refreshHits();
  }

  paintHit() {
    for (const el of this.hits) el.classList.remove('is-current');
    this.hits[this.pos]?.classList.add('is-current');
  }

  async gotoHit(delta: number) {
    this.refreshHits();
    if (!this.hits.length) return;
    const next = this.pos + delta;
    if (next >= this.hits.length) {
      // Running off the end pulls the next page in before it wraps.
      if (this.items.length < this.total && !this.loading) {
        await this.loadMore();
        this.refreshHits();
        this.gotoIndex(Math.min(next, this.hits.length - 1));
        return;
      }
      this.gotoIndex(0);
      return;
    }
    this.gotoIndex(next < 0 ? this.hits.length - 1 : next);
  }

  gotoIndex(i: number) {
    this.pos = i;
    this.paintHit();
    this.hits[i]?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  jumpToCard(id: number) {
    const mark = document.getElementById(`r-${id}`)?.querySelector<HTMLElement>('mark.hit');
    if (!mark) return;
    this.refreshHits();
    const i = this.hits.indexOf(mark);
    if (i >= 0) this.gotoIndex(i);
  }

  /* ── cards ────────────────────────────────────────────────────────────── */
  isLong(r: Response) { return r.char_count > FOLD_AFTER; }

  isExpanded(id: number) { return this.expandAll !== this.expanded.has(id); }

  /* A clamp is a height, and a height cannot be scrolled to. While
   * searching, the card already shows only the matching windows. */
  isClamped(r: Response) { return this.isLong(r) && !this.isExpanded(r.id) && !this.searching; }

  toggleExpand(id: number) {
    const next = new Set(this.expanded);
    if (next.has(id)) next.delete(id); else next.add(id);
    this.expanded = next;
    this.afterHitsChange();
  }

  setExpandAll(on: boolean) {
    this.expandAll = on;
    this.expanded = new Set();
    this.afterHitsChange();
  }

  /** The toolbar's button. What was last chosen is what opens next time: it
   *  is the setting, not a state of this screen. */
  chooseExpandAll(on: boolean) {
    this.setExpandAll(on);
    app.setHere('entries_expanded', on);
  }

  /** More than the two lines a card shows - worth a "show all". A guess
   *  by length and line breaks: measuring every card would cost a layout. */
  promptLong(r: Response) {
    const text = (r.prompt || '').trim();
    return text.length > 170 || text.split('\n').filter(l => l.trim()).length > 2;
  }

  /** Open or close a card's whole prompt - but not when the click ended a
   *  text selection, which is the user copying part of it. */
  togglePrompt(r: Response) {
    if (!this.promptLong(r) || String(window.getSelection() || '').trim()) return;
    const open = new Set(this.promptOpen);
    if (open.has(r.id)) open.delete(r.id); else open.add(r.id);
    this.promptOpen = open;
  }

  /* Folding a session hides its turns under the heading. Never while
   * searching: a folded match is a match nobody sees. */
  isFolded(key: string) {
    if (this.searching || key === 'all') return false;
    return this.foldAll !== this.foldFlip.has(key);
  }

  toggleFold(key: string) {
    const next = new Set(this.foldFlip);
    if (next.has(key)) next.delete(key); else next.add(key);
    this.foldFlip = next;
    this.afterFold();
  }

  /** Fold or unfold every session, for now. */
  setFoldAll(on: boolean) {
    this.foldAll = on;
    this.foldFlip = new Set();
    this.afterFold();
  }

  private async afterFold() { await this.afterHitsChange(); this.fillFeed(); }

  /* ── changing a response ──────────────────────────────────────────────── */
  /** The same response wherever it is on screen: the feed's row and the peek. */
  private each(id: number, fn: (r: Response) => void) {
    const row = this.items.find(x => x.id === id);
    if (row) fn(row);
    if (this.peek?.id === id && this.peek !== row) fn(this.peek);
  }

  async remove(r: Response) {
    if (!confirm('Delete this response? It will not come back on the next sync.')) return;
    try {
      await DELETE(`/api/responses/${r.id}`);
      this.items = this.items.filter(x => x.id !== r.id);
      this.total = Math.max(0, this.total - 1);
      if (this.selected.has(r.id)) this.toggleSelect(r.id);
      if (this.peek?.id === r.id) { this.peek = null; app.closeSheet('peek'); }
      app.refreshCounts();
      app.say('Response deleted.', 'rose');
      this.afterHitsChange();
    } catch (error) { app.fail(error); }
  }

  async saveTags(r: Response, tags: string[]) {
    try {
      const saved = await PATCH(`/api/responses/${r.id}`, { tags });
      r.tags = saved.tags;
      this.each(r.id, x => { x.tags = saved.tags; });
      app.tags = await GET('/api/tags');
    } catch (error) { app.fail(error); }
  }

  noteFrom(r: Response) { return app.sendTo('note', { response_id: r.id, project_id: r.project_id }); }

  todoFrom(r: Response) {
    return app.sendTo('todo', { response_id: r.id, text: firstLine(r.prompt || r.body, 200), project_id: r.project_id });
  }

  /* ── selection & bulk ─────────────────────────────────────────────────── */
  toggleSelect(id: number) {
    const next = new Set(this.selected);
    if (next.has(id)) next.delete(id); else next.add(id);
    this.selected = next;
  }

  clearSelection() { this.selected = new Set(); }

  async bulk(fields: Record<string, unknown>, message = 'Updated.') {
    const ids = [...this.selected];
    try {
      await POST('/api/responses/bulk', { ids, ...fields });
      this.clearSelection();
      await this.reload();
      app.refreshCounts();
      app.say(message, 'sage');
    } catch (error) { app.fail(error); }
  }

  bulkDelete() {
    const n = this.selected.size;
    if (!confirm(`Delete ${n} response${n === 1 ? '' : 's'}? They will not come back on the next sync.`)) return;
    return this.bulk({ action: 'delete' }, 'Deleted.');
  }

  /** A response belongs to the project whose session wrote it, so it only
   *  moves between projects - never to General. */
  bulkMove(project: { id: number; name: string }) {
    const n = this.selected.size;
    return this.bulk({ project_id: project.id }, `Moved ${n} to ${project.name}.`);
  }

  /* ── opening ──────────────────────────────────────────────────────────── */
  async openPeek(id: number) {
    try {
      this.peek = await GET(`/api/responses/${id}`);
      app.openSheet('peek', { id });
    } catch (error) { app.fail(error); }
  }

  /** A response in its project's feed: all time, the query applied, the
   *  card opened and ringed, its first match current. */
  async reveal(it: { id: number; project_id: number; at?: number; occurred_at?: number }, q = '') {
    await app.go(it.project_id, 'responses');
    this.view = 'turns';
    this.range = 'all';
    this.rangeBefore = '';
    this.tag = '';
    this.global = false;
    app.q = q || '';
    await this.reload();
    // Best match first, so it is nearly always on the first page - but a
    // loose query can rank it lower.
    for (let i = 0; i < 6 && !this.items.some(r => r.id === it.id) && this.items.length < this.total; i += 1) {
      await this.loadMore();
    }
    const row = this.items.find(r => r.id === it.id);
    if (!row) return this.openPeek(it.id);
    const key = `s:${row.session_id || 'none'}`;
    if (this.isFolded(key)) this.toggleFold(key);
    if (!this.isExpanded(it.id)) this.toggleExpand(it.id);
    await app.flash(`r-${it.id}`);
    setTimeout(() => this.jumpToCard(it.id), 120);
    return undefined;
  }

  /** Something was made from a response: count it on the card, and show it
   *  in the peek's "copied to" list. */
  async captured(responseId: number) {
    if (!responseId) return;
    const row = this.items.find(x => x.id === responseId);
    if (row) row.copies = (row.copies || 0) + 1;
    if (this.peek?.id === responseId) {
      try { this.peek = await GET(`/api/responses/${responseId}`); } catch { /* gone */ }
    }
  }
}

export const history = new History();
