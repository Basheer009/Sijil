/* The Commands tab's state: one place's saved commands, and what the
 * project's own files suggest adding.
 *
 * A command is a command line (run by a shell) or a file to run, with the
 * folder it has to run in - different folders, different results. Sijil never
 * runs anything itself: Run opens a terminal window in that folder and leaves
 * it to the user. Copy and Copy with folder put the command on the clipboard
 * instead. (Store, never a component name - see CONTRIBUTING.md.) */

import { SvelteSet } from 'svelte/reactivity';
import { DELETE, GET, PATCH, POST } from '$lib/api';
import { app } from '$lib/app.svelte';
import { plural } from '$lib/format';
import { matchesQuery } from '$lib/render';

export type CommandKind = 'command' | 'file';
export type Shell = 'powershell' | 'cmd' | 'bash';

export interface Command {
  id: number;
  project_id: number | null;
  kind: CommandKind;
  title: string;
  description: string;
  body: string;
  /** Empty means the place's own folder; `run_in` is what that resolves to. */
  cwd: string;
  shell: Shell;
  sort_order: number;
  last_run_at: number;
  /** Its group, or null: at the top, under no heading (3.5). */
  group_id: number | null;
  /** Its tab, or null: Main (3.6). In a group, its group's tab. */
  tab_id: number | null;
  /** Filled by the server for the list. */
  run_in: string;
  path: string;
  line: string;
  line_in: string;
  problem: string;
}

export interface Suggestion {
  key: string;
  kind: CommandKind;
  title: string;
  description: string;
  body: string;
  shell: Shell;
  cwd: string;
  source: { path: string; line: number; label: string };
}

export interface CommandGroup { id: number; project_id: number | null; tab_id: number | null; name: string; sort_order: number }

/** A tab of the Commands tab (3.6): groups and commands under a name the
 *  user gave. Main - no tab - is every place's first and has no row. */
export interface CommandTab { id: number; project_id: number | null; name: string; sort_order: number }

/** Main's name: the commands in no tab of their own. */
export const MAIN_TAB = 'Main';

/** A group as the tab draws it; `group` null is the commands in none. */
export interface Shelf { group: CommandGroup | null; items: Command[] }

export const SHELL_LABEL: Record<Shell, string> = { powershell: 'PowerShell', cmd: 'cmd', bash: 'bash' };

/** Where History's *Save to Commands* files a command (3.5). */
export const FROM_SESSIONS = 'From sessions';

class Commands {
  items = $state<Command[]>([]);
  loading = $state(false);
  /** The folder a command with no "Run in" uses, and whether the project has
   *  one at all (else it is the user's home). From the list call. */
  defaultCwd = $state('');
  hasFolder = $state(false);

  groups = $state<CommandGroup[]>([]);
  /** Groups folded away, for the session - by id. */
  folded = new SvelteSet<number>();

  /** The place's tabs (3.6), and the one on screen - null is Main. The one
   *  on screen is remembered per place (`command_tab`). */
  tabs = $state<CommandTab[]>([]);
  tab = $state<number | null>(null);

  suggestions = $state<Suggestion[]>([]);
  suggestLoaded = $state(false);
  suggestOpen = $state(false);
  private seq = 0;

  get shown(): Command[] {
    const q = app.q.trim();
    if (!q) return this.items;
    return this.items.filter(c => matchesQuery([c.title, c.description, c.body, c.run_in], q));
  }

  /** The tab a command is in: its group's, else its own (3.6). */
  tabOf(c: Command): number | null {
    const g = c.group_id ? this.groups.find(x => x.id === c.group_id) : null;
    const id = g ? g.tab_id : c.tab_id;
    return id && this.tabs.some(t => t.id === id) ? id : null;
  }

  groupTab(g: CommandGroup): number | null {
    return g.tab_id && this.tabs.some(t => t.id === g.tab_id) ? g.tab_id : null;
  }

  tabName(id: number | null) { return (id && this.tabs.find(t => t.id === id)?.name) || MAIN_TAB; }

  /** Each tab's badge: its commands - the ones matching while filtering. */
  get tabCounts(): Map<number | null, number> {
    const out = new Map<number | null, number>([[null, 0], ...this.tabs.map(t => [t.id, 0] as [number, number])]);
    for (const c of this.shown) {
      const t = this.tabOf(c);
      out.set(t, (out.get(t) || 0) + 1);
    }
    return out;
  }

  /** The commands in none first, then each group in its order - of the tab
   *  on screen. A group with nothing matching the filter drops out while
   *  filtering. */
  get shelves(): Shelf[] {
    const shown = this.shown.filter(c => this.tabOf(c) === this.tab);
    const out: Shelf[] = [{ group: null, items: shown.filter(c => !c.group_id || !this.groups.some(g => g.id === c.group_id)) }];
    for (const g of this.groups.filter(x => this.groupTab(x) === this.tab)) {
      const items = shown.filter(c => c.group_id === g.id);
      if (items.length || !app.q.trim()) out.push({ group: g, items });
    }
    return out;
  }

  groupName(id: number | null) { return this.groups.find(g => g.id === id)?.name || ''; }

  reset() {
    this.items = [];
    this.groups = [];
    this.tabs = [];
    this.tab = null;
    this.folded.clear();
    this.suggestions = [];
    this.suggestLoaded = false;
    this.suggestOpen = false;
  }

  async load() {
    const mine = ++this.seq;
    this.loading = true;
    try {
      const data = await GET(`/api/commands?project_id=${app.pid}`);
      if (mine !== this.seq) return;
      this.items = data.items;
      this.groups = data.groups || [];
      this.tabs = data.tabs || [];
      const kept = Number((app.settings.command_tab || {})[String(app.pid)]) || null;
      this.tab = kept && this.tabs.some(t => t.id === kept) ? kept : null;
      this.defaultCwd = data.default_cwd;
      this.hasFolder = data.has_folder;
      // Suggestions are a project's only, and a quiet background read: a
      // folder-less place never asks.
      if (app.pid && this.hasFolder && !this.suggestLoaded) this.loadSuggestions();
    } catch (error) { app.fail(error); }
    finally { if (mine === this.seq) this.loading = false; }
  }

  async loadSuggestions() {
    if (!app.pid) return;
    try {
      const data = await GET(`/api/commands/suggest?project_id=${app.pid}`);
      this.suggestions = data.items;
      this.suggestLoaded = true;
    } catch (error) { app.fail(error); }
  }

  private replace(saved: Command) {
    const at = this.items.findIndex(c => c.id === saved.id);
    if (at >= 0) this.items[at] = saved;
  }

  /* ── the form ──────────────────────────────────────────────────────────
   * New and Edit are one sheet. A new command's defaults sit here so the
   * sheet can open on an empty one without a round trip. */
  blank(over: Partial<Command> = {}): Command {
    return {
      id: 0, project_id: app.pid || null, kind: 'command', title: '', description: '',
      body: '', cwd: '', shell: 'powershell', sort_order: 0, last_run_at: 0, group_id: null,
      tab_id: this.tab, run_in: this.defaultCwd, path: '', line: '', line_in: '', problem: '', ...over,
    };
  }

  newCommand(over: Partial<Command> = {}) { app.openSheet('command-edit', { draft: this.blank(over) }); }
  /** `suggest` opens the form already asking AI for a title and description. */
  edit(c: Command, suggest = false) { app.openSheet('command-edit', { draft: { ...c }, suggest }); }

  /** What AI is told about a command: for Ask, and for a suggested title. */
  aiText(c: Pick<Command, 'title' | 'description' | 'kind' | 'shell' | 'body' | 'cwd'>): string {
    return [c.title, c.description,
      `${c.kind === 'file' ? 'File to run' : `Command (${c.shell})`}:\n${c.body}`,
      `Runs in: ${c.cwd || 'the project folder'}`].filter(Boolean).join('\n\n');
  }

  private label(c: Command): string { return c.title || c.body.split('\n')[0].slice(0, 80); }

  ask(c: Command) {
    app.act('aiAsk', { kind: 'command', label: this.label(c), project_id: app.pid, text: this.aiText(c) });
  }

  /** A title and a description, from AI - for the form to fill in. */
  async describe(c: Command): Promise<{ title: string; description: string } | null> {
    try {
      return await POST('/api/ai/command', { text: this.aiText(c), project_id: app.pid, label: this.label(c) });
    } catch (error) { app.fail(error); return null; }
  }

  /** Save the form - a new command, or changes to one. Returns the saved row
   *  so the sheet can keep editing a just-created command (for a suggestion's
   *  "Add and keep editing"). */
  async save(draft: Command, groupName = ''): Promise<Command | null> {
    const fields = {
      kind: draft.kind, title: draft.title, description: draft.description,
      body: draft.body, cwd: draft.cwd, shell: draft.shell,
      // A new group's name makes it, in the command's tab; else the one
      // chosen (its tab with it), or none - at the top of its tab.
      ...(groupName.trim() ? { group_name: groupName.trim(), tab_id: draft.tab_id || null }
        : draft.group_id ? { group_id: draft.group_id } : { group_id: null, tab_id: draft.tab_id || null }),
    };
    try {
      const saved = draft.id
        ? await PATCH<Command>(`/api/commands/${draft.id}`, fields)
        : await POST<Command>('/api/commands', { ...fields, project_id: app.pid });
      if (draft.id) this.replace(saved); else { this.items.push(saved); app.refreshCounts(); }
      if (saved.group_id && !this.groups.some(g => g.id === saved.group_id)) await this.loadGroups();
      return saved;
    } catch (error) { app.fail(error); return null; }
  }

  async run(c: Command) {
    try {
      const res = await POST(`/api/commands/${c.id}/run`, {});
      if (res.item) this.replace(res.item);
      app.say(res.how === 'open' ? 'Opened it.' : 'Running in a new terminal window.', 'sage');
    } catch (error) { app.fail(error); }
  }

  copy(c: Command) { return app.copyText(c.line, 'Command copied.'); }
  copyIn(c: Command) { return app.copyText(c.line_in, 'Command copied, with the folder.'); }
  openFolder(c: Command) { app.reveal(c.run_in); }

  async remove(c: Command) {
    try {
      await DELETE(`/api/commands/${c.id}`);
      this.items = this.items.filter(x => x.id !== c.id);
      app.refreshCounts();
      // Bring it back as a new row with the same fields - a command is just
      // its words, and the server has no undelete (like a todo).
      app.say('Command deleted.', 'rose', () => this.restore(c), 'Undo');
    } catch (error) { app.fail(error); }
  }

  async restore(c: Command) {
    const saved = await this.save(this.blank({
      kind: c.kind, title: c.title, description: c.description, body: c.body, cwd: c.cwd, shell: c.shell,
      group_id: this.groups.some(g => g.id === c.group_id) ? c.group_id : null,
      tab_id: this.tabs.some(t => t.id === c.tab_id) ? c.tab_id : null,
    }));
    if (saved) app.say('Command restored.', 'sage');
  }

  async reorder(ids: number[]) {
    const order = new Map(ids.map((id, i) => [id, i]));
    this.items = [...this.items].sort((a, b) => (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0));
    try { await POST('/api/commands/reorder', { ids }); } catch (error) { app.fail(error); this.load(); }
  }

  /** A command dropped on another: it takes that one's place, and its
   *  group - or, in none, its tab. */
  async moveTo(id: number, target: Command) {
    const c = this.items.find(x => x.id === id);
    if (!c || c.id === target.id) return;
    if (target.group_id && (c.group_id || null) !== target.group_id) {
      if (!(await this.setGroup(c, target.group_id, true))) return;
    } else if (!target.group_id && (c.group_id || this.tabOf(c) !== this.tabOf(target))) {
      if (!(await this.setTab(c, this.tabOf(target), true))) return;
    }
    const ids = this.items.map(x => x.id).filter(x => x !== id);
    ids.splice(ids.indexOf(target.id), 0, id);
    this.reorder(ids);
  }

  /* ── groups (3.5) ──────────────────────────────────────────────────────── */
  async loadGroups() {
    try { this.groups = (await GET(`/api/commands?project_id=${app.pid}`)).groups || []; } catch { /* next load */ }
  }

  /** Into a group (or none) - by id, or a new one by name. */
  async setGroup(c: Command, groupId: number | null, quiet = false, name = ''): Promise<boolean> {
    try {
      const saved = await PATCH<Command>(`/api/commands/${c.id}`, name ? { group_name: name } : { group_id: groupId });
      this.replace(saved);
      if (name) await this.loadGroups();
      if (!quiet) app.say(saved.group_id ? `Moved to ${this.groupName(saved.group_id)}.` : 'Moved out of its group.', 'sage');
      return true;
    } catch (error) { app.fail(error); return false; }
  }

  async newGroup(): Promise<CommandGroup | null> {
    const name = prompt('A name for the group - Build, Tests, the server…')?.trim();
    if (!name) return null;
    try {
      const g = await POST<CommandGroup>('/api/command-groups', { project_id: app.pid, name, tab_id: this.tab });
      this.groups = [...this.groups, g];
      return g;
    } catch (error) { app.fail(error); return null; }
  }

  async renameGroup(g: CommandGroup) {
    const name = prompt('Rename the group', g.name)?.trim();
    if (!name || name === g.name) return;
    try {
      const saved = await PATCH<CommandGroup>(`/api/command-groups/${g.id}`, { name });
      this.groups = this.groups.map(x => (x.id === g.id ? saved : x));
    } catch (error) { app.fail(error); }
  }

  /** A group goes; its commands stay, in none - or go with it. */
  async deleteGroup(g: CommandGroup, withCommands = false) {
    const n = this.items.filter(c => c.group_id === g.id).length;
    if (withCommands && n && !confirm(`Delete "${g.name}" and its ${plural(n, 'command')}?`)) return;
    try {
      await DELETE(`/api/command-groups/${g.id}?with_commands=${withCommands}`);
      this.groups = this.groups.filter(x => x.id !== g.id);
      this.items = withCommands ? this.items.filter(c => c.group_id !== g.id)
        : this.items.map(c => (c.group_id === g.id ? { ...c, group_id: null } : c));
      if (withCommands) app.refreshCounts();
      app.say(withCommands ? `Deleted "${g.name}" and what was in it.` : `Deleted "${g.name}"; its commands are at the top.`, 'rose');
    } catch (error) { app.fail(error); }
  }

  async moveGroup(g: CommandGroup, by: number) {
    const ids = this.groups.map(x => x.id);
    const at = ids.indexOf(g.id);
    const to = at + by;
    if (at < 0 || to < 0 || to >= ids.length) return;
    ids.splice(at, 1);
    ids.splice(to, 0, g.id);
    const order = new Map(ids.map((id, i) => [id, i]));
    this.groups = [...this.groups].sort((a, b) => (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0));
    try { await POST('/api/command-groups/reorder', { ids }); } catch (error) { app.fail(error); }
  }

  /* ── tabs (3.6) ────────────────────────────────────────────────────────── */
  /** Show a tab, and remember it for the place. */
  selectTab(id: number | null) {
    if (this.tab === id) return;
    this.tab = id;
    const all = { ...(app.settings.command_tab || {}) };
    if (id) all[String(app.pid)] = id; else delete all[String(app.pid)];
    app.setSetting('command_tab', all);
  }

  async newTab(): Promise<CommandTab | null> {
    const name = prompt('A name for the tab - Deploy, Database, the phone app…')?.trim();
    if (!name) return null;
    try {
      const t = await POST<CommandTab>('/api/command-tabs', { project_id: app.pid, name });
      this.tabs = [...this.tabs, t];
      this.selectTab(t.id);
      return t;
    } catch (error) { app.fail(error); return null; }
  }

  async renameTab(t: CommandTab) {
    const name = prompt('Rename the tab', t.name)?.trim();
    if (!name || name === t.name) return;
    try {
      const saved = await PATCH<CommandTab>(`/api/command-tabs/${t.id}`, { name });
      this.tabs = this.tabs.map(x => (x.id === t.id ? saved : x));
    } catch (error) { app.fail(error); }
  }

  /** A tab goes; its groups and commands go to Main. */
  async deleteTab(t: CommandTab) {
    try {
      await DELETE(`/api/command-tabs/${t.id}`);
      this.tabs = this.tabs.filter(x => x.id !== t.id);
      this.groups = this.groups.map(g => (g.tab_id === t.id ? { ...g, tab_id: null } : g));
      this.items = this.items.map(c => (c.tab_id === t.id ? { ...c, tab_id: null } : c));
      if (this.tab === t.id) this.selectTab(null);
      app.say(`Deleted the tab "${t.name}"; what was in it is in ${MAIN_TAB}.`, 'rose');
    } catch (error) { app.fail(error); }
  }

  async moveTab(t: CommandTab, by: number) {
    const ids = this.tabs.map(x => x.id);
    const at = ids.indexOf(t.id);
    const to = at + by;
    if (at < 0 || to < 0 || to >= ids.length) return;
    ids.splice(at, 1);
    ids.splice(to, 0, t.id);
    const order = new Map(ids.map((id, i) => [id, i]));
    this.tabs = [...this.tabs].sort((a, b) => (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0));
    try { await POST('/api/command-tabs/reorder', { ids }); } catch (error) { app.fail(error); }
  }

  /** A command to a tab: out of its group, at the top of that tab. */
  async setTab(c: Command, tabId: number | null, quiet = false): Promise<boolean> {
    try {
      const saved = await PATCH<Command>(`/api/commands/${c.id}`, { tab_id: tabId });
      this.replace(saved);
      if (!quiet) app.say(`Moved to ${this.tabName(tabId)}.`, 'sage', () => this.selectTab(tabId), 'Show');
      return true;
    } catch (error) { app.fail(error); return false; }
  }

  /** A group to a tab, with every command in it. */
  async setGroupTab(g: CommandGroup, tabId: number | null) {
    try {
      const saved = await PATCH<CommandGroup>(`/api/command-groups/${g.id}`, { tab_id: tabId });
      this.groups = this.groups.map(x => (x.id === g.id ? saved : x));
      this.items = this.items.map(c => (c.group_id === g.id ? { ...c, tab_id: tabId } : c));
      app.say(`Moved "${g.name}" to ${this.tabName(tabId)}.`, 'sage', () => this.selectTab(tabId), 'Show');
    } catch (error) { app.fail(error); }
  }

  /** Into a new tab, named now. */
  async toNewTab(what: { c?: Command; g?: CommandGroup }) {
    const keep = this.tab;
    const t = await this.newTab();
    if (!t) return;
    this.tab = keep;
    if (what.c) await this.setTab(what.c, t.id, true);
    if (what.g) await this.setGroupTab(what.g, t.id);
    this.selectTab(t.id);
  }

  toggleFold(g: CommandGroup) {
    if (this.folded.has(g.id)) this.folded.delete(g.id); else this.folded.add(g.id);
  }

  /** A command Claude ran, kept from History or the Dashboard: saved
   *  straight into "From sessions" of its project, no form - Edit is a
   *  click away. One already there is not saved twice. */
  async saveFromSession(over: { body: string; title?: string; shell?: Shell; project_id: number; cwd?: string }) {
    const pid = over.project_id;
    const body = (over.body || '').trim();
    if (!pid || !body) return;
    try {
      const have = await GET(`/api/commands?project_id=${pid}`);
      const same = (have.items as Command[]).find(c => c.kind === 'command' && c.body.trim() === body);
      if (same) {
        app.say('Already in Commands.', 'tan', () => this.reveal(same), 'Show');
        return;
      }
      const saved = await POST<Command>('/api/commands', {
        project_id: pid, kind: 'command', body, title: over.title || '', shell: over.shell || 'bash',
        cwd: over.cwd || '', group_name: FROM_SESSIONS,
      });
      if (app.pid === pid && app.tab === 'commands') await this.load();
      app.refreshCounts();
      app.say(`Saved to Commands › ${FROM_SESSIONS}.`, 'sage', () => this.reveal(saved), 'Show');
    } catch (error) { app.fail(error); }
  }

  /* ── AI over the suggestions (3.5) ─────────────────────────────────────── */
  /** Add the picked suggestions as commands, into a group by name (or
   *  none) - one request each, then one reload. */
  async addSuggestions(picked: Suggestion[], groupName: string) {
    let added = 0;
    for (const s of picked) {
      try {
        await POST('/api/commands', {
          project_id: app.pid, kind: s.kind, title: s.title, description: s.description,
          body: s.body, shell: s.shell, cwd: s.cwd, tab_id: this.tab,
          ...(groupName.trim() ? { group_name: groupName.trim() } : {}),
        });
        added += 1;
      } catch (error) { app.fail(error); break; }
    }
    const keys = new Set(picked.map(s => s.key));
    this.suggestions = this.suggestions.filter(x => !keys.has(x.key));
    await this.load();
    app.refreshCounts();
    if (added) app.say(`Added ${plural(added, 'command')}${groupName.trim() ? ` to ${groupName.trim()}` : ''}.`, 'sage');
    return added;
  }

  /* ── suggestions ───────────────────────────────────────────────────────── */
  /** Add a suggestion as a real command and open it to keep editing - the
   *  user confirms the title and folder before it is theirs. */
  async addSuggestion(s: Suggestion) {
    const saved = await this.save(this.blank({
      kind: s.kind, title: s.title, description: s.description, body: s.body,
      shell: s.shell, cwd: s.cwd,
    }));
    if (!saved) return;
    this.suggestions = this.suggestions.filter(x => x.key !== s.key);
    this.edit(saved);
  }

  async ignore(s: Suggestion) {
    this.suggestions = this.suggestions.filter(x => x.key !== s.key);
    try {
      await POST('/api/commands/ignore', { project_id: app.pid, key: s.key });
      app.say('Suggestion hidden.', 'tan', () => this.unignore(s), 'Undo');
    } catch (error) { app.fail(error); this.loadSuggestions(); }
  }

  async unignore(s: Suggestion) {
    try {
      await POST('/api/commands/unignore', { project_id: app.pid, key: s.key });
      this.loadSuggestions();
    } catch (error) { app.fail(error); }
  }

  reveal(item: { id: number; project_id?: number | null; group_id?: number | null }) {
    if (item.group_id) this.folded.delete(item.group_id);
    return app.go(item.project_id || 0, 'commands').then(() => {
      // Its tab first (3.6): the row is not drawn in another.
      const c = this.items.find(x => x.id === item.id);
      if (c && this.tabOf(c) !== this.tab) this.selectTab(this.tabOf(c));
      return app.flash(`command-${item.id}`);
    });
  }

  get summary() { return plural(this.items.length, 'command'); }
}

export const commands = new Commands();
