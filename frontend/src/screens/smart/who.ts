/* What every smart sheet says about who is answering, and what a request
 * is about. */

import { app } from '$lib/app.svelte';

/** What a request reads: a note (its saved text), a response, a doc file
 *  on disk, or text handed over (a command, a todo). */
export interface AiTarget {
  note_id?: number; response_id?: number; doc_path?: string;
  text?: string; kind?: 'note' | 'response' | 'doc' | 'command' | 'todo' | 'text';
  /** Shown in the sheet: "From …". */
  label?: string;
  project_id?: number | null;
}

/** The kind of thing a target is, for its presets. */
export function kindOf(t: AiTarget): NonNullable<AiTarget['kind']> {
  if (t.note_id) return 'note';
  if (t.response_id) return 'response';
  if (t.doc_path) return 'doc';
  return t.kind || 'text';
}

/** The request's body: only what the server reads. */
export function body(t: AiTarget) {
  const { note_id, response_id, doc_path, text, kind, label } = t;
  return { note_id, response_id, doc_path, text, kind, label };
}

export const aiLocal = () => app.settings.ai_provider === 'ollama';

/** "Claude" or "Ollama" - who a busy line says is reading. */
export const aiName = () => (aiLocal() ? 'The local model' : 'Claude');

/** The sheets' foot line: how the request is made. */
export function aiVia() {
  return aiLocal()
    ? `Asked of ${app.settings.ollama_model || 'a model'} through Ollama, on this machine.`
    : 'Asked through your own Claude Code (claude -p).';
}
