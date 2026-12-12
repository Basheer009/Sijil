<script lang="ts">
  import { fmtNum } from '$lib/format';
  import Toggle from '../settings/Toggle.svelte';
  import Icon from '../../ui/Icon.svelte';
  import Guide from './Guide.svelte';
  import Line from './Line.svelte';
  import { conf } from './store.svelte';

  const v = $derived(conf.view!);
  const STATES = [['on', 'On'], ['name-only', 'Only its name'], ['user-invocable-only', 'Only when you ask'], ['off', 'Off']];
  let open = $state(false);
  const guide = {
    about: 'A skill is ready-made instructions for one kind of job. At the start of a session Claude reads a line about each, so it knows when to use it. That line is what the tokens are.',
    choices: [
      { label: 'On', what: 'Claude uses it by itself when it fits.', good: '', bad: 'Its line takes room in every chat.' },
      { label: 'Only its name', what: 'Claude sees the name, not the line about it.', good: 'Takes almost no room.', bad: 'Claude may not know when to use it.' },
      { label: 'Only when you ask', what: 'Claude does not see it until you type / and its name.', good: 'Takes no room.', bad: 'Never used by itself.' },
      { label: 'Off', what: 'As if it were not there.', good: 'Takes no room.', bad: 'You cannot use it either.' },
    ],
  };
  const FROM: Record<string, string> = { project: 'this project', builtin: 'Claude Code' };
  const sum = (items: { tokens: number }[]) => items.reduce((n, x) => n + x.tokens, 0);
</script>

<div class="label flex items-center gap-2">Skills · about {fmtNum(sum(v.skills))} tokens a session
  <button class="icon-btn icon-btn-sm" aria-expanded={open} title="What do On, Only its name… mean?" onclick={() => (open = !open)}><Icon name="info" size={14} /></button>
</div>
{#if open}<div class="mb-3 -mt-1"><Guide {guide} standard="On" /></div>{/if}
<div class="panel mb-6">
  {#each v.skills as s (s.name)}
    <Line label={s.name} tag={FROM[s.from] || ''} hint={s.about} clamp note={s.locked}>
      {#snippet status()}
        {#if s.tokens}<span>about {fmtNum(s.tokens)} tokens</span>{/if}
        {#if conf.place && s.here}{#if s.tokens}<span>·</span>{/if}<b>This project's own</b><span>·</span><button onclick={() => conf.change('skill', { name: s.name, state: null })}>Use everywhere's</button>{/if}
      {/snippet}
      {#key conf.tick}
        <select class="field w-[160px]! min-h-[30px]! h-[30px]! py-0! text-[12.5px]!" aria-label={s.name} disabled={v.view_only || !!s.locked || conf.busy}
                value={s.state} onchange={e => conf.change('skill', { name: s.name, state: e.currentTarget.value })}>
          {#each STATES as [value, label] (value)}<option {value}>{label}</option>{/each}
        </select>
      {/key}
    </Line>
  {:else}<p class="px-4 py-3 text-[12.5px] text-ink-4">No skills of your own. A plugin's come and go with the plugin.</p>{/each}
</div>

<div class="label">Agents · about {fmtNum(sum(v.agents))} tokens a session</div>
<div class="panel">
  {#each v.agents as a (a.name)}
    <Line label={a.name} tag={FROM[a.from] || ''} hint={a.about} clamp note={a.locked}>
      {#key conf.tick}<Toggle checked={a.on} disabled={v.view_only || conf.busy || (!!a.locked && !a.here)} label={a.name} onchange={on => conf.change('agent', { name: a.name, on })} />{/key}
    </Line>
  {:else}<p class="px-4 py-3 text-[12.5px] text-ink-4">No agents of your own.</p>{/each}
</div>
