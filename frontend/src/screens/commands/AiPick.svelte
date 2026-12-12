<!--
  Ask AI to pick from the suggested commands (3.5): the user says what they
  want - "only the build commands, into Build", "the ones that talk to the
  server" - and AI ticks those, each with why, and names a group when the
  request asks for one. Nothing is added until Add: the ticks and the group
  are the user's to change first.
-->
<script lang="ts">
  import { POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import { plural } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { commands, SHELL_LABEL, type Suggestion } from './store.svelte';

  const PRESETS = [
    'Only the commands that build the project, into Build',
    'Only the ones that run tests, into Tests',
    'Only the commands that talk to the server, into Server',
    'The few I will run most often',
  ];

  let request = $state('');
  let asking = $state(false);
  let adding = $state(false);
  let asked = $state(false);
  /** The suggestions as sent - their keys are S1, S2… so a model never has
   *  to repeat a long key back. */
  const sent = $derived(commands.suggestions.map((s, i) => ({ s, key: `S${i + 1}` })));
  let why = $state<Record<string, string>>({});
  let ticked = $state<Record<string, boolean>>({});
  let group = $state('');

  const picked = $derived(sent.filter(x => ticked[x.key]));
  const shown = $derived(asked ? sent.filter(x => x.key in why) : []);

  async function ask() {
    if (!request.trim() || asking) return;
    asking = true;
    try {
      const res = await POST('/api/ai/commands', {
        request: request.trim(), project_id: app.pid,
        groups: commands.groups.map(g => g.name),
        items: sent.map(({ s, key }) => ({ key, title: s.title, body: s.body, description: s.description })),
      });
      why = Object.fromEntries(res.picks.map((p: { key: string; why: string }) => [p.key, p.why]));
      ticked = Object.fromEntries(res.picks.map((p: { key: string }) => [p.key, true]));
      group = res.group || '';
      asked = true;
    } catch (error) { app.fail(error); }
    finally { asking = false; }
  }

  async function add() {
    if (!picked.length || adding) return;
    adding = true;
    const n = await commands.addSuggestions(picked.map(x => x.s as Suggestion), group);
    adding = false;
    if (n) app.closeSheet('commands-ai');
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey && (e.target as HTMLElement).tagName === 'TEXTAREA') { e.preventDefault(); ask(); }
  }
</script>

<Sheet title="Pick from the suggestions" width={680} onclose={() => app.closeSheet('commands-ai')}>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="px-6 py-5 flex flex-col gap-4 min-h-0 overflow-y-auto thin-scroll" onkeydown={onKey}>
    <div>
      <label class="label" for="ai-pick-req">What should AI pick from the {plural(sent.length, 'suggestion')}?</label>
      <textarea id="ai-pick-req" class="field" rows="2" bind:value={request} use:autofocus
                placeholder="Only the ones related to the build, into a group called Build"></textarea>
      <div class="flex flex-wrap gap-1.5 mt-2">
        {#each PRESETS as p (p)}
          <button class="chip chip-quiet" onclick={() => { request = p; ask(); }}>{p}</button>
        {/each}
      </div>
    </div>

    {#if asking}
      <div class="text-[12.5px] text-ink-3 flex items-center gap-2"><span class="spinner"></span>Reading {plural(sent.length, 'command')}…</div>
    {:else if asked}
      {#if shown.length}
        <div class="flex flex-col gap-1.5">
          {#each shown as x (x.key)}
            <label class="suggest-row cursor-pointer items-start!">
              <input type="checkbox" class="mt-1" bind:checked={ticked[x.key]}>
              <div class="flex-1 min-w-0">
                <div class="flex items-center gap-2">
                  <span class="list-title truncate">{x.s.title}</span>
                  <span class="chip chip-quiet shrink-0">{x.s.kind === 'file' ? 'File' : SHELL_LABEL[x.s.shell]}</span>
                </div>
                <div class="cmd-line mono mt-1" dir="ltr">{x.s.body}</div>
                {#if why[x.key]}<div class="list-meta mt-1">{why[x.key]}</div>{/if}
              </div>
            </label>
          {/each}
        </div>
      {:else}
        <div class="text-[12.5px] text-ink-3">AI found none of the suggestions fit that. Try other words.</div>
      {/if}
    {/if}
  </div>

  <div class="px-6 py-4 border-t border-line flex items-center gap-2 shrink-0">
    {#if asked && shown.length}
      <label class="text-[12px] text-ink-3 flex items-center gap-2" for="ai-pick-group">Into
        <input id="ai-pick-group" class="field w-[200px]! h-[30px]! min-h-[30px]! text-[12.5px]!" list="ai-pick-groups"
               bind:value={group} placeholder="No group">
        <datalist id="ai-pick-groups">{#each commands.groups as g (g.id)}<option value={g.name}></option>{/each}</datalist>
      </label>
    {/if}
    <span class="flex-1"></span>
    <button class="btn" onclick={() => app.closeSheet('commands-ai')}>Cancel</button>
    {#if asked && shown.length}
      <button class="btn btn-accent" disabled={!picked.length || adding} onclick={add}>
        Add {plural(picked.length, 'command')}
      </button>
    {:else}
      <button class="btn btn-accent" disabled={!request.trim() || asking} onclick={ask}>
        <Icon name="sparkle" size={13} />Ask
      </button>
    {/if}
  </div>
</Sheet>
