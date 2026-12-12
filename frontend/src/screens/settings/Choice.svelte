<!--
  One of a few values, side by side - for a setting with two to four choices
  short enough to read at a glance. Values compare as strings, so a numeric
  setting (`collapse_threshold`) works as well as a word.
-->
<script lang="ts">
  import Icon from '../../ui/Icon.svelte';
  import { edit } from './edit.svelte';

  let { key, options, map = (v: any) => v }: {
    key: string;
    options: { value: string | number; label: string; icon?: string }[];
    /** What the stored value counts as - "scratch" was a paste target once. */
    map?: (v: any) => any;
  } = $props();

  const current = $derived(String(map(edit.val(key))));
</script>

<div class="seg" role="radiogroup">
  {#each options as o (o.value)}
    <button class:is-on={current === String(o.value)} role="radio" aria-checked={current === String(o.value)}
            onclick={() => edit.set(key, o.value)}>
      {#if o.icon}<Icon name={o.icon} size={13} />{/if}{o.label}
    </button>
  {/each}
</div>
