/* Word completion in a note (3.9): the words already written in it, offered
 * as one is typed. Only this note's own words - nothing from a dictionary,
 * nothing from other notes - so what it offers is what the note already
 * says: a name, a term, a long word typed once.
 *
 * CodeMirror's own completeAnyWord fuzzy-matches every word from the first
 * letter, which in prose means a list under the caret all the time. This one
 * waits for three letters, offers only words that start with them and are
 * worth taking (two letters longer at least), the most used first, and never
 * the word being typed. Tab takes it; Enter is still a new line, because in a
 * note Enter means a line far more often than a word. */

import { Prec, type Extension } from '@codemirror/state';
import { keymap } from '@codemirror/view';
import { acceptCompletion, autocompletion, closeCompletion, completionStatus, moveCompletionSelection,
  startCompletion, type Completion, type CompletionContext, type CompletionResult } from '@codemirror/autocomplete';

/** Letters, digits and the marks Arabic writes over its letters. */
const WORD = /[\p{L}\p{M}\p{N}_]+/gu;
const BEFORE = /[\p{L}\p{M}\p{N}_]+$/u;
const MIN_TYPED = 3;
const MIN_GAIN = 2;
/* A note can be megabytes of log: read only this far around the caret. */
const AROUND = 40_000;

/** Every word in a stretch of text with how often it occurs, but the one
 *  occurrence that starts at `skip` (the word being typed). */
function wordCounts(text: string, skip: number): Map<string, number> {
  const counts = new Map<string, number>();
  WORD.lastIndex = 0;
  for (let m = WORD.exec(text); m; m = WORD.exec(text)) {
    if (m.index === skip) continue;
    counts.set(m[0], (counts.get(m[0]) || 0) + 1);
  }
  return counts;
}

function wordsInNote(context: CompletionContext): CompletionResult | null {
  const token = context.matchBefore(BEFORE);
  if (!token) return null;
  const typed = token.text;
  if (typed.length < MIN_TYPED && !context.explicit) return null;
  // Not in the middle of a word: completing "exa|mple" would double it.
  const next = context.state.sliceDoc(context.pos, context.pos + 1);
  if (next && /[\p{L}\p{M}\p{N}_]/u.test(next)) return null;

  const start = Math.max(0, token.from - AROUND);
  const text = context.state.sliceDoc(start, Math.min(context.state.doc.length, token.to + AROUND));
  const lower = typed.toLowerCase();
  const options: Completion[] = [];
  for (const [word, n] of wordCounts(text, token.from - start)) {
    if (word.length < typed.length + MIN_GAIN || !word.toLowerCase().startsWith(lower)) continue;
    // Typed in lower case, a capitalised word stays as written: a name.
    options.push({ label: word, boost: Math.min(n, 50) - word.length / 100 });
  }
  if (!options.length) return null;
  options.sort((a, b) => (b.boost || 0) - (a.boost || 0));
  // Asked again on every letter: the list is already only prefix matches,
  // so CodeMirror's own fuzzy filter must not let others back in.
  return { from: token.from, options: options.slice(0, 30), filter: false, getMatch: () => [0, typed.length] };
}

/** Ahead of the editor's own Tab (indent) and arrows (wrap-aware), but each
 *  only while the list is open. */
const completionKeys = Prec.highest(keymap.of([
  { key: 'Tab', run: acceptCompletion },
  { key: 'ArrowDown', run: v => completionStatus(v.state) === 'active' && moveCompletionSelection(true)(v) },
  { key: 'ArrowUp', run: v => completionStatus(v.state) === 'active' && moveCompletionSelection(false)(v) },
  { key: 'Escape', run: closeCompletion },
  { key: 'Mod-Space', run: startCompletion },
]));

export const noteWords: Extension = [
  autocompletion({
    override: [wordsInNote],
    defaultKeymap: false,
    icons: false,
    maxRenderedOptions: 8,
    closeOnBlur: true,
    aboveCursor: false,
  }),
  completionKeys,
];
