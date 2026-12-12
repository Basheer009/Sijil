<!--
  The text editor: CodeMirror 6. One component serves the note editor and the
  Scratchpad's reader.

  Each document keeps its own editor state for the session (`docKey`), so
  switching notes keeps every note's undo history and cursor - as long as its
  text is still what it was when it was left. The view itself is never put in
  reactive state: a proxied editor breaks in ways that only show up three
  clicks later.

  Text flows one way: `text` in, `onchange(text)` out. A `text` that differs
  from what is on screen (a file reloaded from disk) replaces it without
  adding to the undo history.
-->
<script module lang="ts">
  import type { EditorState as State } from '@codemirror/state';
  // Per document, for the session: note id -> its last state.
  const states = new Map<string, State>();
</script>

<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { Compartment, EditorSelection, EditorState, Transaction, type Extension } from '@codemirror/state';
  import { EditorView, keymap, lineNumbers as gutterNumbers, highlightActiveLine, highlightActiveLineGutter,
    drawSelection, dropCursor, placeholder as placeholderExt, type Command } from '@codemirror/view';
  import { defaultKeymap, history, historyKeymap, indentLess, indentMore, insertTab, deleteLine,
    copyLineDown, selectLine, cursorCharLeft, cursorCharRight } from '@codemirror/commands';
  import { lineDirections } from './bidi';
  import { bracketMatching } from '@codemirror/language';
  import { highlightSelectionMatches } from '@codemirror/search';
  import { highlight, loadLanguage } from './languages';
  import { findField } from './find';
  import { noteWords } from './words';
  import { blockDir } from '$lib/render';
  import './editor.css';

  export interface Status { line: number; col: number; sel: number; lines: number }

  let { docKey, text, readOnly = false, lang = 'text', wrap = true, lineNumbers = false, fontSize = 13,
    placeholder = '', complete = false, class: cls = '', onchange, onstatus, onblur, onpaste, onready }: {
    docKey: string | number; text: string; readOnly?: boolean; lang?: string; wrap?: boolean;
    lineNumbers?: boolean; fontSize?: number; placeholder?: string; class?: string;
    /** Offer the words already in the document as one types (3.9). */
    complete?: boolean;
    onchange?: (text: string) => void; onstatus?: (s: Status) => void; onblur?: () => void;
    onpaste?: (e: ClipboardEvent, view: EditorView) => boolean; onready?: (view: EditorView) => void;
  } = $props();

  let host: HTMLDivElement;
  let view: EditorView | null = null;
  let shownKey = '';
  let applying = false;          // swapping or replacing a doc is not an edit
  let statusFrame = 0;

  const wrapC = new Compartment();
  const numbersC = new Compartment();
  const readOnlyC = new Compartment();
  const langC = new Compartment();
  const dirC = new Compartment();
  const placeholderC = new Compartment();
  const linesDirC = new Compartment();
  const completeC = new Compartment();

  // Text a person writes - a note - takes each line's own direction (bidi.ts).
  // Code keeps one direction: an Arabic comment must not flip its line.
  const proseLang = (l: string) => !l || l === 'text' || l === 'markdown';

  /* Ctrl+D the Notepad++ way: the line again below it, or the selection again. */
  function duplicate(v: EditorView): boolean {
    if (v.state.readOnly) return false;
    const sel = v.state.selection;
    if (sel.ranges.every(r => r.empty)) return copyLineDown(v);
    v.dispatch(v.state.changeByRange(r => (r.empty ? { range: r }
      : { changes: { from: r.to, insert: v.state.sliceDoc(r.from, r.to) }, range: EditorSelection.range(r.to, r.to + (r.to - r.from)) })),
    { userEvent: 'input.duplicate' });
    return true;
  }

  /* Tab inserts a tab, or indents a selection of several lines. */
  function tab(v: EditorView): boolean {
    const sel = v.state.selection.main;
    if (!sel.empty && v.state.sliceDoc(sel.from, sel.to).includes('\n')) return indentMore(v);
    return insertTab(v);
  }

  /* An arrow that steps forward onto the place where a wrapped line breaks:
     the caret goes to the start of the next row, as in Notepad. That place
     is both the end of one row and the start of the next; CodeMirror keeps a
     caret that moved forward on the row it came from, so after "in " the
     next press seemed to skip the "H" of the word below. */
  function wrapAware(move: Command): Command {
    return v => {
      const before = v.state.selection.main.head;
      if (!move(v)) return false;
      const sel = v.state.selection.main;
      if (sel.empty && sel.head > before && sel.assoc < 0) {
        const end = v.coordsAtPos(sel.head, -1), start = v.coordsAtPos(sel.head, 1);
        if (end && start && start.top > end.bottom - 2) {
          v.dispatch({ selection: EditorSelection.cursor(sel.head, 1, sel.bidiLevel ?? undefined), scrollIntoView: true, userEvent: 'select' });
        }
      }
      return true;
    };
  }

  const keys = keymap.of([
    // Ahead of the default keys; Shift+arrow still selects as it did.
    { key: 'ArrowRight', run: wrapAware(cursorCharRight) },
    { key: 'ArrowLeft', run: wrapAware(cursorCharLeft) },
    { key: 'Mod-d', run: duplicate, preventDefault: true },
    { key: 'Mod-Shift-k', run: deleteLine },
    { key: 'Mod-l', run: selectLine, preventDefault: true },
    { key: 'Tab', run: tab, shift: indentLess },
    ...historyKeymap,
    ...defaultKeymap,
  ]);

  function config(): Extension[] {
    return [
      history(),
      drawSelection(),
      dropCursor(),
      highlightActiveLine(),
      highlightActiveLineGutter(),
      highlightSelectionMatches({ minSelectionLength: 2 }),
      bracketMatching(),
      highlight,
      findField,
      keys,
      EditorState.tabSize.of(4),
      EditorView.perLineTextDirection.of(true),
      EditorView.contentAttributes.of({ spellcheck: 'false', autocorrect: 'off', autocapitalize: 'off' }),
      wrapC.of(wrap ? EditorView.lineWrapping : []),
      numbersC.of(lineNumbers ? gutterNumbers() : []),
      readOnlyC.of([EditorState.readOnly.of(readOnly)]),
      langC.of([]),
      dirC.of(EditorView.contentAttributes.of({ dir: blockDir(text.slice(0, 600)) })),
      placeholderC.of(placeholder ? placeholderExt(placeholder) : []),
      linesDirC.of(proseLang(lang) ? lineDirections : []),
      completeC.of(complete && !readOnly ? noteWords : []),
      EditorView.updateListener.of(u => {
        if (u.docChanged && !applying) onchange?.(u.state.doc.toString());
        if (u.docChanged || u.selectionSet) queueStatus();
        if (u.focusChanged && !u.view.hasFocus) onblur?.();
      }),
      EditorView.domEventHandlers({
        paste: (e, v) => onpaste?.(e, v) ?? false,
      }),
    ];
  }

  function freshState(value: string) {
    return EditorState.create({ doc: value, extensions: config() });
  }

  function queueStatus() {
    if (!onstatus || statusFrame) return;
    statusFrame = requestAnimationFrame(() => {
      statusFrame = 0;
      if (!view) return;
      const s = view.state;
      const head = s.selection.main.head;
      const line = s.doc.lineAt(head);
      const sel = s.selection.ranges.reduce((n, r) => n + r.to - r.from, 0);
      onstatus?.({ line: line.number, col: head - line.from + 1, sel, lines: s.doc.lines });
    });
  }

  /** Show `docKey`'s document: its own state when its text is unchanged,
   *  else a fresh one. Settings are re-applied either way - a kept state
   *  carries the wrap and numbers it was left with. */
  function show(key: string, value: string) {
    if (!view) return;
    if (shownKey) states.set(shownKey, view.state);
    const kept = states.get(key);
    applying = true;
    view.setState(kept && kept.doc.toString() === value ? kept : freshState(value));
    applying = false;
    shownKey = key;
    reconfigure();
    applyLanguage();
    queueStatus();
  }

  function reconfigure() {
    if (!view) return;
    view.dispatch({ effects: [
      wrapC.reconfigure(wrap ? EditorView.lineWrapping : []),
      numbersC.reconfigure(lineNumbers ? gutterNumbers() : []),
      readOnlyC.reconfigure([EditorState.readOnly.of(readOnly)]),
      dirC.reconfigure(EditorView.contentAttributes.of({ dir: blockDir(view.state.doc.sliceString(0, 600)) })),
      placeholderC.reconfigure(placeholder ? placeholderExt(placeholder) : []),
      linesDirC.reconfigure(proseLang(lang) ? lineDirections : []),
      completeC.reconfigure(complete && !readOnly ? noteWords : []),
    ] });
  }

  let langToken = 0;
  async function applyLanguage() {
    const token = ++langToken;
    const ext = await loadLanguage(lang);
    if (!view || token !== langToken) return;
    view.dispatch({ effects: langC.reconfigure(ext) });
  }

  onMount(() => {
    view = new EditorView({ parent: host, state: freshState(text) });
    shownKey = String(docKey);
    applyLanguage();
    queueStatus();
    onready?.(view);
  });

  onDestroy(() => {
    if (view && shownKey) states.set(shownKey, view.state);
    cancelAnimationFrame(statusFrame);
    view?.destroy();
    view = null;
  });

  // Another document, or this one's text changed from outside.
  $effect(() => {
    const key = String(docKey);
    const value = text;
    if (!view) return;
    if (key !== shownKey) { show(key, value); return; }
    if (view.state.doc.toString() !== value) {
      applying = true;
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: value },
        annotations: Transaction.addToHistory.of(false),
      });
      applying = false;
    }
  });

  $effect(() => { void wrap; void lineNumbers; void readOnly; void placeholder; void complete; reconfigure(); });
  $effect(() => { void lang; applyLanguage(); reconfigure(); });

  /* ── what the parent can ask of it (bind:this) ─────────────────────────── */
  export function getView() { return view; }
  export function getText() { return view?.state.doc.toString() ?? text; }
  export function focus(atEnd = false) {
    requestAnimationFrame(() => {
      if (!view) return;
      if (atEnd) view.dispatch({ selection: EditorSelection.cursor(view.state.doc.length), scrollIntoView: true });
      view.focus();
    });
  }
  export function replaceSelection(insert: string) {
    if (!view) return;
    view.dispatch(view.state.replaceSelection(insert), { scrollIntoView: true, userEvent: 'input' });
    view.focus();
  }
  /** Run a text -> text tool on the selection, or on everything without one. */
  export function transform(fn: (t: string) => string) {
    if (!view) return;
    const s = view.state;
    const sel = s.selection.main;
    if (!sel.empty) {
      const out = fn(s.sliceDoc(sel.from, sel.to));
      view.dispatch({ changes: { from: sel.from, to: sel.to, insert: out },
        selection: EditorSelection.range(sel.from, sel.from + out.length), userEvent: 'input' });
    } else {
      view.dispatch({ changes: { from: 0, to: s.doc.length, insert: fn(s.doc.toString()) }, userEvent: 'input' });
    }
    view.focus();
  }
  export function gotoLine(n: number) {
    if (!view) return;
    const line = view.state.doc.line(Math.max(1, Math.min(view.state.doc.lines, n)));
    view.dispatch({ selection: EditorSelection.cursor(line.from), effects: EditorView.scrollIntoView(line.from, { y: 'start', yMargin: 120 }) });
    view.focus();
  }
  export function selectedText() {
    if (!view) return '';
    const r = view.state.selection.main;
    return view.state.sliceDoc(r.from, r.to);
  }
</script>

<div bind:this={host} class="sj-editor {cls}" class:is-readonly={readOnly} style="--ed-font:{fontSize}px"></div>
