/* What the Settings sheet is editing: every project at once, or the place on
 * screen. One sheet is open at a time, so one instance serves every row - a
 * row asks it for its value and hands it the new one, and never needs to know
 * which scope it is in. */

import { app, OVERRIDABLE, type Overridable } from '$lib/app.svelte';
import { settingsPanels, type SettingsPanelDef } from '$lib/registry';

export type Scope = 'all' | 'place';

export interface Section {
  key: string;
  label: string;
  icon: string;
  /** One line under the section's title. */
  blurb: string;
  /** The settings it shows - for the dots and the dimming beside it. */
  keys: string[];
  /** A section another screen brought, under its group's heading. */
  panel?: SettingsPanelDef;
}

/* The order: the app as a whole, then each place's tabs
 * left to right, then the housekeeping. */
const OWN: Section[] = [
  { key: 'general', label: 'General', icon: 'settings', blurb: 'How Sijil looks, and where things land.',
    keys: ['theme', 'entry_font_size', 'read_width', 'project_tab', 'project_order', 'paste_target', 'project_groups', 'keep_running', 'show_library', 'launch_splash', 'search_history'] },
  { key: 'tabs', label: 'Tabs', icon: 'select', blurb: 'Which tabs a project shows. Hiding one keeps everything in it.',
    keys: ['hidden_tabs'] },
  { key: 'sessions', label: 'Sessions', icon: 'responses', blurb: 'Your Claude Code sessions: when Sijil reads them, how they look here, and opening Claude.',
    keys: ['sync_sessions_on_launch', 'auto_sync_minutes', 'default_range', 'collapse_threshold', 'entries_expanded', 'keep_command_output', 'search_expand', 'claude_launchers'] },
  { key: 'commands', label: 'Commands', icon: 'terminal', blurb: 'The commands Claude ran: which are worth running again, and which are left out.',
    keys: ['hidden_commands'] },
  { key: 'notes', label: 'Notes', icon: 'note', blurb: 'Your notes, and the editor they are written in.',
    keys: ['note_format', 'note_full_width', 'note_dblclick_edit', 'note_wrap', 'note_line_numbers', 'note_complete', 'note_margins', 'scratch_font_size', 'note_toolbar'] },
  { key: 'media', label: 'Media', icon: 'image', blurb: 'Pictures: pasted, dropped, screenshots, and the ones shown to Claude.',
    keys: ['screenshots_dir', 'media_tile', 'screenshots_skipped'] },
  { key: 'pad', label: 'Scratchpad', icon: 'scratch', blurb: "The files Claude leaves in each session's scratchpad.",
    keys: ['pad_auto_keep'] },
  { key: 'smart', label: 'Thinking with you', icon: 'sparkle', blurb: 'Related things found as you work, and AI - Claude or a local model - when you ask.',
    keys: ['show_related', 'ai_enabled', 'ai_provider', 'ai_model', 'ollama_model', 'ollama_url'] },
  { key: 'mcp', label: 'Sijil in Claude', icon: 'logo', blurb: "Claude Code sessions using Sijil, through its MCP server: connecting them, what they may do, and what they asked.",
    keys: ['mcp_tools_off'] },
  { key: 'backups', label: 'Backups', icon: 'database', blurb: 'The notebook is one file. Copies of it, and where it lives.',
    keys: ['backup_on_launch', 'backups_keep'] },
  { key: 'about', label: 'About', icon: 'logo', blurb: 'The version, what changed, the keys, and how to search.', keys: [] },
];

/** Every section: Sijil's own, then what the screens brought. Read when
 *  Settings opens - the screens have all registered by then. */
export const sections = (): Section[] => [...OWN,
  ...[...settingsPanels.values()].map(p => ({ key: p.key, label: p.label, icon: p.icon, blurb: p.blurb, keys: [], panel: p }))];

const OVER = new Set<string>(OVERRIDABLE);

class SettingsEdit {
  scope = $state<Scope>('all');
  /** Kept between openings: Settings comes back where it was left. */
  section = $state('general');

  /** "This project" is offered only while a project is on screen - General
   *  has no overrides, and a Library file or the Dashboard is no place. */
  get canPlace() { return app.view === 'place' && app.pid > 0; }
  get place() { return this.scope === 'place' && this.canPlace; }
  get pid() { return app.pid; }

  /** The project's own values, or nothing. */
  get own(): Record<string, any> {
    return (app.settings.place_overrides || {})[String(app.pid)] || {};
  }

  overridable(key: string) { return OVER.has(key); }
  hasOwn(key: string) { return key in this.own; }
  /** A setting that is set once for every project, seen from This project. */
  locked(key: string) { return this.place && !OVER.has(key); }

  /** What a row shows: under This project, the project's value if it has one
   *  - else everywhere's, which is what applies there. */
  val(key: string): any {
    if (this.place && this.hasOwn(key)) return this.own[key];
    return app.settings[key];
  }

  set(key: string, value: any) {
    if (!this.place) return app.setSetting(key, value);
    if (!OVER.has(key)) return undefined;
    return app.setPlaceSetting(app.pid, key as Overridable, value);
  }

  reset(key: string) { return app.setPlaceSetting(app.pid, key as Overridable, undefined); }

  /** Every override of this project, back to everywhere's at once. */
  resetAll() {
    const all = { ...(app.settings.place_overrides || {}) };
    delete all[String(app.pid)];
    return app.setSetting('place_overrides', all);
  }

  /** Sections with nothing a project can change are dimmed under This project. */
  sectionOpen(s: Section) { return !this.place || (s.panel ? s.panel.perProject : s.keys.some(k => OVER.has(k))); }
  sectionOwn(s: Section) { return s.keys.some(k => k in this.own); }

  /** Open the sheet: `place` starts on This project when there is one, and
   *  on a section it has something in. */
  start(scope: Scope | undefined, section?: string) {
    this.scope = scope === 'place' && this.canPlace ? 'place' : 'all';
    const all = sections();
    if (section && all.some(s => s.key === section)) this.section = section;
    const here = all.find(s => s.key === this.section);
    if (!here || !this.sectionOpen(here)) this.section = all.find(s => this.sectionOpen(s))!.key;
  }
}

export const edit = new SettingsEdit();
