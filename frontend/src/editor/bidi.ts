/* Each line of a note reads in its own direction (3.7).

   CodeMirror lays a line out, places the caret and draws a selection by the
   line's paragraph direction - read from the line's own `dir` when
   `perLineTextDirection` is on, which it was, with nothing ever setting one.
   So every line took the editor's direction, decided once from the first 600
   characters when the note opened: an Arabic line typed into a new note (or
   under English) was an LTR paragraph. Its text sat at the left, its end was
   at its left edge, and the caret and selection followed rules no Arabic
   writer expects.

   Now a line with more Arabic letters than Latin ones is RTL, the way the
   Read view decides a paragraph (`blockDir`), and a line with no letters -
   blank, a number, a rule - follows the line above it, so a new line under
   Arabic starts at the right. */

import { RangeSetBuilder, type EditorState } from '@codemirror/state';
import { Decoration, ViewPlugin, type DecorationSet, type EditorView, type ViewUpdate } from '@codemirror/view';
import { blockDir } from '$lib/render';

const LETTER = /[A-Za-z؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]/;
// How far up a line with no letters looks for one that has.
const LOOK_UP = 200;

const MARK = {
  rtl: Decoration.line({ attributes: { dir: 'rtl' } }),
  ltr: Decoration.line({ attributes: { dir: 'ltr' } }),
};

type Dir = 'rtl' | 'ltr';

function own(text: string): Dir | null {
  return LETTER.test(text) ? (blockDir(text) as Dir) : null;
}

/** The direction of the nearest line above `number` that has letters. */
function above(state: EditorState, number: number): Dir | null {
  for (let n = number - 1; n >= 1 && number - n <= LOOK_UP; n--) {
    const dir = own(state.doc.line(n).text);
    if (dir) return dir;
  }
  return null;
}

function build(view: EditorView): DecorationSet {
  const out = new RangeSetBuilder<Decoration>();
  const { state } = view;
  for (const { from, to } of view.visibleRanges) {
    let line = state.doc.lineAt(from);
    let last = above(state, line.number);
    for (;;) {
      const dir = own(line.text) || last;
      // No letters anywhere above: the editor's own direction.
      if (dir) out.add(line.from, line.from, MARK[dir]);
      last = dir;
      if (line.to >= to || line.number >= state.doc.lines) break;
      line = state.doc.line(line.number + 1);
    }
  }
  return out.finish();
}

export const lineDirections = ViewPlugin.fromClass(class {
  decorations: DecorationSet;
  constructor(view: EditorView) { this.decorations = build(view); }
  update(u: ViewUpdate) {
    if (u.docChanged || u.viewportChanged) this.decorations = build(u.view);
  }
}, { decorations: v => v.decorations });
