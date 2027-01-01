/* The Todos tab: registers itself with the shell. See CONTRIBUTING.md.
 *
 * Every place has one, General too - where it can show every place's open
 * todos at once. Its sheets: picking a note for a todo, and
 * a todo for a note ("Link to a todo…", the `linkTodo` action). */

import { registerKind, registerSheet, registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Todos from './Todos.svelte';
import LinkNoteSheet from './LinkNoteSheet.svelte';
import LinkTodoSheet from './LinkTodoSheet.svelte';
import RemindSheet from './RemindSheet.svelte';
import GiveSheet from './GiveSheet.svelte';
import { todos } from './store.svelte';

// A Claude Code session added or finished a todo (3.11): the list follows.
app.changedHooks.push(c => {
  if ((c.kind === 'todo' || c.kind === 'run') && app.view === 'place' && app.tab === 'todos') todos.load();
});

registerTab({
  key: 'todos', order: 40, icon: 'todo', label: 'Todos', hint: 'Your todos',
  count: () => app.overview.summary.todos,
  component: Todos,
  widthControl: true,
  load: () => todos.load(),
  reset: () => todos.reset(),
  leave: () => todos.saveEdit(),
  placeholder: () => 'Filter todos…',
  // The filter is client-side: the rows read `app.q` themselves.
  onSearch: () => {},
  newItem: () => todos.focusComposer(),
  onKey: (e, typing) => {
    if (e.key === 'Escape') {
      if (todos.editing) { todos.cancelEdit(); return true; }
      if (todos.selected.size) { todos.clearSelection(); return true; }
      return false;
    }
    if (typing) return false;
    const ctrl = e.ctrlKey || e.metaKey;
    // Ctrl+A selects the todos on screen, the way it would in a list.
    if (ctrl && e.key.toLowerCase() === 'a' && !e.shiftKey) { todos.selectAll(); return true; }
    if (e.key === 'Delete' && todos.selected.size) { todos.deletePicked(); return true; }
    return false;
  },
});

registerKind({ kind: 'todo', reveal: item => todos.reveal(item) });

registerSheet({ kind: 'todo-link-note', component: LinkNoteSheet });
registerSheet({ kind: 'link-todo', component: LinkTodoSheet });
registerSheet({ kind: 'todo-remind', component: RemindSheet });
registerSheet({ kind: 'todo-give', component: GiveSheet });

app.provide('linkTodo', (target: Record<string, any> = {}) => app.openSheet('link-todo', target));
