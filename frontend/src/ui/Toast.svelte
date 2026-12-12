<!-- The toast: opaque, like every surface that can float over content. -->
<script lang="ts">
  import { fade } from 'svelte/transition';
  import { app } from '$lib/app.svelte';
</script>

{#if app.toast.text}
  <div transition:fade={{ duration: 140 }} role="status"
       class="fixed bottom-6 right-6 z-[80] toast pl-4 pr-2 py-2 flex items-center gap-3 max-w-[520px]">
    <span class="w-2 h-2 rounded-full shrink-0" style="background: rgb(var(--c-{app.toast.tone}))"></span>
    <span class="text-[12.5px] text-ink-1">{app.toast.text}</span>
    {#if app.toast.action}
      <button class="btn btn-sm" onclick={() => app.runToastAction()}>{app.toast.action}</button>
    {/if}
  </div>
{/if}
