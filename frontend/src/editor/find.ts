/* Find & replace inside the editor - Sijil's own bar, not CodeMirror's
 * panel. Every match is marked, the current one stands out, and they are
 * counted. Matching is per line, the way Notepad++ does it by default, with
 * three options: match case, whole word, regular expression. */

import { EditorSelection, StateEffect, StateField, type Text } from '@codemirror/state';
import { Decoration, EditorView, type DecorationSet } from '@codemirror/view';
import { reEscape } from '$lib/render';

export interface FindOptions { q: string; caseSens: boolean; word: boolean; regex: boolean }
interface Match { from: number; to: number }
interface FindState { re: RegExp | null; matches: Match[]; current: number }

const LIMIT = 50_000;

/** The expression for a query, or an error to show in its place. */
export function findRegex(o: FindOptions, flags = 'g'): { re: RegExp | null; error: string } {
  if (!o.q) return { re: null, error: '' };
  let source = o.regex ? o.q : reEscape(o.q);
  if (o.word) source = `(?<![\\p{L}\\p{N}_])(?:${source})(?![\\p{L}\\p{N}_])`;
  try {
    // `u` only for whole words, which need \p{L}: under `u` a regex typed by
    // hand fails on escapes the plain syntax lets through.
    return { re: new RegExp(source, flags + (o.caseSens ? '' : 'i') + (o.word ? 'u' : '')), error: '' };
  } catch {
    return { re: null, error: 'Not a valid expression' };
  }
}

function scan(doc: Text, re: RegExp | null): Match[] {
  if (!re) return [];
  const out: Match[] = [];
  for (let n = 1; n <= doc.lines && out.length < LIMIT; n += 1) {
    const line = doc.line(n);
    re.lastIndex = 0;
    let m: RegExpExecArray | null;
    while ((m = re.exec(line.text)) !== null) {
      if (!m[0].length) { re.lastIndex += 1; continue; }
      out.push({ from: line.from + m.index, to: line.from + m.index + m[0].length });
    }
  }
  return out;
}

export const setFind = StateEffect.define<{ re: RegExp | null }>();
export const setFindCurrent = StateEffect.define<number>();

const hit = Decoration.mark({ class: 'cm-findhit' });
const cur = Decoration.mark({ class: 'cm-findcur' });

export const findField = StateField.define<FindState>({
  create: () => ({ re: null, matches: [], current: -1 }),
  update(value, tr) {
    let next = value;
    for (const e of tr.effects) {
      if (e.is(setFind)) next = { re: e.value.re, matches: scan(tr.state.doc, e.value.re), current: -1 };
      else if (e.is(setFindCurrent)) next = { ...next, current: e.value };
    }
    if (tr.docChanged && next.re && next === value) {
      // The text moved under the matches: count again, keep the place.
      const matches = scan(tr.state.doc, next.re);
      next = { ...next, matches, current: Math.min(next.current, matches.length - 1) };
    }
    return next;
  },
  provide: f => EditorView.decorations.from(f, (s): DecorationSet => {
    if (!s.matches.length) return Decoration.none;
    return Decoration.set(s.matches.map((m, i) => (i === s.current ? cur : hit).range(m.from, m.to)));
  }),
});

export function findState(view: EditorView): FindState {
  return view.state.field(findField, false) || { re: null, matches: [], current: -1 };
}

/** Search for a query; with `jump`, select the first match at or after the
 *  cursor (incremental, as you type). */
export function runFind(view: EditorView, o: FindOptions, jump: boolean): { count: number; pos: number; error: string } {
  const { re, error } = findRegex(o);
  view.dispatch({ effects: setFind.of({ re }) });
  const s = findState(view);
  if (!s.matches.length) return { count: 0, pos: -1, error };
  if (jump) {
    const at = view.state.selection.main.from;
    const i = s.matches.findIndex(m => m.from >= at);
    selectMatch(view, i < 0 ? 0 : i);
  }
  return { count: s.matches.length, pos: findState(view).current, error };
}

export function selectMatch(view: EditorView, i: number) {
  const m = findState(view).matches[i];
  if (!m) return;
  view.dispatch({
    selection: EditorSelection.single(m.from, m.to),
    effects: [setFindCurrent.of(i), EditorView.scrollIntoView(m.from, { y: 'center' })],
  });
}

export function findStep(view: EditorView, delta: number): number {
  const all = findState(view).matches;
  if (!all.length) return -1;
  const sel = view.state.selection.main;
  let i: number;
  if (delta > 0) {
    i = all.findIndex(m => m.from >= sel.to);
    if (i < 0) i = 0;
  } else {
    i = -1;
    for (let k = all.length - 1; k >= 0; k -= 1) if (all[k].from < sel.from) { i = k; break; }
    if (i < 0) i = all.length - 1;
  }
  selectMatch(view, i);
  return i;
}

/** What a match becomes: the replacement, with `$1` groups when the search
 *  is a regular expression. */
function replacementFor(text: string, o: FindOptions, rep: string): string {
  if (!o.regex) return rep;
  const { re } = findRegex(o, '');
  return re ? text.replace(re, rep) : rep;
}

export function replaceOne(view: EditorView, o: FindOptions, rep: string) {
  const s = findState(view);
  const m = s.matches[s.current];
  if (!m) { findStep(view, 1); return; }
  const text = replacementFor(view.state.sliceDoc(m.from, m.to), o, rep);
  view.dispatch({ changes: { from: m.from, to: m.to, insert: text }, userEvent: 'input.replace' });
  const after = findState(view).matches;
  const next = after.findIndex(x => x.from >= m.from + text.length);
  if (after.length) selectMatch(view, next < 0 ? 0 : next);
}

export function replaceAll(view: EditorView, o: FindOptions, rep: string): number {
  const all = findState(view).matches;
  if (!all.length) return 0;
  view.dispatch({
    changes: all.map(m => ({ from: m.from, to: m.to, insert: replacementFor(view.state.sliceDoc(m.from, m.to), o, rep) })),
    userEvent: 'input.replace',
  });
  return all.length;
}

export function clearFind(view: EditorView) {
  view.dispatch({ effects: setFind.of({ re: null }) });
}
