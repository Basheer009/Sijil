/* The app's core state: where the window is, what it knows about every place,
 * and the few things every screen shares - settings, the toast, the one menu,
 * the one sheet, the sync. A screen keeps its own state in its own module and
 * reaches the shell through this object and `registry.ts`.
 *
 * Svelte 5 runes in a class: every `$state` field is reactive wherever it is
 * read. Sets and Maps that must be reactive are reassigned, never mutated, or
 * are SvelteSet/SvelteMap. */

import { tick } from 'svelte';
import { DELETE, FOCUS_PID, GET, PATCH, POST, URL_PARAMS } from './api';
import type { Anchor, Bootstrap, ClaudeLaunch, Overview, Project, ProjectGroup, Release, Settings, Summary } from './types';
import { kinds, sheets, tabs, text, views, type TabDef } from './registry';
import { fmtNum } from './format';
import { splash } from './splash';

/* ── settings that a project can override ──────────────────────────────────
 * A short list, not a copy of them all: theme, backups and sync only make
 * sense once, and a full copy per project would leave the user asking why
 * one project behaves differently. Read every one of these through
 * `app.setting(key)`, never `app.settings[key]`. */
export const OVERRIDABLE = [
  'project_tab', 'default_range', 'read_width', 'entries_expanded',
  'note_wrap', 'note_line_numbers', 'note_format',
  'scratch_font_size', 'note_margins', 'hidden_tabs',
  'claude_launchers',
] as const;
export type Overridable = (typeof OVERRIDABLE)[number];

const DEFAULT_SETTINGS = {
  theme: 'dark', entry_font_size: 13, read_width: 1100,
  tab_by_place: {}, place_overrides: {}, search_history: [],
} as unknown as Settings;

export type View = 'place' | 'home' | 'tools';

/** What a Claude Code session wrote through SijilMCP (3.11). */
export interface OutsideChange { kind: 'note' | 'todo' | 'sync' | 'run';
  action: 'added' | 'appended' | 'edited' | 'done' | 'reopened' | 'working' | 'asks' | 'answered' | 'failed' | 'stopped' | 'gone';
  id: number; project_id: number; title: string }

interface MenuState { id: string; anchor: Anchor; item: any }
interface SheetState { kind: string; props: Record<string, any> }
interface ToastState { text: string; tone: string; action: string }
type Action = (...args: any[]) => any;

class App {
  booted = $state(false);
  version = $state('');
  releases = $state<Release[]>([]);
  settings = $state<Settings>(DEFAULT_SETTINGS);
  colors = $state<string[]>([]);
  /** The order a new project takes the colours in (`config.COLOR_ORDER`). */
  /** The hidden_commands list as Settings shows it, in groups (3.7). */
  commandHideGroups = $state<[string, string[]][]>([]);
  ranges = $state<{ key: string; label: string }[]>([]);
  stats = $state<Record<string, number>>({});
  /** A newer Sijil, when a check found one (3.17); `version` '' is none. */
  update = $state<{ version: string; title?: string; url?: string; winget?: boolean; cannot?: string }>({ version: '' });
  /** The last update, when it did not work and the old Sijil came back (3.21). */
  updateFailed = $state<{ to?: string; why?: string; kept?: string; fresh?: boolean }>({});
  /** Claude Code is on this computer: a todo can be given to it (4.0). */
  claudeCode = $state(false);
  /** An update under way: what it does now, and how far. */
  updating = $state<{ stage: string; done?: number; total?: number; error?: string }>({ stage: '' });
  projects = $state<Project[]>([]);
  /** The rail's groups of projects (3.8), in their order. */
  groups = $state<ProjectGroup[]>([]);
  general = $state<Summary>({ notes: 0, todos: 0, media: 0 });
  todoCounts = $state({ open: 0, global_open: 0 });
  tags = $state<{ id: number; name: string; use_count: number }[]>([]);
  claudeMemAvailable = $state(false);
  /** Handed out once by the bootstrap; the What's new sheet reads them. */
  firstRun = $state<{ news: string[]; migrated: any; merged: any }>({ news: [], migrated: null, merged: null });

  /* What is on screen: a place - a project id, or 0 for General - and one of
   * its tabs; or a view of its own (the Dashboard). */
  view = $state<View>('place');
  pid = $state(0);
  tab = $state('responses');
  overview = $state<Overview>({ project: null, summary: { notes: 0, todos: 0, media: 0 }, folders: [], workspaces: [] });
  /** The header box: a search of whatever is on screen. Cleared on a move. */
  q = $state('');
  searchEl: HTMLInputElement | null = null;

  /* Windows. A project window stays on its project; the main window leaves a
   * place that has a window of its own to that window. */
  readonly focusPid: number | null = FOCUS_PID;
  openPlaces = $state<number[]>([]);

  toast = $state<ToastState>({ text: '', tone: 'tan', action: '' });
  // The callback is kept off the reactive state: the template only reads
  // `toast.action`, a label.
  private toastAction: Action | null = null;
  private toastTimer: ReturnType<typeof setTimeout> | undefined;

  menu = $state<MenuState | null>(null);
  /** The one sheet that is open - only one ever is. */
  sheet = $state<SheetState | null>(null);
  /** The Claude session sync, which the rail, the header and the launch
   *  screen all show. */
  syncing = $state(false);
  /** A sync of the live timer (3.18) is running: no spinner, no toast. */
  quietSync = $state(false);
  /** Whether a sync shows: the spinner on the Sync buttons. */
  get syncSpins() { return this.syncing && !this.quietSync; }
  lastSync = $state(0);
  /** The Claude Code sessions open on this machine now (3.14), asked every
   *  few seconds in every window: the rail and the header mark a project
   *  that has one. Claude Code's own per-process files, read by the server. */
  live = $state<any[]>([]);

  private actions = new Map<string, Action>();

  /* ── derived ──────────────────────────────────────────────────────────── */
  get focused() { return this.focusPid !== null; }
  get project(): Project | null { return this.projects.find(p => p.id === this.pid) || this.overview.project || null; }
  get anyModal() { return !!this.sheet; }
  /** The main window, still showing a place that now has a window of its own. */
  get away() { return !this.focused && this.view === 'place' && this.openPlaces.includes(this.pid); }
  get searching() { return !!this.q.trim(); }

  /** Every tab the place on screen could have, in order - before the user
   *  hid any (`hidden_tabs`). */
  get placeTabs(): TabDef[] {
    return [...tabs.values()].filter(t => !t.visible || t.visible(this.pid)).sort((a, b) => a.order - b.order);
  }
  /** The tabs the place shows by choice (`hidden_tabs`). Hiding every one
   *  leaves the first: a place with no tab has no way back to Settings' reason
   *  for it. */
  get shownTabs(): TabDef[] {
    const all = this.placeTabs;
    const hidden: string[] = this.setting('hidden_tabs') || [];
    const shown = all.filter(t => !hidden.includes(t.key));
    return shown.length ? shown : all.slice(0, 1);
  }
  /** The tab bar: the shown tabs, plus a hidden one while it is open - an
   *  item opened by name (a picture from search, a pasted image's Open)
   *  still lands in its tab, and the bar says where you are. */
  get tabs(): TabDef[] {
    const shown = this.shownTabs;
    if (this.view !== 'place' || shown.some(t => t.key === this.tab)) return shown;
    const here = this.placeTabs.find(t => t.key === this.tab);
    return here ? [...shown, here].sort((a, b) => a.order - b.order) : shown;
  }
  /** After the hidden tabs changed: off a tab that is no longer there. */
  leaveHiddenTab() {
    const shown = this.shownTabs;
    if (this.view === 'place' && !shown.some(t => t.key === this.tab) && shown[0]) this.setTab(shown[0].key);
  }
  get tabDef(): TabDef | undefined { return tabs.get(this.tab); }

  /** A setting as it applies here: the project's own value if it has one. */
  setting<K extends string>(key: K): any {
    const own = (this.settings.place_overrides || {})[String(this.pid)];
    return own && key in own ? own[key] : this.settings[key];
  }

  placeName(pid: number | null | undefined) {
    return pid ? (this.projects.find(p => p.id === pid)?.name || 'Project') : 'General';
  }

  /* ── actions other screens offer ──────────────────────────────────────────
   * A screen registers what it can do for others - `uploadImages`, `newNote`,
   * `openMedia`, `openSessions` - and anything calls it by name, without
   * importing that screen. A missing one is a quiet no-op. */
  provide(name: string, fn: Action) { this.actions.set(name, fn); }
  act(name: string, ...args: any[]) {
    const fn = this.actions.get(name);
    if (!fn) { console.warn(`No screen provides "${name}".`); return undefined; }
    return fn(...args);
  }
  has(name: string) { return this.actions.has(name); }

  /* ── boot ─────────────────────────────────────────────────────────────── */
  async boot() {
    let data: Bootstrap | null = null;
    try {
      data = await GET<Bootstrap>('/api/bootstrap');
      this.settings = { ...DEFAULT_SETTINGS, ...data.settings };
      this.projects = data.projects;
      this.groups = data.project_groups || [];
      this.general = data.general;
      this.stats = data.stats;
      this.colors = data.colors;
      this.commandHideGroups = data.command_hide_groups || [];
      this.claudeMemAvailable = !!data.claude_mem;
      this.update = { version: '', ...data.update };
      this.updateFailed = data.update_failed || {};
      this.claudeCode = !!data.claude_code;
      this.ranges = data.ranges || [];
      this.tags = data.tags || [];
      this.todoCounts = data.todos || this.todoCounts;
      this.version = data.version || '';
      this.releases = data.releases || [];
      this.applyTheme();
      splash.version(this.version);
      this.bridges();
      this.loadOpenPlaces();
      // pywebview paints a new window's title bar from the Windows theme.
      POST('/api/titlebar', {}).catch(() => {});
      for (const fn of this.bootHooks) fn(data);

      if (this.focused) {
        await this.go(this.focusPid!, URL_PARAMS.get('tab'), false);
        document.title = `${this.placeName(this.focusPid)} · Sijil`;
      } else {
        const last = this.settings.last_project_id;
        const start = this.projects.find(p => p.id === last) ? last
          : (last === 0 && this.settings.last_tab !== 'responses') ? 0
            : (this.projects[0]?.id || 0);
        await this.go(start, this.settings.last_tab, false);
        // What's new and the v1 welcome belong to the main window; a project
        // window opened beside it has nothing to announce.
        const migrated = data.migrated && Object.keys(data.migrated).length ? data.migrated : null;
        this.firstRun = { news: data.news || [], migrated, merged: data.merged };
        if (data.merged?.pages) {
          setTimeout(() => this.say(`Your ${data!.merged.pages} scratch item${data!.merged.pages === 1 ? ' is' : 's are'} in Notes now, in a folder called Scratch.`, 'sage'), 1200);
        }
        if ((data.news?.length || migrated) && sheets.has('news')) this.openSheet('news');
      }
      // Sijil opens where it was left (3.18) - Home too, which is no place.
      if (!this.focused && (URL_PARAMS.get('tab') === 'home' || (!URL_PARAMS.get('tab') && this.settings.last_tab === 'home'))) await this.act('openHome');
      else if (!this.focused && URL_PARAMS.get('tab') === 'dashboard') await this.act('openDashboard');
      if (!this.focused && this.updateFailed.fresh) await this.act('openTool', 'updates');
      if (URL_PARAMS.get('open')) {
        await this.openFromParams({ open: URL_PARAMS.get('open') || '', q: URL_PARAMS.get('q') || '' });
      }
    } catch (error) {
      this.fail(error);
    } finally {
      this.booted = true;
    }
    this.autoSync();
    this.watchLive();
    this.watchUpdates();
    // Syncing is the main window's job: two windows reading a gigabyte of
    // session logs at once helps nobody. The launch that converted a v1
    // notebook rescans once, which fills in the prompt of every response
    // filed before prompts were kept.
    const welcome = !!this.firstRun.migrated;
    const sync = !this.focused && (welcome || this.settings.sync_sessions_on_launch);
    if (!sync) { splash.hide(); return; }
    splash.allowSkip(1600);
    await this.syncSessions({ quiet: true, rescan: welcome, launch: true, splash: true });
    splash.hide();
  }

  /** Run once the bootstrap is in, before the first place is opened. */
  bootHooks: ((data: Bootstrap) => void)[] = [];

  /** What other windows - and the Python side - call on this one. */
  private bridges() {
    const w = window as any;
    // Another window (or the server) can bring this one to an item.
    w.sijilOpen = (params: any) => this.openFromParams(params);
    // ... and says when a place gains or loses a window of its own.
    w.sijilWindows = (places: number[]) => { this.openPlaces = Array.isArray(places) ? places : []; };
    // WebView2's right-click items, drawn in Sijil's menu (`EditMenu`).
    w.sijilMenu = (items: any[]) => this.act('openEditMenu', items);
    w.sijilCopyPath = (src: string) => this.act('copyMediaPath', null, src);
    // A Claude Code session wrote here through SijilMCP (3.11).
    w.sijilChanged = (c: OutsideChange) => this.changedOutside(c);
  }

  /** What a Claude Code session wrote (3.11): the counts and the list on
   *  screen follow, and a toast says what came - Claude's writes are never
   *  silent. An open note follows too, unless the user is typing in it. */
  changedOutside(c: OutsideChange) {
    // Another window read Claude's sessions (3.16): see `noteFiled`.
    if (c.kind === 'sync') { this.refreshLive(); return; }
    this.refreshCounts();
    for (const fn of this.changedHooks) fn(c);
    // A todo given to Claude (4.0): said when it needs the user, or is done.
    if (c.kind === 'run') {
      this.refreshLive();
      const how = c.action === 'asks' ? 'Claude needs you' : c.action === 'answered' ? 'Claude answered' : c.action === 'failed' ? 'Claude could not do' : '';
      if (how) this.say(`${how}: ${c.title}`, c.action === 'answered' ? 'sage' : 'amber', () => this.openItem('todo', { id: c.id, project_id: c.project_id || null }), 'Open');
      return;
    }
    const did = c.action === 'appended' ? 'added to a note' : c.action === 'edited' ? 'edited its note' : c.action === 'done' ? 'finished a todo'
      : c.action === 'reopened' ? 'reopened a todo' : c.kind === 'note' ? 'wrote a note' : 'added a todo';
    this.say(`Claude ${did}: ${c.title}`, 'sage', () => this.openItem(c.kind, { id: c.id, project_id: c.project_id || null }), 'Open');
  }

  /** Told when a Claude Code session changed something (3.11). */
  changedHooks: ((c: OutsideChange) => void)[] = [];

  /* ── theme & settings ─────────────────────────────────────────────────── */
  applyTheme() {
    const root = document.documentElement;
    root.classList.toggle('dark', this.settings.theme === 'dark');
    root.classList.toggle('light', this.settings.theme !== 'dark');
    root.style.setProperty('--entry-font', `${this.settings.entry_font_size}px`);
    this.previewWidth(this.setting('read_width'));
  }

  /** The reading column's width, live while a slider is dragged. 0 fills. */
  previewWidth(px: number | string) {
    const w = Number(px) || 0;
    document.documentElement.style.setProperty('--read-w', w ? `${w}px` : 'none');
  }

  readonly widthPresets = [{ label: 'Narrow', px: 800 }, { label: 'Comfortable', px: 1100 },
    { label: 'Wide', px: 1400 }, { label: 'Full width', px: 0 }];

  widthLabel(px: number) { const w = Number(px) || 0; return w ? `${w}px` : 'Full'; }

  /** Listeners for a setting changing - the editor re-reads wrap and line
   *  numbers, the feed reloads when pinning moves. */
  settingHooks: ((key: string, value: any) => void)[] = [];

  async setSetting(key: string, value: any) {
    (this.settings as any)[key] = value;
    this.applyTheme();
    try {
      this.settings = { ...DEFAULT_SETTINGS, ...(await PATCH<Settings>('/api/settings', { [key]: value })) };
    } catch (error) { this.fail(error); }
    this.applyTheme();
    if (key === 'project_order') await this.refreshProjects();
    for (const fn of this.settingHooks) fn(key, value);
  }

  toggleSetting(key: string) { return this.setSetting(key, !this.settings[key]); }

  /** A project's own value for an overridable setting; `undefined` puts it
   *  back to "same as everywhere". */
  async setPlaceSetting(pid: number, key: Overridable, value: any) {
    const all = { ...(this.settings.place_overrides || {}) };
    const own = { ...(all[String(pid)] || {}) };
    if (value === undefined) delete own[key]; else own[key] = value;
    if (Object.keys(own).length) all[String(pid)] = own; else delete all[String(pid)];
    await this.setSetting('place_overrides', all);
  }

  /** Set a setting where it applies on screen: the project's own value when
   *  it has one, else everywhere. The width menu and the editor's toggles
   *  use this, so a project that overrides them keeps its own. */
  setHere(key: string, value: any) {
    const own = (this.settings.place_overrides || {})[String(this.pid)];
    if (this.view === 'place' && own && key in own) return this.setPlaceSetting(this.pid, key as Overridable, value);
    return this.setSetting(key, value);
  }

  toggleHere(key: string) { return this.setHere(key, !this.setting(key)); }

  toggleTheme() { return this.setSetting('theme', this.settings.theme === 'dark' ? 'light' : 'dark'); }

  /** Coming back to the window: another window may have changed a setting,
   *  and anything may have added to the counts. */
  async syncFromOtherWindows() {
    this.loadOpenPlaces();
    try {
      const fresh = await GET<Settings>('/api/settings');
      const changed = Object.keys(fresh).filter(k => JSON.stringify(fresh[k]) !== JSON.stringify(this.settings[k]));
      this.settings = { ...DEFAULT_SETTINGS, ...fresh };
      if (changed.length) {
        this.applyTheme();
        for (const key of changed) for (const fn of this.settingHooks) fn(key, fresh[key]);
      }
      this.refreshCounts();
    } catch { /* the next focus tries again */ }
  }

  /* ── navigation ───────────────────────────────────────────────────────── */
  /** An old tab name lands where its content went. "memory" was a tab of
   *  its own before 2.3, "scratch" before 2.5. */
  tabKey(tab: string | null | undefined): string {
    if (!tab) return '';
    if (tab === 'scratch') return 'notes';
    if (tab === 'memory') { this.act('setDocsSide', 'memory'); return 'docs'; }
    return tab;
  }

  /** The tab a place opens on, by the "a project opens on" setting. */
  tabFor(pid: number) {
    const fallback = pid ? 'responses' : 'notes';
    const mode = this.setting('project_tab') || 'remember';
    if (mode === 'responses') return fallback;
    if (mode === 'keep') return this.tab || fallback;
    return this.tabKey((this.settings.tab_by_place || {})[String(pid)] || fallback);
  }

  /** Remember where each place was left. A project window keeps its tab, but
   *  never moves where the main window reopens. */
  rememberPlace() {
    const map = { ...(this.settings.tab_by_place || {}), [String(this.pid)]: this.tab };
    this.settings.tab_by_place = map;
    PATCH('/api/settings', this.focused ? { tab_by_place: map }
      : { last_project_id: this.pid, last_tab: this.tab, tab_by_place: map }).catch(() => {});
  }

  /** Save whatever is being typed on screen, before anything moves. */
  async leave() {
    if (this.view === 'place') await this.tabDef?.leave?.();
    else await views.get(this.view)?.leave?.();
  }

  /** Go to a place - a project, or 0 for General - and a tab; with no tab,
   *  the one that place opens on. */
  async go(pid: number, tab: string | null = null, remember = true) {
    if (this.elsewhere(pid)) return this.openWindow(pid, tab ? { tab } : {});
    const changed = pid !== this.pid || this.view !== 'place';
    const placeChanged = pid !== this.pid || !this.booted;
    await this.leave();
    this.view = 'place';
    this.pid = pid;
    if (placeChanged) for (const t of tabs.values()) t.reset?.(pid);
    // A tab asked for by name opens even when hidden; one chosen for the
    // place (remembered, the setting) must be shown.
    const asked = this.tabKey(tab);
    const can = (k: string) => (k === asked ? this.placeTabs : this.shownTabs).some(t => t.key === k);
    let next = asked || (changed ? this.tabFor(pid) : this.tab) || 'responses';
    if (!can(next)) next = pid ? 'responses' : 'notes';
    if (!can(next)) next = this.shownTabs[0]?.key || 'notes';
    this.tab = next;
    this.q = '';
    this.closeMenu();
    this.applyTheme();
    await Promise.all([this.loadOverview(), this.tabDef?.load()]);
    if (remember) this.rememberPlace();
  }

  async setTab(tab: string) {
    tab = this.tabKey(tab);
    if (tab === this.tab && this.view === 'place') return;
    if (!tabs.has(tab)) return;
    await this.leave();
    this.view = 'place';
    this.tab = tab;
    this.q = '';
    this.closeMenu();
    await this.tabDef?.load();
    this.rememberPlace();
  }

  /** Into a view of its own - Home, Tools. */
  async setView(view: View) {
    if (view === this.view) return;
    await this.leave();
    this.view = view;
    this.q = '';
    this.closeMenu();
  }

  /** Ctrl+Tab / Ctrl+Shift+Tab: the next or previous tab, wrapping. */
  cycleTab(delta: number) {
    const keys = this.tabs.map(t => t.key);
    if (!keys.length) return null;
    const at = this.view !== 'place' ? (delta > 0 ? -1 : keys.length) : keys.indexOf(this.tab);
    // The box being typed in lets go first: its blur is what saves an edit.
    const active = document.activeElement as HTMLElement | null;
    if (active && active !== document.body && !active.closest?.('.cm-editor')) active.blur();
    return this.setTab(keys[(at + delta + keys.length) % keys.length]);
  }

  async loadOverview() {
    const pid = this.pid;
    try {
      const overview = await GET<Overview>(`/api/overview?project_id=${pid}`);
      if (pid !== this.pid) return;
      this.overview = overview;
      await this.noteFiled(overview.filed || 0);
    } catch (error) {
      if ((error as any)?.status !== 404 || !pid || pid !== this.pid || this.focused) return this.fail(error);
      // The project went: its only session moved to another folder's (3.20.1).
      await this.refreshProjects();
      if (!this.projects.some(p => p.id === pid)) await this.go(this.projects[0]?.id || 0);
    }
  }

  /* What sync filed here (3.16). The server counts, per project, the syncs
   * that brought something; every window compares that with what it has on
   * screen - with each overview, and with the poll of open sessions, which
   * the server also nudges after a sync. Before this a project in a window of
   * its own showed the old list until its tab was left and entered again:
   * the sync had run in another window. */
  private filedFor = -1;
  private filedAt = 0;
  private async noteFiled(n: number) {
    const fresh = this.filedFor !== this.pid;
    const same = n === this.filedAt;
    this.filedFor = this.pid;
    this.filedAt = n;
    if (fresh || same) return;
    if (this.view !== 'place') {
      // The Dashboard's numbers; this window's own sync tells it itself.
      if (!this.syncing) for (const fn of this.syncHooks) fn({ created: 0, updated: 1, images: 0 });
      return;
    }
    if (this.tab === 'responses' || this.tab === 'media') await this.tabDef?.load();
  }

  async refreshProjects() {
    const [projects, stats, general, groups] = await Promise.all([
      GET<Project[]>('/api/projects'), GET('/api/stats'), GET<Overview>('/api/overview?project_id=0'),
      GET<ProjectGroup[]>('/api/project-groups'),
    ]);
    this.projects = projects;
    this.groups = groups;
    this.stats = stats;
    this.general = general.summary;
  }

  /** Counts changed somewhere: the tab badges, the rail, the header. */
  async refreshCounts() {
    await Promise.all([this.loadOverview(), this.refreshProjects()]);
  }

  /** Move a count on the header and tabs at once, before the server says so. */
  bumpSummary(key: keyof Summary, delta: number) {
    const s = { ...this.overview.summary } as any;
    s[key] = Math.max(0, (s[key] || 0) + delta);
    this.overview = { ...this.overview, summary: s };
  }

  /* ── windows ──────────────────────────────────────────────────────────── */
  async loadOpenPlaces() {
    try { this.openPlaces = (await GET('/api/windows')).places || []; } catch { /* a browser tab */ }
  }

  /** A place this window must not open itself: another place, from a project
   *  window - or, from the main window, a place that has a window of its own. */
  elsewhere(pid: number | null | undefined) {
    if (pid === null || pid === undefined) return false;
    return this.focused ? pid !== this.focusPid : this.openPlaces.includes(pid);
  }

  /** Close a place's own window and carry on with it here. */
  async bringBack(pid: number) {
    try { await POST('/api/windows/close', { project_id: pid }); } catch { /* already gone */ }
    this.openPlaces = this.openPlaces.filter(x => x !== pid);
    if (this.pid !== pid || this.view !== 'place') await this.go(pid);
    else await this.tabDef?.load();
  }

  /** A place in a window of its own: `pid` a project, 0 General, null the
   *  main window. `extra` can carry `open` ("kind:id:pid"), `q` and `tab`. */
  async openWindow(pid: number | null, extra: Record<string, string> = {}) {
    this.closeMenu();
    try {
      const result = await POST('/api/windows', { project_id: pid, ...extra });
      if (result.opened) return;
    } catch (error) { this.fail(error); return; }
    // No desktop window to make - a browser against `--no-window`. A tab of
    // its own does the same job.
    const params = new URLSearchParams({
      w: pid === null ? 'main' : `p${pid}`, ...(pid === null ? {} : { project: String(pid) }), ...extra,
    });
    window.open(`${location.origin}/?${params}`, `sijil-${pid ?? 'main'}`);
  }

  /** Another window, or this window's own URL: open an item ("note:12:3" -
   *  kind, id, project) and search for `q` in it. */
  async openFromParams({ open = '', q = '', tab = '' }: { open?: string; q?: string; tab?: string } = {}) {
    const [kind, id, pid] = String(open || '').split(':');
    if (tab === 'home') return this.act('openHome');
    if (tab === 'dashboard') return this.act('openDashboard');
    if (kind && Number(id)) {
      await this.revealItem({ kind, id: Number(id), project_id: Number(pid) || 0 }, q);
    } else if (tab && this.placeTabs.some(t => t.key === this.tabKey(tab))) {
      await this.setTab(this.tabKey(tab));
    }
    return undefined;
  }

  /* ── opening things ───────────────────────────────────────────────────── */
  /** Open something by kind where it lives - in this window, or in the
   *  window its place has. */
  async openItem(kind: string, item: any, q = '') {
    const def = kinds.get(kind);
    if (!def) return;
    const pid = def.placeOf ? def.placeOf(item) : (item.project_id || 0);
    if (pid !== null && this.elsewhere(pid)) {
      return this.openWindow(pid, { open: `${kind}:${item.id}:${pid}`, ...(q ? { q } : {}) });
    }
    await def.reveal(item, q);
  }

  /** The same, for a search hit: `it.kind` says what it is. */
  revealItem(it: any, q = '') { return this.openItem(it.kind, it, q); }

  /** Scroll to an element and ring it for a moment: "this one". */
  async flash(id: string) {
    await tick();
    requestAnimationFrame(() => {
      const el = document.getElementById(id);
      if (!el) return;
      el.scrollIntoView({ block: 'center' });
      el.classList.remove('flash');
      void el.offsetWidth;                       // restart the animation
      el.classList.add('flash');
      setTimeout(() => el.classList.remove('flash'), 1800);
    });
  }

  /**
   * Make a note or a todo out of a response, a note or a passage of either.
   * A copy, never a move: a response stays exactly what Claude said. The new
   * item keeps a pointer back, so the response can say where it went.
   */
  async sendTo(to: 'note' | 'todo', { text = '', response_id = 0, note_id = 0, project_id = null as number | null } = {}) {
    try {
      const result = await POST('/api/capture', {
        to, text, response_id, note_id,
        project_id: project_id ?? this.pid,
      });
      this.closeMenu();
      window.getSelection()?.removeAllRanges();
      for (const fn of this.capturedHooks) fn(result, { response_id, note_id });
      this.refreshCounts();
      this.say(`Saved to ${to === 'todo' ? 'a todo' : 'a note'}.`, 'sage', () => this.openItem(result.kind, result.item), 'Open');
      return result;
    } catch (error) { this.fail(error); return null; }
  }

  /** Told when something was copied out of a response or a note - the
   *  feed counts the copy on the card. */
  capturedHooks: ((result: any, from: { response_id: number; note_id: number }) => void)[] = [];

  /* ── small shared jobs ────────────────────────────────────────────────── */
  async copyText(value: string, what = 'Copied.') {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      const box = document.createElement('textarea');
      box.value = value;
      box.style.cssText = 'position:fixed;top:-1000px;opacity:0';
      document.body.appendChild(box);
      box.select();
      const ok = document.execCommand('copy');
      box.remove();
      if (!ok) { this.say('Could not reach the clipboard.', 'rose'); return; }
    }
    this.say(what, 'sage');
  }

  /** Show a file or folder in Explorer; nothing, the data folder. */
  reveal(path: string | null = null) { POST('/api/reveal', path ? { path } : {}).catch(e => this.fail(e)); }

  /* ── toast ────────────────────────────────────────────────────────────── */
  say(message: string, tone = 'tan', action: Action | null = null, label = 'Undo') {
    this.toastAction = action;
    this.toast = { text: message, tone, action: action ? label : '' };
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => {
      this.toastAction = null;
      this.toast = { text: '', tone, action: '' };
    }, action ? 6000 : 3600);
  }

  /** An error, in the words the server wrote for the user. */
  fail(error: unknown) {
    this.say(String((error as any)?.message || error), 'rose');
  }

  runToastAction() {
    const action = this.toastAction;
    this.toastAction = null;
    this.toast = { text: '', tone: this.toast.tone, action: '' };
    action?.();
  }

  /* ── the menu ─────────────────────────────────────────────────────────── */
  /** A menu under the button that was clicked; a second click closes it. */
  openMenu(id: string, event: MouseEvent, item: any = null) {
    if (this.menu?.id === id && this.menu.item === item) { this.closeMenu(); return; }
    const r = (event.currentTarget as HTMLElement).getBoundingClientRect();
    this.menu = { id, item, anchor: { left: r.left, right: r.right, top: r.top, bottom: r.bottom, alignRight: true } };
  }

  /** A right-click menu, from the point that was clicked. */
  openContextMenu(id: string, event: MouseEvent, item: any = null) {
    event.preventDefault();
    event.stopPropagation();
    const { clientX: x, clientY: y } = event;
    this.menu = { id, item, anchor: { left: x, right: x, top: y, bottom: y } };
  }

  /** A row that opens more rows (Lines…, Ask AI…, Move to…): the second menu
   *  where the first one was, about the same thing. */
  subMenu(id: string) { if (this.menu) this.menu = { ...this.menu, id }; }

  closeMenu() { this.menu = null; }

  /* ── sheets ───────────────────────────────────────────────────────────── */
  openSheet(kind: string, props: Record<string, any> = {}) {
    this.closeMenu();
    this.sheet = { kind, props };
  }

  closeSheet(kind?: string) {
    if (!kind || this.sheet?.kind === kind) this.sheet = null;
  }

  /* ── Claude sessions ──────────────────────────────────────────────────── */
  async syncSessions({ quiet = false, rescan = false, launch = false, splash: withSplash = false, live = false } = {}) {
    if (this.syncing) return;
    this.syncing = true;
    this.quietSync = live;
    if (!quiet) this.say('Reading Claude sessions…', 'tan');
    // The launch screen asks how far the sync has got; the sync itself is one
    // request that answers when it is done.
    let polling: ReturnType<typeof setInterval> | undefined;
    if (withSplash) {
      polling = setInterval(async () => {
        try { splash.progress(await GET('/api/sessions/progress')); } catch { /* next tick */ }
      }, 140);
    }
    try {
      const result = await POST('/api/sessions/sync', { rescan, launch });
      this.lastSync = this.fullSyncAt = Date.now() / 1000;
      if (withSplash) {
        const bits: string[] = [];
        if (result.created) bits.push(`${fmtNum(result.created)} new response${result.created === 1 ? '' : 's'}`);
        if (result.images) bits.push(`${fmtNum(result.images)} image${result.images === 1 ? '' : 's'}`);
        splash.result(bits.length ? `${bits.join(' · ')} from Claude` : result.missing ? 'No Claude Code sessions yet' : 'Everything from Claude is here');
      }
      if (result.created || result.updated || result.images) {
        await this.refreshCounts();
        if (!this.pid && this.projects.length && this.tab === 'responses') await this.go(this.projects[0].id);
        if (result.created && !withSplash && !live) {
          const where = result.workspaces.slice(0, 3).map((w: any) => `${w.project} ${w.created}`).join(' · ');
          this.say(`${result.created} new from Claude — ${where}`, 'sage', () => this.act('openSessions'), 'Details');
        }
      } else if (!quiet) {
        // No Claude Code on this computer yet (or never used): say so, not "all here".
        this.say(result.missing ? result.error : 'Everything from Claude is already here.', result.missing ? 'tan' : 'sage');
      }
      for (const fn of this.syncHooks) fn(result);
    } catch (error) {
      if (!quiet) this.fail(error);
      if (withSplash) splash.result('');
    } finally {
      clearInterval(polling);
      this.syncing = false;
      this.quietSync = false;
    }
  }

  syncHooks: ((result: any) => void)[] = [];

  /* Live sync (3.18; a timer of minutes, off by default, since 3.10): while
   * the main window is on screen it reads Claude's sessions every 30 s,
   * quietly - no toast, no spinner - and the lists that hear of a sync keep
   * the reader's place (History offers the new turns with a button). Hidden
   * (the tray, minimized) every 5 minutes: a hidden page's timers run once a
   * minute anyway, and the notifications read Claude's files on the server.
   * Counted from the last full sync, whoever started it; a project's own
   * Refresh reads only its folders and does not count. A failed try waits
   * as long, or a broken folder would be read on every tick. */
  private fullSyncAt = 0;
  private autoTriedAt = 0;
  private autoTimer: ReturnType<typeof setInterval> | undefined;
  private autoSync() {
    if (this.focused || this.autoTimer) return;
    const startedAt = Date.now() / 1000;
    this.autoTimer = setInterval(() => {
      if (!this.settings.live_sync || this.syncing || !this.booted) return;
      const every = document.hidden ? 300 : 30;
      const now = Date.now() / 1000;
      // A little early beats a whole tick late: the last sync ended a moment
      // after the tick that started it.
      if (now - Math.max(this.fullSyncAt, this.autoTriedAt, startedAt) < every - 3) return;
      this.autoTriedAt = now;
      this.syncSessions({ quiet: true, live: true });
    }, 5_000);
  }

  /* Open sessions (3.14). Every 10 s while the window is on screen, at once
   * when it comes back; a hidden page asks nothing. */
  private liveTimer: ReturnType<typeof setInterval> | undefined;
  private watchLive() {
    if (this.liveTimer) return;
    this.refreshLive();
    this.liveTimer = setInterval(() => this.refreshLive(), 10_000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) this.refreshLive(); });
  }

  /** Ask GitHub for the newest version. The page does it once a day, and only
   *  after a yes; `quiet` then says nothing when there is no answer. */
  async checkUpdate({ quiet = false } = {}) {
    try {
      const r = await POST('/api/update/check', {});
      this.settings.update_checked_at = Date.now() / 1000;
      this.update = { version: '', ...r.found };
      if (!quiet && !this.update.version) this.say(`Sijil ${this.version} is the newest there is.`, 'sage');
    } catch (error) { if (!quiet) this.fail(error); }
  }

  /** Put the newest Sijil in this one's place (3.21). The server fetches and
   *  checks it, then closes every window - this page with them. */
  async installUpdate() {
    this.updating = { stage: 'ask' };
    try {
      await POST('/api/update/install', {});
      while (this.updating.stage && this.updating.stage !== 'failed') {
        await new Promise(r => setTimeout(r, 300));
        this.updating = await GET('/api/update/progress');
      }
    } catch (error) {
      // Closing, it stops answering: that is it working.
      if (this.updating.stage !== 'closing') this.updating = { stage: 'failed', error: (error as Error).message };
    }
  }

  private watchUpdates() {
    if (this.focused) return;
    const due = () => {
      if (this.settings.update_check === 'on' && Date.now() / 1000 - Number(this.settings.update_checked_at || 0) > 86_400) this.checkUpdate({ quiet: true });
    };
    setTimeout(due, 5000);
    setInterval(due, 3_600_000);
  }

  async refreshLive() {
    if (document.hidden) return;
    try {
      const pid = this.pid;
      const answer = await GET('/api/sessions/live');
      const items: any[] = answer.items || [];
      // A sync brought something to this place: the counts, and the list.
      if (this.booted && pid === this.pid && this.filedFor === pid && (answer.filed?.[pid] || 0) !== this.filedAt) this.refreshCounts();
      // Only a real change is written: the rail redraws on every assignment.
      const key = (xs: any[]) => xs.map(x => `${x.pid}:${x.status}:${x.waiting_for}:${x.name}:${x.project_id}:${x.turns}`).join('|');
      if (key(items) !== key(this.live)) this.live = items;
    } catch { /* the next tick */ }
  }

  /** The open sessions of one place (0 is General: none - no session runs
   *  there), busy ones first, as the server sorts them. */
  liveIn(pid: number | null | undefined) {
    return pid ? this.live.filter(x => x.project_id === pid) : [];
  }

  /** The R key: re-read the folders that feed this project, or all of them. */
  async refreshHere() {
    if (!this.pid) return this.syncSessions();
    if (this.syncing) return;
    this.syncing = true;
    try {
      const result = await POST(`/api/projects/${this.pid}/sync`, {});
      this.lastSync = Date.now() / 1000;
      if (!result.linked) {
        this.say('No Claude folder is linked to this project yet.', 'tan', () => this.act('openSessions', 'project'), 'Link one');
        return;
      }
      // Asked whatever came back: another window may have filed the new turns
      // already, and then this answer says nothing is new.
      await this.refreshCounts();
      if (result.created || result.updated) {
        const grew = result.updated ? `, ${result.updated} updated` : '';
        this.say(`${result.created} new${grew} from Claude.`, 'sage');
      } else {
        this.say('Nothing new from Claude.', 'sage');
      }
    } catch (error) { this.fail(error); } finally { this.syncing = false; }
  }

  /* ── projects ─────────────────────────────────────────────────────────── */
  async deleteProject(project: Project) {
    const n = project.response_count || 0;
    if (!confirm(`Delete “${project.name}” with its ${fmtNum(n)} responses, notes, todos and pictures?`
      + '\n\nIts Claude folder is unlinked so sync does not recreate it.')) return false;
    await DELETE(`/api/projects/${project.id}`);
    await this.refreshProjects();
    await this.go(this.projects[0]?.id || 0, 'responses');
    this.say('Project deleted.', 'rose');
    return true;
  }

  /* ── project groups (3.8) ─────────────────────────────────────────────── */
  /** A group being named in the rail: a new one (`id` 0, `pids` going into
   *  it) or one being renamed. Typed in place, never in a dialog. */
  groupDraft = $state<{ id: number; name: string; pids: number[] } | null>(null);

  startGroup(pids: number[] = []) {
    this.closeMenu();
    if (this.settings.rail_collapsed) this.setSetting('rail_collapsed', false);
    this.groupDraft = { id: 0, name: '', pids };
  }
  startRenameGroup(group: ProjectGroup) {
    this.closeMenu();
    this.groupDraft = { id: group.id, name: group.name, pids: [] };
  }

  async saveGroupDraft(name: string) {
    const draft = this.groupDraft;
    this.groupDraft = null;
    name = name.trim();
    if (!draft || !name) return;
    try {
      if (draft.id) {
        const was = this.groups.find(g => g.id === draft.id)?.name;
        if (name !== was) await PATCH(`/api/project-groups/${draft.id}`, { name });
        await this.refreshProjects();
        return;
      }
      const group = await POST<ProjectGroup>('/api/project-groups', { name, project_ids: draft.pids });
      await this.refreshProjects();
      this.unfoldGroup(group.id);
      this.say(draft.pids.length ? `${this.placeName(draft.pids[0])} is in ${group.name}.`
        : `Made ${group.name}. Drag projects onto it, or use a project's menu.`, 'sage');
    } catch (error) { this.fail(error); }
  }

  /** The group goes; its projects stay, in no group. */
  async deleteGroup(group: ProjectGroup) {
    const n = this.projects.filter(p => p.group_id === group.id).length;
    if (n && !confirm(`Remove the group “${group.name}”? Its ${n} project${n === 1 ? '' : 's'} stay, in no group.`)) return;
    try {
      await DELETE(`/api/project-groups/${group.id}`);
      await this.refreshProjects();
      this.say(`Removed ${group.name}.`, 'sage');
    } catch (error) { this.fail(error); }
  }

  async moveToGroup(pid: number, groupId: number | null) {
    const was = this.projects.find(p => p.id === pid)?.group_id ?? null;
    if (was === groupId) return;
    // At once on screen; the server follows.
    this.projects = this.projects.map(p => (p.id === pid ? { ...p, group_id: groupId } : p));
    try {
      await PATCH(`/api/projects/${pid}`, { group_id: groupId || 0 });
      if (groupId) this.unfoldGroup(groupId);
      await this.refreshProjects();
      const to = this.groups.find(g => g.id === groupId)?.name;
      this.say(to ? `${this.placeName(pid)} is in ${to}.` : `${this.placeName(pid)} is in no group.`, 'sage',
        () => this.moveToGroup(pid, was));
    } catch (error) { this.fail(error); await this.refreshProjects(); }
  }

  /** A group one step up or down. */
  async shiftGroup(group: ProjectGroup, delta: number) {
    const ids = this.groups.map(g => g.id);
    const i = ids.indexOf(group.id), j = i + delta;
    if (i < 0 || j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    this.groups = ids.map(id => this.groups.find(g => g.id === id)!);
    try { await POST('/api/project-groups/reorder', { ids }); } catch (error) { this.fail(error); }
  }

  /** Groups are a setting (3.10, off for a new notebook). Off, the rail is
   * one list and nothing offers a group; the groups themselves are kept. */
  get groupsOn() { return !!this.settings.project_groups; }

  groupFolded(id: number) { return (this.settings.rail_groups_folded || []).includes(String(id)); }
  foldGroup(id: number) {
    const have: string[] = this.settings.rail_groups_folded || [];
    const key = String(id);
    this.setSetting('rail_groups_folded', have.includes(key) ? have.filter(k => k !== key) : [...have, key]);
  }
  unfoldGroup(id: number) {
    const have: string[] = this.settings.rail_groups_folded || [];
    if (have.includes(String(id))) this.setSetting('rail_groups_folded', have.filter(k => k !== String(id)));
  }

  /* ── Claude Code (3.8) ────────────────────────────────────────────────── */
  /** What a project's ⋯ offers for opening Claude there, asked when the
   *  menu opens: a session may have used another model since. */
  claudeLaunch = $state<ClaudeLaunch | null>(null);
  private claudeLaunchFor = -1;
  async loadClaudeLaunch(pid = this.pid) {
    // Another place's answer must not show while this one's is asked.
    if (this.claudeLaunchFor !== pid) this.claudeLaunch = null;
    this.claudeLaunchFor = pid;
    try {
      const got = await GET<ClaudeLaunch>(`/api/claude/launch?project_id=${pid}`);
      if (this.claudeLaunchFor === pid) this.claudeLaunch = got;
    } catch { this.claudeLaunch = null; }
  }

  /** Claude Code in a terminal of its own: in the project's folder, or in
   *  the folder a session ran in when resuming it. */
  async openClaude(opts: { pid?: number; model?: string; continue?: boolean; resume?: string; args?: string } = {}) {
    this.closeMenu();
    try {
      const r = await POST('/api/claude/open', { project_id: opts.pid ?? this.pid, model: opts.model || '',
        continue: !!opts.continue, resume: opts.resume || '', args: opts.args || '' });
      const folder = String(r.folder || '');
      this.say(`Claude is starting in ${folder.split(/[\\/]/).pop() || folder}.`, 'sage');
    } catch (error) { this.fail(error); }
  }

  /* ── the header box ───────────────────────────────────────────────────── */
  get searchPlaceholder() { return this.screen?.placeholder?.() || 'Search…'; }

  /** What is on screen: the tab, or the view in its place. */
  get screen() { return this.view === 'place' ? this.tabDef : views.get(this.view); }

  /** The header box is waiting: for the pause in typing, then for the tab
   *  to answer (3.6) - the spinner in the box. Only the last search's
   *  answer clears it. */
  searchBusy = $state(false);
  private searchSeq = 0;

  async onSearchInput() {
    const mine = ++this.searchSeq;
    this.searchBusy = true;
    try { return await this.screen?.onSearch?.(this.q); }
    finally { if (mine === this.searchSeq) this.searchBusy = false; }
  }

  clearSearch() { this.q = ''; this.onSearchInput(); }

  focusSearch() { this.searchEl?.focus(); this.searchEl?.select(); }

  label(t: TabDef) { return text(t.label); }
}

export const app = new App();
(window as any).__sijil = app;   // for driving the window from DevTools / CDP
