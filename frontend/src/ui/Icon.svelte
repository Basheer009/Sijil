<script lang="ts">
  import { icon } from '$lib/icons';

  let { name, size = 16, stroke = 1.8, class: cls = '' }: {
    name: string; size?: number; stroke?: number; class?: string;
  } = $props();
</script>

<span class="ico {cls}">{@html icon(name, size, stroke)}</span>
