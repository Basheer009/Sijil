<script lang="ts">
  import Menu from '../ui/Menu.svelte';
  import Icon from '../ui/Icon.svelte';
  import { rightClick, EDIT_ICONS } from './rightclick.svelte';
  import { app } from '$lib/app.svelte';

  const point = (x: number, y: number) => ({ left: x, right: x, top: y, bottom: y });
  const viewerOpen = $derived(app.sheet?.kind === 'viewer');
</script>

<!-- Sijil's own menu on a picture -->
{#if rightClick.img}
  {@const m = rightClick.img}
  <Menu anchor={point(m.x, m.y)} width={210} onclose={() => (rightClick.img = null)}>
    <button class="menu-item" onclick={() => rightClick.runImg('copy')}><Icon name="copy" size={14} />Copy image</button>
    <button class="menu-item" onclick={() => rightClick.runImg('path')}><Icon name="file" size={14} />Copy path</button>
    <div class="menu-sep"></div>
    {#if m.id && !viewerOpen}
      <button class="menu-item" onclick={() => rightClick.runImg('view')}><Icon name="eye" size={14} />Look at it</button>
    {/if}
    {#if m.id}
      <button class="menu-item" onclick={() => rightClick.runImg('open')}><Icon name="external" size={14} />Open</button>
    {/if}
    <button class="menu-item" onclick={() => rightClick.runImg('reveal')}><Icon name="folderOpen" size={14} />Show in Explorer</button>
  </Menu>
{/if}

<!-- WebView2's right-click menu - spelling, cut, copy, paste - in Sijil's look.
     Pressed on mousedown with the default prevented: focus and the selection
     stay where they were, or Paste would land in the menu. -->
{#if rightClick.edit}
  <Menu anchor={point(rightClick.edit.x, rightClick.edit.y)} width={240} onclose={() => rightClick.pickEdit(null)}>
    {#each rightClick.edit.items as item, i (i)}
      {#if item.kind === 'sep'}
        <div class="menu-sep"></div>
      {:else}
        <button class="menu-item" class:font-semibold={item.name === 'spellcheck'} class:text-ink-1={item.name === 'spellcheck'}
                disabled={!item.enabled} onmousedown={e => e.preventDefault()} onclick={() => rightClick.pickEdit(item)}>
          <Icon name={EDIT_ICONS[item.name] || ''} size={14} class="w-[14px]" />
          <span class="truncate">{item.label}</span>
          <span class="ms-auto ps-3 text-[11px] text-ink-4">{item.keys || ''}</span>
        </button>
      {/if}
    {/each}
  </Menu>
{/if}
