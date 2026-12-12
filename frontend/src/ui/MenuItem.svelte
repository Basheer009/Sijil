<!--
  One row of a menu. Closes the shell's menu once it has run, unless `keep`
  (a toggle the user may flip twice, like Word wrap).
-->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from './Icon.svelte';
  import { app } from '$lib/app.svelte';

  let { icon = '', label = '', keys = '', danger = false, checked = undefined, disabled = false,
    keep = false, title = '', onclick, children }: {
    icon?: string; label?: string; keys?: string; danger?: boolean; checked?: boolean;
    disabled?: boolean; keep?: boolean; title?: string; onclick: () => unknown; children?: Snippet;
  } = $props();

  /** Run first, then close: an item's handler usually reads the menu's own
   *  `app.menu.item` (through an `{@const}`), which is gone once the menu
   *  is. A handler that opened another menu or a sheet keeps it. */
  function run() {
    const before = app.menu;
    onclick();
    if (!keep && app.menu === before) app.closeMenu();
  }
</script>

<button class="menu-item" class:danger {disabled} {title} role="menuitem" onclick={run}>
  {#if checked !== undefined}
    <Icon name={checked ? 'check' : ''} size={14} stroke={2.4} class="w-[14px]" />
  {:else}
    <Icon name={icon} size={14} class="w-[14px]" />
  {/if}
  {#if children}{@render children()}{:else}<span class="truncate">{label}</span>{/if}
  {#if keys}<span class="menu-key">{keys}</span>{/if}
</button>
