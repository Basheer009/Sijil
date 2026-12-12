<!--
  A floating menu, placed against an anchor (a button's box, or the point of
  a right-click) once it has drawn, and kept inside the window. It lives on
  <body>, so nothing it sits inside can clip it. A mousedown anywhere outside
  closes it; so does Esc (the shell's key handler). It sits over a sheet's
  scrim (60) and under the toast (80).

  The usual way in is the shell's one menu:
    {#if app.menu?.id === 'note'}<Menu anchor={app.menu.anchor}>…</Menu>{/if}
  `onclose` defaults to closing that one.
-->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import type { Anchor } from '$lib/types';
  import { fitMenu, portal } from '$lib/dom';
  import { app } from '$lib/app.svelte';

  let { anchor, onclose = () => app.closeMenu(), width = 230, children, class: cls = '' }: {
    anchor: Anchor; onclose?: () => void; width?: number; children: Snippet; class?: string;
  } = $props();

  let el: HTMLDivElement;

  $effect(() => {
    // Re-placed whenever the anchor moves (the same menu opened elsewhere).
    void anchor.left; void anchor.top;
    requestAnimationFrame(() => el && fitMenu(el, anchor));
  });

  function outside(event: MouseEvent) {
    if (!el || el.contains(event.target as Node)) return;
    // The button that opened it toggles it itself.
    if ((event.target as HTMLElement)?.closest?.('[data-menu]')) return;
    onclose();
  }
</script>

<svelte:window onmousedown={outside} onresize={() => fitMenu(el, anchor)} />

<div bind:this={el} use:portal class="menu fixed! z-[75] {cls}" style="visibility:hidden; width:{width}px"
     role="menu" tabindex="-1" oncontextmenu={e => e.preventDefault()}>
  {@render children()}
</div>
