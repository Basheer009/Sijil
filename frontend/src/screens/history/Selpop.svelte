<!--
  Two things every rendered body shares, whichever screen drew it:

  - The selection popover. Select a passage of a response - or of a note, a
    doc, a Library file - and it can become a note or a todo on the spot.
    The source rides along, so the new item remembers where it came from:
    a holder says what it is with `data-response-id` or `data-note-id` (and
    `data-pid`, the place it belongs to); `data-copyout` marks text that can
    be copied out but has no source to point back to.
  - Click-to-copy on what `renderBody` marked with `data-copy`: a code
    block's or a table's button, an inline code span. Delegated from the
    window, because `{@html}` content has no handlers of its own.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { icon } from '$lib/icons';
  import { selectionHtml, selectionMarkdown } from '$lib/selmd';

  const HOLDER = '[data-response-id],[data-note-id],[data-copyout],[data-rid],[data-nid]';
  const RENDERED = HOLDER + ',.prose';
  const WIDTH = 230;
  const WIDE = 318;

  let pop = $state<{ x: number; y: number; text: string; plain: string; response_id: number; note_id: number; project_id: number | null } | null>(null);

  /** Whether the markdown says more than the text as drawn: a bullet, a
   *  heading's #, a **, a fence. Spacing alone is not a difference - a
   *  passage of plain sentences copies the same either way, and gets one
   *  Copy (3.6). */
  function differs(md: string, plain: string) {
    const flat = (t: string) => t.replace(/\s+/g, ' ').trim();
    return flat(md) !== flat(plain);
  }

  function onMouseUp(event: MouseEvent) {
    // Let the click that made the selection finish first; a click on the
    // popover itself must not re-read an already collapsed selection.
    setTimeout(() => {
      if ((event.target as HTMLElement)?.closest?.('.selpop')) return;
      const sel = window.getSelection();
      const text = sel ? sel.toString() : '';
      if (!sel || sel.isCollapsed || text.trim().length < 2) { pop = null; return; }
      const node = sel.anchorNode;
      const anchor = node?.nodeType === 1 ? node as Element : node?.parentElement;
      // Text typed into a box is the user's already; nothing to copy out.
      if (anchor?.closest('input, textarea, [contenteditable="true"], .cm-editor')) { pop = null; return; }
      const holder = anchor?.closest<HTMLElement>(HOLDER);
      if (!holder) { pop = null; return; }
      const rect = sel.getRangeAt(0).getBoundingClientRect();
      const d = holder.dataset;
      // Markdown, not the text as drawn: a list keeps its bullets. The text
      // as drawn is offered beside it only when the two differ.
      const md = selectionMarkdown(sel);
      const plain = differs(md, text) ? text : '';
      const width = plain ? WIDE : WIDTH;
      pop = {
        x: Math.min(Math.max(8, rect.left + rect.width / 2 - width / 2), window.innerWidth - width - 8),
        y: rect.top > 60 ? rect.top - 46 : rect.bottom + 8,
        text: md,
        plain,
        response_id: Number(d.responseId || d.rid || 0),
        note_id: Number(d.noteId || d.nid || 0),
        project_id: d.pid !== undefined && d.pid !== '' ? Number(d.pid) || 0 : null,
      };
    }, 10);
  }

  function onMouseDown(event: MouseEvent) {
    if (!(event.target as HTMLElement)?.closest?.('.selpop')) pop = null;
  }

  async function to(where: 'note' | 'todo' | 'copy' | 'plain') {
    const p = pop;
    pop = null;
    if (!p) return;
    if (where === 'copy' || where === 'plain') {
      window.getSelection()?.removeAllRanges();
      await app.copyText(where === 'plain' ? p.plain : p.text, where === 'plain' ? 'Copied as text.' : undefined);
      return;
    }
    // A todo keeps a link to the note it came from; a new note made from a
    // note's passage is its own thing.
    await app.sendTo(where, { text: p.text, response_id: p.response_id, note_id: where === 'todo' ? p.note_id : 0,
                              project_id: p.project_id });
  }

  /** Ctrl+C on rendered text copies the markdown too - the text a reader
   *  sees has lost every bullet - and keeps the HTML for a rich paste. */
  function onCopy(event: ClipboardEvent) {
    if (event.defaultPrevented || !event.clipboardData) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return;
    const common = sel.getRangeAt(0).commonAncestorContainer;
    const at = common.nodeType === 1 ? common as Element : common.parentElement;
    if (!at || at.closest('input, textarea, [contenteditable="true"], .cm-editor') || !at.closest(RENDERED)) return;
    event.preventDefault();
    event.clipboardData.setData('text/plain', selectionMarkdown(sel));
    event.clipboardData.setData('text/html', selectionHtml(sel));
  }

  /** Click-to-copy, and a picture in a body opening in the viewer. */
  async function onClick(event: MouseEvent) {
    if (event.defaultPrevented || event.button !== 0) return;
    const target = event.target as HTMLElement | null;
    // Inside an editor, `data-copy` is text being written, not a button.
    if (!target?.closest || target.closest('.cm-editor')) return;
    const picture = target.closest<HTMLElement>('img[data-media]');
    if (picture) { event.preventDefault(); app.act('openMedia', Number(picture.dataset.media), [Number(picture.dataset.media)]); return; }
    const copy = target.closest<HTMLElement & { copiedTimer?: ReturnType<typeof setTimeout> }>('[data-copy]');
    if (!copy) return;
    // A drag that selected part of an inline span is the user copying a
    // piece of it - the selection popover's job, not this one's.
    if (copy.tagName === 'CODE' && String(window.getSelection() || '').trim()) return;
    event.preventDefault();
    event.stopPropagation();
    const text = copy.getAttribute('data-copy') || '';
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const box = document.createElement('textarea');
      box.value = text;
      box.style.cssText = 'position:fixed;top:-1000px;opacity:0';
      document.body.appendChild(box);
      box.select();
      const ok = document.execCommand('copy');
      box.remove();
      if (!ok) { app.say('Could not reach the clipboard.', 'rose'); return; }
    }
    // Feedback on the thing itself: a toast would cover the next thing the
    // user is about to copy.
    copy.classList.add('is-copied');
    clearTimeout(copy.copiedTimer);
    copy.copiedTimer = setTimeout(() => copy.classList.remove('is-copied'), 1100);
  }

  // The popover is placed against the selection when it was made; anything
  // that moves the text out from under it puts it away.
  function hide() { if (pop) pop = null; }

  $effect(() => {
    const scroll = () => hide();
    const selection = () => { if (pop && window.getSelection()?.isCollapsed) pop = null; };
    window.addEventListener('scroll', scroll, true);
    document.addEventListener('selectionchange', selection);
    return () => { window.removeEventListener('scroll', scroll, true); document.removeEventListener('selectionchange', selection); };
  });
</script>

<svelte:window onmouseup={onMouseUp} onmousedown={onMouseDown} onclick={onClick} oncopy={onCopy} onresize={hide} />

{#if pop}
  <!-- Pressed without taking the selection away: the passage is what is sent. -->
  <div class="selpop" style:left="{pop.x}px" style:top="{pop.y}px" role="toolbar" tabindex="-1" onmousedown={e => e.preventDefault()}>
    <button onclick={() => to('note')}><span class="ico">{@html icon('note', 13)}</span>Note</button>
    <button onclick={() => to('todo')}><span class="ico">{@html icon('todo', 13)}</span>Todo</button>
    <span class="sep"></span>
    <button onclick={() => to('copy')} title={pop.plain ? 'Copy as Markdown - bullets, headings and code marks kept' : 'Copy'}><span class="ico">{@html icon('copy', 13)}</span>Copy</button>
    {#if pop.plain}
      <button onclick={() => to('plain')} title="Copy the text as it reads on screen, without the Markdown marks"><span class="ico">{@html icon('fileText', 13)}</span>Copy text</button>
    {/if}
  </div>
{/if}
