/* The shapes the core shares. A screen keeps its own types in its folder. */


export interface Project {
  id: number;
  name: string;
  slug: string;
  color: string;
  description: string;
  sort_order: number;
  archived: number;
  created_at: number;
  updated_at: number;
  response_count?: number;
  note_count?: number;
  todo_count?: number;
  last_activity?: number | null;
  /** Its group in the rail (3.8), or none. */
  group_id?: number | null;
}

/** A group of projects in the rail (3.8). */
export interface ProjectGroup {
  id: number;
  name: string;
  sort_order: number;
  project_count?: number;
}

/** What a project's ⋯ offers for opening Claude Code (3.8). */
export interface ClaudeLaunch {
  installed: boolean;
  folder: string;
  has_folder: boolean;
  configured: { model: string; resolved: string; source: string; endpoint: string; custom: boolean; label: string };
  models: { model: string; label: string; turns: number }[];
  launchers: string[];
}

export interface Summary {
  notes: number;
  todos: number;
  media: number;
  commands?: number;
  responses?: number;
  last_activity?: number;
}

export interface Folder {
  id: number;
  project_id: number | null;
  name: string;
  sort_order: number;
  note_count?: number;
  created_at?: number;
}

export interface Workspace {
  cwd: string;
  label: string;
  last_sync: number;
  exists: boolean;
}

export interface Overview {
  project: Project | null;
  summary: Summary;
  folders: Folder[];
  workspaces: Workspace[];
  /** How many syncs have brought something here since Sijil started (3.16). */
  filed?: number;
}

/** Settings are coerced server-side to the type of their default
 *  (`config.DEFAULTS`); the known ones are typed, the rest pass through. */
export interface Settings {
  theme: 'dark' | 'light';
  entry_font_size: number;
  read_width: number;
  last_project_id: number;
  last_tab: string;
  project_tab: 'remember' | 'responses' | 'keep';
  tab_by_place: Record<string, string>;
  rail_collapsed: boolean;
  notes_list_collapsed: boolean;
  notes_folded: string[];
  docs_folded: string[];
  pad_folded: string[];
  files_list_collapsed: boolean;
  note_wrap: boolean;
  note_line_numbers: boolean;
  scratch_font_size: number;
  last_seen_version: string;
  entries_expanded: boolean;
  search_history: string[];
  project_order: string;
  default_range: string;
  sync_sessions_on_launch: boolean;
  [key: string]: any;
}

export interface Bootstrap {
  version: string;
  releases: Release[];
  news: string[];
  merged: Record<string, any>;
  settings: Settings;
  projects: Project[];
  project_groups?: ProjectGroup[];
  general: Summary;
  tags: { id: number; name: string; use_count: number }[];
  stats: Record<string, number>;
  colors: string[];
  command_hide_groups?: [string, string[]][];
  ranges: { key: string; label: string }[];
  todos: { open: number; global_open: number };
  claude_mem: boolean;
  claude_code?: boolean;
  /** A newer Sijil, when a check found one (3.17). */
  update?: { version?: string; title?: string; url?: string; winget?: boolean; cannot?: string };
  update_failed?: { to?: string; why?: string; kept?: string; fresh?: boolean };
  migrated: Record<string, any>;
}

export interface Release {
  version: string;
  date: string;
  title: string;
  sections: { heading: string; items: string[] }[];
}

/** What a menu is placed against: a button's box, or a point. */
export interface Anchor {
  left: number;
  right: number;
  top: number;
  bottom: number;
  /** Right-aligned under a button, rather than opening from a point. */
  alignRight?: boolean;
}
