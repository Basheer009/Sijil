<!--
  Give a todo to Claude (4.0): the words that will be sent, whole and
  editable, what it may do, and the model. Nothing runs before Give.
-->
<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import { ApiError, GET, POST } from '$lib/api';
  import { app } from '$lib/app.svelte';
  import { dirOf, modelName } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { head as firstLine, todos, type Todo } from './store.svelte';
  import type { GivePlan } from './runs';

  let { todo }: { todo: Todo } = $props();

  let plan = $state<GivePlan | null>(null);
  let models = $state<{ model: string; label: string }[]>([]);
  let own = $state('');
  let text = $state('');
  let mode = $state<'look' | 'change'>('look');
  let model = $state('');
  let busy = $state(false);
  let problem = $state('');
  let untrusted = $state(false);
  /** Where it is worked on: its own project, or the one chosen here. */
  let place = $state(untrack(() => todo.project_id || 0));

  let loading = $state(false);

  onMount(load);
  async function load() {
    // One project after another: only the last one's reply counts.
    const asked = place;
    loading = true;
    problem = '';
    untrusted = false;
    try {
      const [p, launch] = await Promise.all([
        GET<GivePlan>(`/api/todos/${todo.id}/give?project_id=${place}`), GET(`/api/claude/launch?project_id=${place}`)]);
      if (asked !== place) return;
      plan = p;
      if (p.cannot_change && mode === 'change') choose('look');
      // Another place chosen: what was written in the words stays.
      if (!text.trim()) text = p.words[mode];
      own = launch.default?.label || launch.configured?.label || '';
      const seen = (launch.models || []) as { model: string; label: string }[];
      // The families too, so a cheaper one is a choice where only Opus was used.
      const families = ['opus', 'sonnet', 'haiku'].map(m => ({ model: m, label: modelName(m) || m }));
      models = [...seen, ...families.filter(f => !seen.some(s => s.label.toLowerCase().startsWith(f.model)))];
    } catch (error) {
      if (asked !== place) return;
      problem = (error as Error).message;
      if (plan) plan = { ...plan, cannot: problem };
    } finally { if (asked === place) loading = false; }
  }

  /** The first lines say what it may do: they follow the choice, and what
   *  the user wrote under them stays. */
  function choose(next: 'look' | 'change') {
    if (!plan || next === mode) return;
    const intro = (m: 'look' | 'change') => plan!.words[m].split('\n\n---\n\n')[0];
    text = text.replace(intro(mode), intro(next));
    mode = next;
  }

  async function give() {
    if (busy || !text.trim()) return;
    busy = true;
    problem = '';
    untrusted = false;
    try {
      todos.replace(await POST<Todo>(`/api/todos/${todo.id}/give`, { text, mode, model, project_id: place }));
      app.closeSheet('todo-give');
      app.say('Claude is working on it. The answer comes under the todo.', 'sage');
      app.refreshLive();
    } catch (error) {
      problem = (error as Error).message;
      untrusted = error instanceof ApiError && error.status === 409;
    } finally { busy = false; }
  }
</script>

<Sheet width={640}>
  {#snippet head()}
    <Icon name="claude" size={17} class="text-accent shrink-0" />
    <div class="flex-1 min-w-0">
      <h2 class="font-display text-[17px] font-bold">Give to Claude</h2>
      <p class="text-[12px] text-ink-3 truncate" dir={dirOf(firstLine(todo))}>{firstLine(todo)}</p>
    </div>
  {/snippet}
  <div class="px-7 py-5 flex flex-col gap-4">
    {#if plan?.places.length}
      <div>
        <label class="label" for="give-place">The project Claude works in</label>
        <select id="give-place" class="field text-[13px]!" bind:value={place} onchange={load}>
          {#if !plan.places.some(p => p.id === place)}<option value={place} disabled>Choose a project…</option>{/if}
          {#each plan.places as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
        </select>
        <p class="text-[12px] text-ink-3 mt-2">The todo stays where it is.</p>
      </div>
    {/if}
    {#if plan?.cannot && !plan.places.length}
      <div class="notice"><Icon name="info" size={15} class="text-tone-amber mt-px" /><p>{plan.cannot}</p></div>
    {:else if plan && !plan.cannot}
      <div>
        <label class="label" for="give-words">What Claude is told</label>
        <textarea id="give-words" class="field text-[13px]! leading-[1.55]! resize-y" rows="9" dir="auto" bind:value={text}></textarea>
      </div>
      <div>
        <div class="label">What it may do</div>
        <div class="grid grid-cols-2 gap-2.5" role="radiogroup" aria-label="What it may do">
          <button class="give-mode" class:is-on={mode === 'look'} role="radio" aria-checked={mode === 'look'} onclick={() => choose('look')}>
            <b>Look only</b><span>It reads the project's files and answers. It cannot change anything or run commands.</span>
          </button>
          <button class="give-mode" class:is-on={mode === 'change'} role="radio" aria-checked={mode === 'change'} disabled={!!plan.cannot_change} onclick={() => choose('change')}>
            <b>Change files in a copy</b>
            <span>{plan.cannot_change || 'It works in a git worktree and asks you before it runs a command. Your own files stay as they are.'}</span>
          </button>
        </div>
        {#if mode === 'change' && plan.uncommitted}
          <p class="text-[12px] text-ink-3 mt-2">The copy is of the last commit. {plan.uncommitted === 1 ? 'The file' : `The ${plan.uncommitted} files`} you have not committed {plan.uncommitted === 1 ? 'is' : 'are'} not in it.</p>
        {/if}
      </div>
      <div class="flex items-center gap-3">
        <label class="text-[12.5px] text-ink-3 shrink-0" for="give-model">Model</label>
        <select id="give-model" class="field w-auto! py-1.5! text-[13px]!" bind:value={model}>
          <option value="">The project's own{own ? ` (${own})` : ''}</option>
          {#each models as m (m.model)}<option value={m.model}>{m.label}</option>{/each}
        </select>
      </div>
    {:else if !plan && !problem}
      <div class="py-8 grid place-items-center"><span class="spinner"></span></div>
    {/if}
    {#if problem}
      <div class="notice">
        <Icon name="important" size={15} class="text-tone-rose mt-px" />
        <div>
          <p>{problem}</p>
          {#if untrusted}<button class="btn btn-sm mt-2" onclick={() => app.openClaude({ pid: place })}><Icon name="claude" size={12} />Open Claude there</button>{/if}
        </div>
      </div>
    {/if}
  </div>
  {#if plan && !plan.cannot}
    <div class="px-6 py-3 border-t border-line flex items-center gap-3">
      <span class="text-[11.5px] text-ink-4 flex-1 leading-snug">It runs in the background in <span dir="ltr">{plan.folder}</span>, as your own Claude Code, also while Sijil is closed.</span>
      <button class="btn btn-accent" disabled={busy || loading || !text.trim()} onclick={give}>{#if busy}<span class="spinner spinner-sm"></span>{/if}Give</button>
    </div>
  {/if}
</Sheet>

<style>
  .give-mode {
    display: flex; flex-direction: column; gap: 3px; text-align: start; padding: 10px 13px; border-radius: 11px;
    background: rgb(var(--surface-2)); border: 1px solid rgb(var(--line)); transition: border-color .12s, background-color .12s;
  }
  .give-mode b { font-size: 13px; font-weight: 600; color: rgb(var(--text-1)); }
  .give-mode span { font-size: 12px; line-height: 1.5; color: rgb(var(--text-3)); }
  .give-mode:hover:not(:disabled) { border-color: rgb(var(--accent) / .5); }
  .give-mode.is-on { border-color: rgb(var(--accent)); background: rgb(var(--accent) / .08); }
  .give-mode:disabled { cursor: default; }
  .give-mode:disabled b { color: rgb(var(--text-4)); }
</style>
