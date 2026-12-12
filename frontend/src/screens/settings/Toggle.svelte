<!--
  An on/off switch for a setting - `key` reads and writes it through the
  sheet's scope. A row that is not a setting passes `checked` and `onchange`.
-->
<script lang="ts">
  import { edit } from './edit.svelte';

  let { key = '', checked = undefined, onchange = undefined, disabled = false, label = '' }: {
    key?: string; checked?: boolean; onchange?: (on: boolean) => unknown; disabled?: boolean; label?: string;
  } = $props();

  const on = $derived(checked ?? !!edit.val(key));

  function flip() {
    if (onchange) onchange(!on);
    else edit.set(key, !on);
  }
</script>

<button class="switch" class:on role="switch" aria-checked={on} aria-label={label || undefined}
        disabled={!!disabled} onclick={flip}>
  <span class="knob"></span>
</button>

<style>
  .switch {
    position: relative; flex: none;
    width: 36px; height: 20px;
    border-radius: 99px;
    background: rgb(var(--surface-4));
    box-shadow: inset 0 0 0 1px rgb(var(--line-2));
    cursor: pointer;
    transition: background-color .16s, box-shadow .16s;
  }
  .switch:focus-visible { outline: 2px solid rgb(var(--accent) / .6); outline-offset: 2px; }
  .switch.on { background: rgb(var(--accent)); box-shadow: inset 0 0 0 1px rgb(var(--accent)); }
  .switch:disabled { opacity: .4; cursor: not-allowed; }
  .knob {
    position: absolute; top: 3px; left: 3px;
    width: 14px; height: 14px; border-radius: 99px;
    background: rgb(var(--text-2));
    transition: transform .16s cubic-bezier(.2,.9,.3,1.1), background-color .16s;
  }
  :global(html.light) .knob { background: #fff; box-shadow: 0 1px 2px rgb(0 0 0 / .25); }
  .on .knob, :global(html.light) .on .knob { transform: translateX(16px); background: rgb(var(--on-accent)); }
</style>
