<!--
  The picture viewer: the image on the left, what it is and what points at
  it on the right. Arrows step, Z zooms, Ctrl+C copies the image. With the
  inbox it walks screenshots that are not in Sijil yet: Enter adds, Del skips.

  Not a `Sheet`: the one scrim that is nearly black - a picture is looked at,
  not read over. Right-click on the image gets the shell's picture menu.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { portal } from '$lib/dom';
  import { dirOf, fmtBytes, fmtDate, fmtFull, shortPath } from '$lib/format';
  import { firstLine } from '$lib/text';
  import Icon from '../../ui/Icon.svelte';
  import { media, mediaOrigin, mediaTitle, inboxSrc } from './store.svelte';

  const mv = $derived(media.mv);
  const item = $derived(mv.shots ? null : mv.item);
  const shot = $derived(media.shot);
  const count = $derived(media.count);
  const zoomTitle = $derived(mv.zoom ? 'Fit to the window (Z)' : 'Actual size (Z)');
  const places = $derived([{ id: 0, name: 'General' }, ...app.projects]);

  /* The viewer's keys. The shell gives a sheet the keys and Esc (un-zoom
   * first, then close - `onEscape` in index.ts); the rest are here, unless a
   * box in the side panel has them. */
  function onKey(e: KeyboardEvent) {
    if (app.sheet?.kind !== 'viewer' || app.menu || e.altKey) return;
    const t = e.target as HTMLElement | null;
    if (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
    const ctrl = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault(); media.step(e.key === 'ArrowLeft' ? -1 : 1); return;
    }
    // Ctrl+C copies the picture - unless text in the panel is selected.
    if (ctrl && key === 'c' && !mv.shots && !String(window.getSelection() || '')) {
      e.preventDefault(); media.copyImage(item); return;
    }
    if (ctrl) return;
    if (mv.shots && e.key === 'Enter') { e.preventDefault(); media.decideShot(true); return; }
    if (e.key === 'Delete') {
      e.preventDefault();
      if (mv.shots) media.decideShot(false); else media.remove(item);
      return;
    }
    if (key === 'z') { e.preventDefault(); mv.zoom = !mv.zoom; }
  }

  function closeOnBackdrop(e: MouseEvent) {
    if (e.target === e.currentTarget && e.button === 0) media.close();
  }
</script>

<svelte:window onkeydown={onKey} />

<div use:portal class="viewer" role="dialog" aria-modal="true" aria-label="Picture" tabindex="-1" onmousedown={closeOnBackdrop}>
  <div class="viewer-stage" class:is-zoomed={mv.zoom} role="presentation" onmousedown={closeOnBackdrop}>
    {#if item && !item.missing}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
      <img src="/api/media/{item.id}/file" alt={mediaTitle(item)} draggable="false" title={zoomTitle}
           onclick={() => (mv.zoom = !mv.zoom)}>
    {:else if shot}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
      <img src={inboxSrc(shot)} alt={shot.name} draggable="false" title={zoomTitle}
           onclick={() => (mv.zoom = !mv.zoom)}>
    {:else if item?.missing}
      <div class="empty">
        <div class="badge"><Icon name="image" size={24} /></div>
        <div class="text-[14px] font-semibold text-ink-1">The file for this image is missing</div>
      </div>
    {:else}
      <span class="spinner"></span>
    {/if}
    {#if count > 1}
      <button class="viewer-nav left-4" onclick={() => media.step(-1)} title="Previous (←)"><Icon name="chevronLeft" size={22} stroke={2.2} /></button>
      <button class="viewer-nav right-4" onclick={() => media.step(1)} title="Next (→)"><Icon name="chevronRight" size={22} stroke={2.2} /></button>
      <div class="viewer-count tabular-nums">{mv.idx + 1} / {count}</div>
    {/if}
  </div>

  {#if shot}
    <!-- A screenshot still in the inbox: look, then add it or skip it. -->
    <aside class="viewer-side thin-scroll">
      <div class="flex flex-col gap-4">
        <div class="flex items-center gap-1">
          <span class="chip" style="--c: var(--c-sky)"><Icon name="camera" size={11} />{shot.filed?.length ? 'Not in this project yet' : 'Not in Sijil yet'}</span>
          <span class="flex-1"></span>
          <button class="icon-btn" onclick={() => media.close()} title="Close (Esc)"><Icon name="x" size={16} /></button>
        </div>
        <div>
          <div class="text-[15px] font-semibold text-ink-1 break-words">{shot.name}</div>
          <div class="text-[11.5px] text-ink-4 mt-1.5 leading-relaxed">
            {fmtFull(shot.at)} · {fmtBytes(shot.bytes)}
            <span class="block mono truncate" title={shot.path}>{shortPath(shot.path)}</span>
          </div>
        </div>
        {#if shot.filed?.length}
          <div class="panel px-3 py-2 text-[12px] text-ink-2 leading-relaxed">
            Already in <b>{media.inboxWhere(shot)}</b>. Adding it here keeps it there too.
          </div>
        {/if}
        <div class="flex flex-col gap-1.5">
          <button class="btn btn-accent" onclick={() => media.decideShot(true)} title="Enter">
            <Icon name="plus" size={14} stroke={2.2} />Add to {app.placeName(app.pid)}</button>
          <button class="btn" onclick={() => media.decideShot(false)} title="Delete - it stays in the folder, it just stops being offered">
            <Icon name="x" size={13} stroke={2.2} />Skip this one</button>
        </div>
        <div class="text-[11.5px] text-ink-4 leading-relaxed">
          <kbd>Enter</kbd> adds, <kbd>Del</kbd> skips, <kbd>←</kbd> <kbd>→</kbd> step through the inbox. Skipping never touches the file.
        </div>
      </div>
    </aside>
  {:else if item}
    <aside class="viewer-side thin-scroll">
      <div class="flex items-center gap-1">
        <span class="chip chip-quiet" style="--c: var(--c-{item.project_color || 'tan'})">{item.project_name || 'General'}</span>
        <span class="flex-1"></span>
        <button class="icon-btn flag-pinned" class:is-on={!!item.pinned} onclick={() => media.togglePin(item)}
                title={item.pinned ? 'Unpin' : 'Pin to the top of Media'}>
          <Icon name="pin" size={15} stroke={item.pinned ? 2.4 : 1.8} /></button>
        <button class="icon-btn" onclick={() => media.remove(item)} title="Delete (Del)"><Icon name="trash" size={15} /></button>
        <button class="icon-btn" onclick={() => media.close()} title="Close (Esc)"><Icon name="x" size={16} /></button>
      </div>

      <div class="flex flex-col gap-4 mt-3">
        <div>
          <!-- Keyed by picture: stepping to the next one must not carry a
               half-typed title across. A box saves when it lets go. -->
          {#key item.id}
            <input class="doc-title text-[17px]!" value={item.title} placeholder={mediaTitle(item)} dir={dirOf(item.title)}
                   onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); e.currentTarget.blur(); } }}
                   onblur={e => media.saveText('title', e.currentTarget.value)}>
            <textarea class="field mt-2 text-[13px]! min-h-[72px]!" value={item.caption} placeholder="What is this? A caption makes it findable."
                      dir={dirOf(item.caption)} onblur={e => media.saveText('caption', e.currentTarget.value)}></textarea>
          {/key}
          <div class="text-[11.5px] text-ink-4 mt-2 leading-relaxed">
            {mediaOrigin(item)} · {fmtFull(item.occurred_at)}<br>
            <span class="tabular-nums">{item.width} × {item.height} · {fmtBytes(item.bytes)}</span>
            {#if item.source_path}<span class="block mono truncate" title={item.source_path}>{item.source_path}</span>{/if}
          </div>
        </div>

        <div class="grid grid-cols-2 gap-1.5">
          <button class="btn btn-sm" onclick={() => media.copyImage(item)} title="Ctrl+C - paste it into Claude Code, a chat or a document">
            <Icon name="copy" size={13} />Copy image</button>
          <button class="btn btn-sm" onclick={() => media.copyPath(item)} disabled={!item.path} title="The stored file's path - give it to Claude Code to read">
            <Icon name="file" size={13} />Copy path</button>
          <button class="btn btn-sm" onclick={() => media.openFile(item)} disabled={!!item.missing}><Icon name="external" size={13} />Open</button>
          <button class="btn btn-sm" onclick={() => app.reveal(item.path)} disabled={!item.path}><Icon name="folderOpen" size={13} />Show file</button>
        </div>

        <div>
          <div class="viewer-label"><Icon name="responses" size={12} />Shown to Claude</div>
          {#each item.responses as r (r.id)}
            <button class="viewer-link" onclick={() => app.act('peekResponse', r.id)}>
              <span class="line-clamp-2 text-ink-1" dir={dirOf(r.prompt)}>{r.prompt || firstLine(r.head)}</span>
              <span class="text-[11px] text-ink-4">{r.project_name} · {fmtDate(r.occurred_at)}</span>
            </button>
          {:else}
            <div class="text-[12px] text-ink-4 px-1">Not in any prompt Sijil has filed.</div>
          {/each}
        </div>

        <div>
          <div class="viewer-label"><Icon name="todo" size={12} />Todos
            <span class="flex-1"></span>
            <button class="viewer-add" onclick={() => media.todoFrom(item)}><Icon name="plus" size={11} stroke={2.4} />Todo</button>
          </div>
          {#each item.todos as t (t.id)}
            <button class="viewer-link" class:opacity-60={!!t.done} class:line-through={!!t.done}
                    onclick={() => { media.close(); app.openItem('todo', t); }}>
              <span class="truncate text-ink-1" dir={dirOf(t.text)}>{t.text.split('\n')[0]}</span>
            </button>
          {/each}
        </div>

        <div>
          <div class="viewer-label"><Icon name="note" size={12} />In notes
            <span class="flex-1"></span>
            <button class="viewer-add" onclick={() => media.noteFrom(item)}><Icon name="plus" size={11} stroke={2.4} />Note</button>
            <button class="viewer-add" onclick={() => media.copyMarkdown(item)} title="The line that shows this image in any note">
              <Icon name="copy" size={11} />Markdown</button>
          </div>
          {#each item.notes as n (n.id)}
            <button class="viewer-link" onclick={() => { media.close(); app.openItem('note', n); }}>
              <span class="truncate text-ink-1">{n.title || 'Untitled note'}</span>
            </button>
          {/each}
        </div>

        <label class="flex items-center justify-between gap-3 text-[12px] text-ink-3">
          <span>Belongs to</span>
          <select class="field min-h-[28px]! h-[28px]! text-[12px]! py-0! w-[170px]!" value={item.project_id || 0}
                  onchange={e => media.move(item, Number(e.currentTarget.value))}>
            {#each places as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
          </select>
        </label>
      </div>
    </aside>
  {/if}
</div>
