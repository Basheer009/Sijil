/* The app thinking with the user.
 *
 * Local and always there: what else in the notebook is about the same thing
 * (`related`, from the full-text index). A model, only when switched on
 * (`ai_enabled`) and only when asked - the user's own `claude -p`, or a
 * local one through Ollama (`ai_provider`): a title for an untitled note,
 * the todos in a note or a response, and a question about a note, a
 * response, a doc, a command or a todo. Every request is in the log (`aiLog`).
 * See sijil/ai.py for why that is safe to run. */

import { GET, POST, qs } from '$lib/api';
import { registerSheet } from '$lib/registry';
import { app } from '$lib/app.svelte';
import TodosSheet from './TodosSheet.svelte';
import AskSheet from './AskSheet.svelte';
import LogSheet from './LogSheet.svelte';
import type { AiTarget } from './who';

registerSheet({ kind: 'ai-todos', component: TodosSheet });
registerSheet({ kind: 'ai-ask', component: AskSheet });
registerSheet({ kind: 'ai-log', component: LogSheet });

/** Whether a model can be asked here: switched on in Settings. */
app.provide('aiOn', () => !!app.settings.ai_enabled);

app.provide('aiTodos', (target: AiTarget) => app.openSheet('ai-todos', target));

/** A question about a note, a response, a doc, a command or a todo - asked
 *  at once when `first` is given (History's Explain, 3.7). */
app.provide('aiAsk', (target: AiTarget, first = '') => app.openSheet('ai-ask', { target, first }));

/** Every request sent to a model, and what came back. */
app.provide('aiLog', () => app.openSheet('ai-log'));

/** A title for a note - returned, not applied: the caller puts it where the
 *  user can still change it. */
app.provide('aiTitle', async (noteId: number): Promise<string> => {
  try {
    return (await POST('/api/ai/title', { note_id: noteId })).title || '';
  } catch (error) { app.fail(error); return ''; }
});

app.provide('related', (target: { note_id?: number; response_id?: number }) => GET(`/api/related${qs(target)}`));
