<!--
  When to be reminded of a todo (3.18, the user's todo 50): a few usual
  times, or a day and time of your own. The reminder is a notification when
  it comes, and the todo stands on Home under Needs you until it is done or
  the reminder is cleared.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { dirOf } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { head, remindLabel, todos, type Todo } from './store.svelte';

  let { todo }: { todo: Todo } = $props();

  const at = (d: Date) => Math.floor(d.getTime() / 1000);
  function day(plus: number, hour: number) {
    const d = new Date();
    d.setDate(d.getDate() + plus);
    d.setHours(hour, 0, 0, 0);
    return d;
  }
  function nextMonday() {
    const d = day(1, 9);
    while (d.getDay() !== 1) d.setDate(d.getDate() + 1);
    return d;
  }

  const now = new Date();
  const choices = [
    { label: 'In an hour', when: at(new Date(now.getTime() + 3_600_000)) },
    ...(now.getHours() < 17 ? [{ label: 'This evening', when: at(day(0, 18)) }] : []),
    { label: 'Tomorrow morning', when: at(day(1, 9)) },
    { label: 'Next Monday', when: at(nextMonday()) },
  ];

  // The <input type="datetime-local"> speaks local time without a zone.
  const two = (n: number) => String(n).padStart(2, '0');
  const local = (d: Date) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
  // svelte-ignore state_referenced_locally
  let own = $state(local(todo.remind_at ? new Date(todo.remind_at * 1000) : day(1, 9)));

  async function pick(when: number) {
    await todos.remind(todo, when);
    app.closeSheet('todo-remind');
  }

  function pickOwn() {
    const d = new Date(own);
    if (Number.isNaN(d.getTime())) { app.say('That is not a day and time.', 'rose'); return; }
    pick(at(d));
  }
</script>

<Sheet width={420}>
  <div class="p-6">
    <h2 class="font-display text-[17px] font-bold mb-1 flex items-center gap-2"><Icon name="alarm" size={17} class="text-accent" />Remind me</h2>
    <p class="text-[12.5px] text-ink-3 mb-4 truncate" dir={dirOf(head(todo))}>{head(todo)}</p>
    {#if todo.remind_at}
      <div class="notice mb-4 flex items-center gap-2 text-[12.5px]">
        <span class="flex-1">{remindLabel(todo.remind_at)}</span>
        <button class="btn btn-sm" onclick={() => pick(0)}>Clear it</button>
      </div>
    {/if}
    <div class="flex flex-col gap-1.5">
      {#each choices as c (c.label)}
        <button class="remind-choice" onclick={() => pick(c.when)}>
          <span>{c.label}</span><span class="text-ink-4">{remindLabel(c.when)}</span>
        </button>
      {/each}
    </div>
    <label class="label mt-5" for="remind-own">Another time</label>
    <div class="flex items-center gap-2">
      <input id="remind-own" type="datetime-local" class="field" bind:value={own}
             onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); pickOwn(); } }}>
      <button class="btn btn-accent" onclick={pickOwn}>Set</button>
    </div>
    <p class="text-[11.5px] text-ink-4 mt-4 leading-relaxed">
      {app.settings.notify ? 'A notification tells you when it comes, if Sijil is running.' : 'Notifications are off (Settings › General), so it will only show on Home.'}
      Until it is done, it waits on Home under Needs you.
    </p>
  </div>
</Sheet>

<style>
  .remind-choice {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    width: 100%; padding: 8px 11px; border-radius: 9px; font-size: 13px; text-align: start;
    color: rgb(var(--text-1)); background: rgb(var(--surface-2)); border: 1px solid rgb(var(--line));
    transition: border-color .12s, background-color .12s;
  }
  .remind-choice:hover { border-color: rgb(var(--accent) / .6); background: rgb(var(--surface-3)); }
  .remind-choice span:last-child { font-size: 12px; }
</style>
