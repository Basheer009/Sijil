<!-- Which actions sit on the note's bar; the rest are in its ⋯ menu. -->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import { TOOLS, DEFAULT_TOOLBAR } from './tools';

  const on = $derived(new Set<string>(app.settings.note_toolbar || DEFAULT_TOOLBAR));

  function toggle(key: string) {
    const next = new Set(on);
    if (next.has(key)) next.delete(key); else next.add(key);
    // Kept in the bar's own order, whatever order they were ticked in.
    app.setSetting('note_toolbar', TOOLS.map(t => t.key).filter(k => next.has(k)));
  }
</script>

<Sheet title="The note's bar" width={460}>
  <div class="px-6 py-4">
    <p class="text-[12.5px] text-ink-3 leading-relaxed mb-3">Tick what sits on the bar. Everything else is still one click away, in its <b>⋯</b> menu.
      The editor's tools show only while a note is being edited.</p>
    <div class="flex flex-col gap-1">
      {#each TOOLS as t (t.key)}
        <label class="flex items-center gap-3 panel px-3 py-2 cursor-pointer">
          <input type="checkbox" checked={on.has(t.key)} onchange={() => toggle(t.key)}>
          <Icon name={t.icon} size={15} class="text-ink-3" />
          <span class="flex-1 text-[13px]">{t.label.replace(/\s+\(.*\)$/, '')}</span>
          {#if t.editOnly}<span class="text-[11px] text-ink-4">while editing</span>{/if}
        </label>
      {/each}
    </div>
    <div class="flex justify-between mt-4">
      <button class="btn btn-ghost" onclick={() => app.setSetting('note_toolbar', DEFAULT_TOOLBAR)}>Back to the usual</button>
      <button class="btn btn-accent" onclick={() => app.closeSheet()}>Done</button>
    </div>
  </div>
</Sheet>
