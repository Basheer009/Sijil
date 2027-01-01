<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { tabs, views, sheets, slots } from '$lib/registry';
  import { isTyping, inEditorEl } from '$lib/dom';
  import { pastedImage } from '$lib/text';
  import Rail from './shell/Rail.svelte';
  import Header from './shell/Header.svelte';
  import Toast from './ui/Toast.svelte';
  import Icon from './ui/Icon.svelte';
  import RightClickMenus from './shell/RightClickMenus.svelte';
  import { rightClick } from './shell/rightclick.svelte';
  import { onKey } from './shell/keys';

  const viewDef = $derived(app.view === 'place' ? null : views.get(app.view));
  const sheetDef = $derived(app.sheet ? sheets.get(app.sheet.kind) : null);
  const overlays = $derived(slots.get('overlay') || []);
  // Every tab stays mounted once it has been shown: an editor keeps its
  // state, a scrolled feed its place. Hidden ones are display:none.
  let shown = $state<Record<string, boolean>>({});
  $effect(() => { if (app.view === 'place' && app.tab && !shown[app.tab]) shown = { ...shown, [app.tab]: true }; });

  /* A paste with nothing focused: a screenshot goes to this place's Media,
   * text to the capture sheet. */
  function onPaste(e: ClipboardEvent) {
    if (isTyping(e) || inEditorEl(e) || app.anyModal) return;
    const image = pastedImage(e);
    if (image && !e.clipboardData?.getData('text/plain')?.trim()) {
      e.preventDefault();
      app.act('uploadImages', [image], { reveal: true });
      return;
    }
    const text = e.clipboardData?.getData('text/plain');
    if (!text || !text.trim()) return;
    e.preventDefault();
    app.openSheet('capture', { text });
  }

  /* A file dropped where nothing takes it would navigate WebView2 to it. An
   * image goes to this place's Media instead, like a paste; anything else is
   * refused quietly. A handler that takes files must preventDefault. */
  function onDragOver(e: DragEvent) {
    if ([...(e.dataTransfer?.types || [])].includes('Files')) e.preventDefault();
  }
  function onDrop(e: DragEvent) {
    if (e.defaultPrevented || !e.dataTransfer?.files?.length) return;
    e.preventDefault();
    const images = [...e.dataTransfer.files].filter(f => /^image\//.test(f.type));
    if (images.length && !app.anyModal) app.act('uploadImages', images, { reveal: true });
  }
</script>

<svelte:window onkeydown={onKey} onpaste={onPaste} oncontextmenu={e => rightClick.onContextMenu(e)}
               ondragover={onDragOver} ondrop={onDrop} onfocus={() => app.syncFromOtherWindows()} />

{#if app.updating.stage === 'closing'}
  <!-- The last thing this Sijil shows before the next one opens (3.21). -->
  <div class="splash" role="alert">
    <div class="splash-card">
      <img src="/app/icon.png" alt="" class="splash-mark" draggable="false">
      <div class="splash-name">Sijil {app.update.version}</div>
      <div class="splash-status">Closing, to open again as the new version</div>
      <div class="splash-detail">It takes a few seconds. Your notebook is copied first.</div>
    </div>
  </div>
{/if}
<div class="h-screen flex">
  <Rail />

  <main class="flex-1 min-w-0 flex flex-col min-h-0 relative">
    {#if app.away}
      <!-- The main window, on a place that has since got a window of its own:
           that window has it now, so this one steps aside rather than show a
           second copy that could be edited at the same time. -->
      <div class="away-cover">
        <div class="empty">
          <div class="badge"><Icon name="newWindow" size={24} /></div>
          <div class="text-[15px] font-semibold text-ink-1">{app.placeName(app.pid)} is open in its own window</div>
          <div class="text-[12.5px] max-w-sm leading-relaxed">Work on it there. Anything you open here that belongs to it opens in that window too.</div>
          <div class="flex items-center gap-2 mt-2">
            <button class="btn btn-accent" onclick={() => app.openWindow(app.pid)}><Icon name="window" size={14} /> Switch to its window</button>
            <button class="btn" onclick={() => app.bringBack(app.pid)} title="Close that window and work on it here">Bring it back here</button>
          </div>
        </div>
      </div>
    {/if}

    {#if !viewDef?.bare}
      <Header />
    {/if}

    {#each [...tabs.values()] as t (t.key)}
      {#if shown[t.key]}
        <section class="flex-1 min-h-0 flex-col" class:flex={app.view === 'place' && app.tab === t.key}
                 class:hidden={!(app.view === 'place' && app.tab === t.key)}>
          <t.component />
        </section>
      {/if}
    {/each}
    {#if viewDef}
      <section class="flex-1 min-h-0 flex flex-col">
        <viewDef.component />
      </section>
    {/if}
  </main>
</div>

{#if sheetDef}
  <sheetDef.component {...app.sheet?.props} />
{/if}

{#each overlays as Overlay}
  <Overlay />
{/each}

<RightClickMenus />
<Toast />
