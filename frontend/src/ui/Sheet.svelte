<!--
  A modal sheet on a scrim. The scrim is the only translucent surface; the
  sheet itself is opaque. A mousedown on the scrim (not a drag that ends
  there) closes it, and Esc does through the shell.

    <Sheet title="Settings" width={620} onclose={...}>…</Sheet>

  `top` puts it high on the window, the way a palette sits; otherwise it is
  centred. With no `title` there is no head row - the sheet draws its own.
-->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { app } from '$lib/app.svelte';
  import { portal } from '$lib/dom';
  import Icon from './Icon.svelte';

  let { title = '', width = 520, top = '', onclose = () => app.closeSheet(), children, head, class: cls = '', bodyClass = '' }: {
    title?: string; width?: number; top?: string; onclose?: () => void;
    children: Snippet; head?: Snippet; class?: string; bodyClass?: string;
  } = $props();
</script>

<div use:portal class="scrim grid justify-center {top ? 'place-items-start' : 'place-items-center'}"
     style={top ? `padding-top:${top}` : ''} role="presentation"
     onmousedown={e => { if (e.target === e.currentTarget) onclose(); }}>
  <div class="sheet max-w-[94vw] max-h-[86vh] flex flex-col pop {cls}" style="width:{width}px" role="dialog" aria-modal="true" aria-label={title || undefined}>
    {#if title || head}
      <div class="px-6 pt-5 pb-3 flex items-center gap-3 border-b border-line shrink-0">
        {#if head}{@render head()}{:else}<h2 class="font-display text-[17px] font-bold flex-1">{title}</h2>{/if}
        <button class="icon-btn" title="Close  (Esc)" onclick={onclose}><Icon name="x" size={16} /></button>
      </div>
      <div class="flex-1 min-h-0 overflow-y-auto thin-scroll {bodyClass}">
        {@render children()}
      </div>
    {:else}
      {@render children()}
    {/if}
  </div>
</div>
