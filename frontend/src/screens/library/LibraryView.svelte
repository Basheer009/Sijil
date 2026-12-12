<!--
  A Library file, read: one card per section, as split by the separator. A
  section can be copied, or copied out into a note or a todo in General -
  the Library belongs to no place. The text itself is never edited here.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { markHtml, queryRegex, renderBody } from '$lib/render';
  import { firstLine } from '$lib/text';
  import { fmtChars } from '$lib/format';
  import Icon from '../../ui/Icon.svelte';
  import { library } from './store.svelte';

  const doc = $derived(library.doc);
  const sections = $derived(library.sections);
  // Rendered once per file, separator or search - not on every redraw.
  const html = $derived.by(() => {
    const re = queryRegex(library.q);
    return sections.map(sec => markHtml(renderBody(sec), re) as string);
  });

  /* Click-to-copy for what a rendered body marked with `data-copy` (code,
   * commands), and a picture opens in the viewer. Delegated: the markup is
   * `{@html}`, which no handler of ours is attached to. Only inside this
   * file's body, and a click handled here stops here, so a window-wide copy
   * handler never runs it a second time. */
  async function onBodyClick(e: MouseEvent) {
    const root = e.currentTarget as HTMLElement;
    const el = e.target as HTMLElement;
    const picture = el.closest<HTMLElement>('img[data-media]');
    if (picture && root.contains(picture)) {
      e.preventDefault();
      e.stopPropagation();
      app.act('openMedia', Number(picture.dataset.media));
      return;
    }
    const target = el.closest<HTMLElement>('[data-copy]');
    if (!target || !root.contains(target)) return;
    e.preventDefault();
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(target.getAttribute('data-copy') || '');
    } catch { app.say('Could not reach the clipboard.', 'rose'); return; }
    // Feedback on the thing itself: a toast would cover the next thing the
    // user is about to copy.
    target.classList.add('is-copied');
    setTimeout(() => target.classList.remove('is-copied'), 1100);
  }
</script>

<div bind:this={library.scrollEl} class="flex-1 min-h-0 overflow-y-auto thin-scroll">
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div bind:this={library.bodyEl} class="read-col mx-auto px-6 pt-5 pb-16 flex flex-col gap-4" onclick={onBodyClick}>
    {#if doc}
      {#each sections as sec, i (`${doc.id}:${doc.separator}:${i}`)}
        <article class="card lib-section" data-copyout data-pid="0">
          <div class="flex items-center gap-2 px-4 pt-2.5 text-[11px] text-ink-4">
            {#if sections.length > 1}<span class="sec-num">{i + 1}</span>{/if}
            <span>{fmtChars(sec.length)} chars</span>
            <span class="flex-1"></span>
            <span class="sec-actions flex items-center gap-0.5">
              <button class="icon-btn icon-btn-sm" onclick={() => app.copyText(sec, 'Section copied.')} title="Copy this section"><Icon name="copy" size={13} /></button>
              <button class="icon-btn icon-btn-sm" onclick={() => app.sendTo('note', { text: sec, project_id: 0 })} title="Copy into a new note"><Icon name="note" size={13} /></button>
              <button class="icon-btn icon-btn-sm" onclick={() => app.sendTo('todo', { text: firstLine(sec, 200), project_id: 0 })} title="Make a todo from it"><Icon name="todo" size={13} /></button>
            </span>
          </div>
          <div class="px-4 pt-1 pb-3.5">
            <div class="prose">{@html html[i]}</div>
          </div>
        </article>
      {/each}
      {#if !sections.length}
        <div class="empty">
          <div class="badge"><Icon name="fileText" size={24} /></div>
          <div class="text-[14px] font-semibold text-ink-1">This file is empty</div>
        </div>
      {/if}
      {#if sections.length > 1}
        <div class="pt-4 text-center text-[11.5px] text-ink-4">{sections.length} sections · split on {doc.separator}</div>
      {/if}
    {/if}
  </div>
</div>
