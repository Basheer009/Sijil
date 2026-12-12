<script lang="ts">
  import { fmtNum, plural } from '$lib/format';
  import Toggle from '../settings/Toggle.svelte';
  import Line from './Line.svelte';
  import { conf, type View } from './store.svelte';

  const v = $derived(conf.view!);
  const brings = (p: View['plugins'][number]) => [
    p.skills && plural(p.skills, 'skill'), p.agents && plural(p.agents, 'agent'), p.commands && plural(p.commands, 'command'),
    p.servers.length && plural(p.servers.length, 'MCP server'), p.tokens && `about ${fmtNum(p.tokens)} tokens a session`,
  ].filter(Boolean).join(' · ');
</script>

<div class="panel">
  {#each v.plugins as p (p.id)}
    <Line label={p.name} tag={p.version} hint={p.about} clamp note={p.locked}>
      {#snippet status()}
        <span>{brings(p)}</span>
        {#if conf.place && p.here}<span>·</span><b>This project's own</b><span>·</span><button onclick={() => conf.change('plugin', { id: p.id, on: null })}>Use everywhere's</button>{/if}
      {/snippet}
      {#key conf.tick}<Toggle checked={p.on} disabled={v.view_only || !!p.locked || conf.busy} label={p.name} onchange={on => conf.change('plugin', { id: p.id, on })} />{/key}
    </Line>
  {:else}
    <p class="px-4 py-3 text-[12.5px] text-ink-4">No plugins are installed.</p>
  {/each}
</div>
<p class="text-[12px] text-ink-4 mt-3">Install and remove them with /plugin, in Claude Code.</p>
