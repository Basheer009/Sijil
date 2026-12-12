/* What the Docs tab and the Docs & memory sheet read. None of it is stored:
 * every list and every file comes from disk, through the server, each time. */

/** `doc` is a project's own markdown; `project` a CLAUDE.md in its folder;
 *  `index` / `note` Claude's memory folder; `global` ~/.claude/CLAUDE.md. */
export type FileKind = 'doc' | 'project' | 'index' | 'note' | 'global' | 'setup';

export interface DocFile {
  path: string;
  name: string;
  /** The path relative to its folder (`docs/ARCHITECTURE.md`) for a doc. */
  label: string;
  kind: FileKind;
  /** The Claude folder it belongs to, or `Global`. */
  group: string;
  section: 'files' | 'memory' | 'global';
  /** Its folder under the group, `/`-separated; '' at the top. */
  folder: string;
  size: number;
  updated_at: number;
  exists: boolean;
  /** While searching: how many matches, and the first lines that matched. */
  hits?: number;
  lines?: string[];
  project_name?: string;
}

export interface OpenFile {
  path: string;
  name: string;
  text: string;
  description?: string;
  size: number;
  updated_at: number;
  kind?: FileKind;
  label?: string;
}

export interface PlaceFiles {
  docs: DocFile[];
  memory: DocFile[];
  workspaces: string[];
  linked: boolean;
}

export type Side = 'docs' | 'memory';

/** One row of the tree: a folder that folds, or a file under it. */
export type DocRow =
  | { key: string; dir: true; fold: string; name: string; depth: number; count: number; folded: boolean; path: string }
  | { key: string; dir?: false; file: DocFile; depth: number };

export interface MemoryGroup {
  name: string;
  files: DocFile[];
  notes: number;
  docs: number;
  updated_at: number;
  project_id: number | null;
  project_name: string;
  hits?: number;
}

export interface MemorySurvey {
  groups: MemoryGroup[];
  total: number;
  notes: number;
  docs: number;
  root: string;
  scanned_at: number;
}
