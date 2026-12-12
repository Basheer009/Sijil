/* Languages, for colouring a note or a Scratchpad file - and the colours,
 * taken from the app's own tones so both themes hold. Each language loads
 * when a file of its kind is first opened. */

import { HighlightStyle, StreamLanguage, syntaxHighlighting, type LanguageSupport } from '@codemirror/language';
import type { Extension } from '@codemirror/state';
import { tags as t } from '@lezer/highlight';

const v = (name: string) => `rgb(var(--${name}))`;

export const highlight = syntaxHighlighting(HighlightStyle.define([
  { tag: [t.keyword, t.modifier, t.controlKeyword, t.operatorKeyword, t.definitionKeyword, t.moduleKeyword], color: v('c-plum') },
  { tag: [t.function(t.definition(t.variableName)), t.definition(t.typeName), t.className], color: v('c-sky') },
  { tag: [t.string, t.special(t.string), t.regexp], color: v('c-sage') },
  { tag: [t.number, t.bool, t.null, t.atom], color: v('c-amber') },
  { tag: [t.comment, t.lineComment, t.blockComment, t.meta, t.quote], color: v('text-4'), fontStyle: 'italic' },
  { tag: [t.typeName, t.namespace, t.self], color: v('c-clay') },
  { tag: [t.propertyName, t.attributeName], color: v('c-olive') },
  { tag: [t.tagName, t.angleBracket], color: v('c-rose') },
  { tag: [t.link, t.url], color: v('accent'), textDecoration: 'underline' },
  // Markdown: headings stand out, emphasis reads as emphasis.
  { tag: [t.heading1, t.heading2], color: v('text-1'), fontWeight: '700' },
  { tag: [t.heading3, t.heading4, t.heading5, t.heading6, t.heading], color: v('c-sky'), fontWeight: '700' },
  { tag: t.strong, fontWeight: '700' },
  { tag: t.emphasis, fontStyle: 'italic' },
  { tag: t.strikethrough, textDecoration: 'line-through' },
  { tag: t.monospace, color: v('c-clay') },
  { tag: [t.processingInstruction, t.contentSeparator], color: v('text-4') },
  { tag: t.inserted, color: v('c-sage') },
  { tag: t.deleted, color: v('c-rose') },
]));

type Loader = () => Promise<LanguageSupport | Extension>;

const legacy = (load: () => Promise<any>, name: string): Loader =>
  async () => StreamLanguage.define((await load())[name]);

/** A file's language by extension: a label for the status line, and how to
 *  load its colouring (none for text, logs, batch files). */
const LANGS: Record<string, { label: string; load?: Loader }> = {};
const add = (exts: string, label: string, load?: Loader) => exts.split(' ').forEach(e => { LANGS[e] = { label, load }; });

add('py pyw', 'Python', async () => (await import('@codemirror/lang-python')).python());
add('js mjs cjs', 'JavaScript', async () => (await import('@codemirror/lang-javascript')).javascript());
add('jsx', 'JSX', async () => (await import('@codemirror/lang-javascript')).javascript({ jsx: true }));
add('ts', 'TypeScript', async () => (await import('@codemirror/lang-javascript')).javascript({ typescript: true }));
add('tsx', 'TSX', async () => (await import('@codemirror/lang-javascript')).javascript({ jsx: true, typescript: true }));
add('json jsonl', 'JSON', async () => (await import('@codemirror/lang-json')).json());
add('md markdown', 'Markdown', async () => (await import('@codemirror/lang-markdown')).markdown());
add('css scss', 'CSS', async () => (await import('@codemirror/lang-css')).css());
add('html htm svelte vue', 'HTML', async () => (await import('@codemirror/lang-html')).html());
add('xml svg xaml csproj', 'XML', async () => (await import('@codemirror/lang-xml')).xml());
add('sh bash zsh', 'Shell', legacy(() => import('@codemirror/legacy-modes/mode/shell'), 'shell'));
add('ps1 psm1 psd1', 'PowerShell', legacy(() => import('@codemirror/legacy-modes/mode/powershell'), 'powerShell'));
add('sql', 'SQL', async () => (await import('@codemirror/lang-sql')).sql());
add('yml yaml', 'YAML', async () => (await import('@codemirror/lang-yaml')).yaml());
add('toml', 'TOML', legacy(() => import('@codemirror/legacy-modes/mode/toml'), 'toml'));
add('go', 'Go', async () => (await import('@codemirror/lang-go')).go());
add('c h', 'C', async () => (await import('@codemirror/lang-cpp')).cpp());
add('cpp cc hpp cxx', 'C++', async () => (await import('@codemirror/lang-cpp')).cpp());
add('cs', 'C#', legacy(() => import('@codemirror/legacy-modes/mode/clike'), 'csharp'));
add('java', 'Java', async () => (await import('@codemirror/lang-java')).java());
add('kt kts', 'Kotlin', legacy(() => import('@codemirror/legacy-modes/mode/clike'), 'kotlin'));
add('diff patch', 'Diff', legacy(() => import('@codemirror/legacy-modes/mode/diff'), 'diff'));
add('ini cfg conf properties env', 'Config', legacy(() => import('@codemirror/legacy-modes/mode/properties'), 'properties'));
add('cmd bat', 'Batch');
add('graphql gql', 'GraphQL');
add('txt log', 'Text');

/** The language of a name or an extension (`notes.md`, `py`, `markdown`). */
export function langOf(nameOrExt: string): { key: string; label: string; load?: Loader } {
  const raw = String(nameOrExt || '').toLowerCase();
  const ext = raw.includes('.') ? raw.split('.').pop() || '' : raw;
  const hit = LANGS[ext];
  if (hit) return { key: ext, ...hit };
  // Whole names with no extension that are still text (see scratchpad.py's
  // _TEXT_NAMES): a Dockerfile, a bare .env.
  if (/(^|[\\/])\.env$/.test(raw)) return { key: 'env', ...LANGS.env };
  return { key: 'text', label: 'Text' };
}

const cache = new Map<string, Promise<Extension>>();

/** The colouring for a language key, loaded once. Text has none. */
export function loadLanguage(key: string): Promise<Extension> {
  const def = LANGS[key];
  if (!def?.load) return Promise.resolve([]);
  if (!cache.has(key)) cache.set(key, def.load().then(x => x as Extension).catch(() => []));
  return cache.get(key)!;
}
