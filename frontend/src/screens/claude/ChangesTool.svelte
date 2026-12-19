<!-- What changed, as a tool (3.17): every project's, so the folder the
     sections of Settings showed last is let go first. -->
<script lang="ts">
  import Changes from './Changes.svelte';
  import { conf } from './store.svelte';

  conf.show('');
</script>

{#if !conf.folder}<Changes />{/if}
