/* What Claude Code's sections of Settings show: one folder, or everywhere
 * (`''`). Every
 * change comes back with the whole view, read from the files again, so a
 * switch shows what Claude Code will find and not what was clicked. */

import { app } from '$lib/app.svelte';
import { GET, POST } from '$lib/api';

export type Section = 'settings' | 'mcp' | 'plugins' | 'skills';

export interface Guide { about?: string; default?: string; choices?: { label: string; what: string; good: string; bad: string }[] }
export interface Setting {
  key: string; label: string; hint: string; type: 'choice' | 'bool' | 'text'; number?: boolean; default?: boolean;
  guide?: Guide | null; options?: { value: string | number; label: string }[];
  /** What is set; and what would apply without this file's own. */
  value: any; base: any; source: '' | 'user' | 'project' | 'local'; here: boolean; locked: string; note: string;
}
export interface Server {
  name: string; label: string; source: 'project' | 'local' | 'user' | 'plugin' | 'connector' | 'builtin';
  line: string; on: boolean; locked: string; note: string; plugin?: string;
}
export interface Folder { folder: string; project_id: number; name: string; color: string; archived: boolean }
export interface View {
  folder: string; folders: Folder[]; writes: 'user' | 'local'; view_only: boolean;
  files: { file: string; path: string; exists: boolean }[];
  broken: { file: string; path: string; error: string }[];
  groups: { label: string; rows: Setting[] }[];
  other: { key: string; file: string; about: string; default: string; lines: { when: string; runs: string }[]; value: string }[];
  mcp: { servers: Server[]; connectors: Setting; folders: (Folder & { off: string[] })[]; repo: string; error: string };
  plugins: { id: string; name: string; from: string; about: string; version: string; on: boolean; source: string; here: boolean;
    locked: string; skills: number; agents: number; commands: number; servers: string[]; tokens: number }[];
  skills: { name: string; about: string; from: string; state: string; source: string; here: boolean; locked: string; tokens: number }[];
  agents: { name: string; about: string; from: string; on: boolean; here: boolean; locked: string; tokens: number }[];
}

class ClaudeConf {
  folder = $state('');
  view = $state.raw<View | null>(null);
  busy = $state(false);
  /** Counts the answers: a control drawn again for each shows what is so. */
  tick = $state(0);

  get place() { return !!this.folder; }

  /** Settings opened again: read the files, whatever was on screen before. */
  forget() { this.view = null; }

  show(folder: string) {
    if (folder === this.folder && this.view) return;
    this.folder = folder;
    this.view = null;
    this.load();
  }

  async load() {
    const folder = this.folder;
    try {
      const view = await GET(`/api/claude/config?folder=${encodeURIComponent(folder)}`);
      if (folder === this.folder) { this.view = view; this.tick++; }
    } catch (error) {
      app.fail(error);
    }
  }

  /** Read the files again while a section is on screen (3.20): `/mcp` in a
   *  session, or an editor, changes them under it. Only a real change is drawn,
   *  and never under a choice the user is in the middle of. */
  async follow() {
    const box = document.activeElement;
    if (!this.view || this.busy || this.looking || document.hidden) return;
    if (box instanceof HTMLSelectElement || (box instanceof HTMLInputElement && box.type === 'text')) return;
    const folder = this.folder, tick = this.tick;
    this.looking = true;
    try {
      const view = await GET(`/api/claude/config?folder=${encodeURIComponent(folder)}`);
      if (folder !== this.folder || tick !== this.tick || this.busy || JSON.stringify(view) === JSON.stringify(this.view)) return;
      this.view = view;
      this.tick++;
    } catch { /* the next look */ }
    finally { this.looking = false; }
  }
  private looking = false;

  /** Make a change here; false when it was refused. */
  async change(what: string, body: Record<string, unknown>): Promise<boolean> {
    if (this.busy) return false;
    this.busy = true;
    const folder = this.folder;
    try {
      const view = await POST(`/api/claude/config/${what}`, { folder, ...body });
      if (folder === this.folder) this.view = view;
      return true;
    } catch (error) {
      app.fail(error);
      await this.load();
      return false;
    } finally { this.busy = false; this.tick++; }
  }

  /** A server on or off. A Claude session that is open rewrites that file
   *  from time to time, so it is looked at again a little later. */
  async server(name: string, on: boolean, folders = [this.folder]) {
    if (!await this.change('mcp', { name, on, folders })) return;
    const asked = this.folder;
    const mine = ++this.asked;
    setTimeout(async () => {
      if (app.sheet?.kind !== 'settings' || this.folder !== asked || this.busy || mine !== this.asked) return;
      await this.load();
      const v = this.view;
      const stayed = asked
        ? v?.mcp.servers.find(s => s.name === name)?.on === on
        : folders.every(f => v?.mcp.folders.find(x => x.folder === f)?.off.includes(name) === !on);
      if (v && mine === this.asked && !stayed) app.say('Claude Code wrote over that. Try again, or use /mcp in a session there.', 'amber');
    }, 4000);
  }
  private asked = 0;
}

export const conf = new ClaudeConf();
