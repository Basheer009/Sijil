/* The note's actions, once: the bar shows the ones the user put on it
 * (setting `note_toolbar`), the ⋯ menu the rest. */

export interface ToolDef {
  key: string;
  label: string;
  icon: string;
  /** Only while the editor shows. */
  editOnly?: boolean;
}

export const TOOLS: ToolDef[] = [
  { key: 'find', label: 'Find  (Ctrl+F)', icon: 'search', editOnly: true },
  { key: 'replace', label: 'Replace  (Ctrl+H)', icon: 'replace', editOnly: true },
  { key: 'wrap', label: 'Word wrap  (Alt+Z)', icon: 'wrap', editOnly: true },
  { key: 'numbers', label: 'Line numbers', icon: 'lineNumbers', editOnly: true },
  { key: 'format', label: 'Text or Markdown', icon: 'code' },
  { key: 'pin', label: 'Pin to the top', icon: 'pin' },
  { key: 'copy', label: 'Copy all of it', icon: 'copy' },
  { key: 'todo', label: 'Make a todo from this', icon: 'todo' },
  { key: 'link', label: 'Link to a todo…', icon: 'link' },
  { key: 'export', label: 'Export a copy…', icon: 'download' },
  { key: 'archive', label: 'Archive', icon: 'archive' },
  { key: 'delete', label: 'Delete', icon: 'trash' },
];

export const DEFAULT_TOOLBAR = ['find', 'wrap', 'numbers', 'copy', 'archive', 'delete'];
