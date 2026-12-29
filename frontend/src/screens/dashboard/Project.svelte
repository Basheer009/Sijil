<!-- A project's first tab: its activity, or the tokens it used (3.20). -->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import Tokens from '../tokens/Tokens.svelte';
  import { tokens } from '../tokens/store.svelte';
  import DashboardView from './DashboardView.svelte';
  import { dashboard } from './store.svelte';

  function show(use: boolean) {
    tokens.inProject = use;
    return use ? tokens.show(app.pid || 0) : dashboard.show(app.pid || 0);
  }
</script>

{#snippet head()}
  <div class="seg">
    <button class:is-on={!tokens.inProject} aria-pressed={!tokens.inProject} onclick={() => show(false)}>Activity</button>
    <button class:is-on={tokens.inProject} aria-pressed={tokens.inProject} onclick={() => show(true)}
            title="How much of Claude this project used, and what every session loads">Tokens</button>
  </div>
{/snippet}

{#if tokens.inProject}
  <Tokens {head} />
{:else}
  <DashboardView {head} />
{/if}
