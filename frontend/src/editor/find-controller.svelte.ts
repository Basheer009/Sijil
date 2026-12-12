/* The find bar's state, owned by whichever screen holds the editor - so its
 * key handler can open it (Ctrl+F, Ctrl+H), step it (F3) and close it (Esc). */

import type { EditorView } from '@codemirror/view';
import { clearFind, findState, findStep, replaceAll, replaceOne, runFind, type FindOptions } from './find';
import { fmtNum } from '$lib/format';

export class FindController {
  open = $state(false);
  replace = $state(false);
  q = $state('');
  rep = $state('');
  caseSens = $state(false);
  word = $state(false);
  regex = $state(false);
  count = $state(0);
  pos = $state(-1);
  error = $state('');
  gotoOpen = $state(false);
  gotoLine = $state('');
  /** Bumped to move the focus into the bar's boxes. */
  focusFind = $state(0);
  focusReplace = $state(0);
  focusGoto = $state(0);

  constructor(private view: () => EditorView | null | undefined, private say: (text: string) => void = () => {}) {}

  get options(): FindOptions { return { q: this.q, caseSens: this.caseSens, word: this.word, regex: this.regex }; }

  get label() {
    if (this.error) return this.error;
    if (!this.q) return '';
    if (!this.count) return 'No results';
    return `${this.pos < 0 ? '?' : fmtNum(this.pos + 1)} of ${fmtNum(this.count)}`;
  }

  show(withReplace = false) {
    const v = this.view();
    if (!v) return;
    const r = v.state.selection.main;
    const picked = v.state.sliceDoc(r.from, r.to);
    if (picked && !picked.includes('\n')) this.q = picked;
    const wasOpen = this.open;
    this.open = true;
    this.gotoOpen = false;
    if (withReplace) this.replace = true;
    else if (!wasOpen) this.replace = false;
    this.run(true);
    if (withReplace && this.q) this.focusReplace += 1; else this.focusFind += 1;
  }

  close() {
    this.open = false;
    const v = this.view();
    if (v) { clearFind(v); v.focus(); }
  }

  run(jump: boolean) {
    const v = this.view();
    if (!v) return;
    const r = runFind(v, this.options, jump);
    this.count = r.count;
    this.pos = r.pos;
    this.error = r.error;
  }

  /** The text changed under the matches: count again, keep the place. */
  refresh() {
    const v = this.view();
    if (!v || !this.open) return;
    const s = findState(v);
    this.count = s.matches.length;
    this.pos = s.current;
  }

  step(delta: number) {
    const v = this.view();
    if (!v) return;
    if (!findState(v).matches.length) { if (this.q) this.run(true); return; }
    this.pos = findStep(v, delta);
  }

  toggle(key: 'caseSens' | 'word' | 'regex') {
    this[key] = !this[key];
    this.run(true);
  }

  replaceOne() {
    const v = this.view();
    if (!v) return;
    replaceOne(v, this.options, this.rep);
    this.refresh();
  }

  replaceAll() {
    const v = this.view();
    if (!v) return;
    const n = replaceAll(v, this.options, this.rep);
    this.refresh();
    if (n) this.say(`Replaced ${fmtNum(n)} match${n === 1 ? '' : 'es'}.`);
  }

  showGoto() {
    if (!this.view()) return;
    this.gotoOpen = true;
    this.gotoLine = '';
    this.focusGoto += 1;
  }

  /** Whether Esc had something of the bar's to close. */
  escape(): boolean {
    if (this.gotoOpen) { this.gotoOpen = false; this.view()?.focus(); return true; }
    if (this.open) { this.close(); return true; }
    return false;
  }
}
