/* Small jobs the Docs tab and the Docs & memory sheet share. */

import { GET, POST } from '$lib/api';
import { app } from '$lib/app.svelte';
import { shortPath } from '$lib/format';
import type { DocFile, OpenFile } from './types';

/**
 * Click-to-copy for anything a rendered body marked with `data-copy` - a
 * code block's button, an inline code span - and a picture opening in the
 * viewer. Delegated from the body: the markup is `{@html}`, so nothing in it
 * can carry a handler of its own.
 */
export async function copyFrom(event: MouseEvent) {
  const target = event.target as HTMLElement | null;
  const picture = target?.closest?.('img[data-media]') as HTMLElement | null;
  if (picture) { event.preventDefault(); app.act('openMedia', Number(picture.dataset.media), [Number(picture.dataset.media)]); return; }
  const el = target?.closest?.('[data-copy]') as (HTMLElement & { _copied?: ReturnType<typeof setTimeout> }) | null;
  if (!el) return;
  event.preventDefault();
  event.stopPropagation();
  const text = el.getAttribute('data-copy') || '';
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    await app.copyText(text);
    return;
  }
  // Feedback on the thing itself: a toast would cover the next thing the
  // user is about to copy.
  el.classList.add('is-copied');
  clearTimeout(el._copied);
  el._copied = setTimeout(() => el.classList.remove('is-copied'), 1100);
}

/** Open a doc or memory file in the app Windows uses for it. */
export function openInApp(path: string) {
  POST('/api/files/open', { path }).catch(e => app.fail(e));
}

/**
 * A copy of a file's text as a new note in this place. Through the Notes
 * screen when it is there - it opens the note to edit - else straight to
 * the server, and the note opened where it landed.
 */
export async function intoNote(f: DocFile | OpenFile) {
  try {
    const text = 'text' in f && typeof f.text === 'string'
      ? f.text : (await GET<OpenFile>(`/api/memory/file?path=${encodeURIComponent(f.path)}`)).text;
    if (app.has('newNote')) {
      const note = await app.act('newNote', text);
      if (note) app.say(`${shortPath(f.path)} copied into a new note.`, 'sage');
      return;
    }
    const note = await POST('/api/notes', { project_id: app.pid, body: text });
    app.refreshCounts();
    app.say(`${shortPath(f.path)} copied into a new note.`, 'sage', () => app.openItem('note', note), 'Open');
  } catch (error) { app.fail(error); }
}

/** The folder a set of files shares - what "Show in Explorer" opens for a
 *  folder row, which on the Memory side is a heading, not a real folder. */
export function commonDir(paths: string[]): string {
  if (!paths.length) return '';
  const split = (p: string) => p.split(/[\\/]/).slice(0, -1);
  let common = split(paths[0]);
  for (const p of paths.slice(1)) {
    const parts = split(p);
    let i = 0;
    while (i < common.length && i < parts.length && common[i].toLowerCase() === parts[i].toLowerCase()) i += 1;
    common = common.slice(0, i);
  }
  // A drive alone ("C:") is no folder anyone meant.
  return common.length > 1 ? common.join('\\') : '';
}
