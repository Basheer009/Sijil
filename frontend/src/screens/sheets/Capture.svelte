<!--
  Keep what you pasted: a paste with nothing focused lands here, to become a
  note or a todo in whichever place. Ctrl+Enter saves from the text; with the
  pasted text already in, Save has the focus and Enter is enough.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { POST } from '$lib/api';
  import { dirOf, fmtNum } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';

  let { text: given = '', to: givenTo = '' }: { text?: string; to?: 'note' | 'todo' | '' } = $props();

  // The props seed the sheet once; from then on the text is the user's.
  // svelte-ignore state_referenced_locally
  let text = $state(given);
  // svelte-ignore state_referenced_locally
  let to = $state<'note' | 'todo'>(givenTo || (app.setting('paste_target') === 'todo' ? 'todo' : 'note'));
  // The Library belongs to no place: a paste there goes to General.
  let pid = $state(app.view === 'library' ? 0 : app.pid);
  let busy = $state(false);

  let box: HTMLTextAreaElement;
  let save: HTMLButtonElement;
  $effect(() => { requestAnimationFrame(() => (given ? save : box)?.focus()); });

  async function keep() {
    if (!text.trim() || busy) return;
    busy = true;
    try {
      const result = await POST('/api/capture', { to, text, project_id: pid });
      app.closeSheet('capture');
      await app.refreshCounts();
      const where = to === 'todo' ? 'a todo' : 'a note';
      // Open what was just saved, wherever it went - only reloading the tab
      // left the new one somewhere down a list. A place with a window of its
      // own keeps it there, and says so.
      if (app.elsewhere(pid)) {
        app.say(`Saved to ${where} in ${app.placeName(pid)}.`, 'sage', () => app.openItem(result.kind, result.item), 'Open');
      } else {
        await app.openItem(result.kind, result.item);
        // A pasted note is there to be written in: the cursor goes in it.
        if (result.kind === 'note' && app.has('focusNoteEditor')) app.act('focusNoteEditor');
        app.say(`Saved to ${where}.`, 'sage');
      }
    } catch (error) { app.fail(error); } finally { busy = false; }
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); keep(); }
  }
</script>

<Sheet width={640}>
  <div class="p-5" role="presentation" onkeydown={onKey}>
    <div class="flex items-center gap-2 mb-3">
      <Icon name="paste" size={17} class="text-accent" />
      <h2 class="text-[15px] font-semibold flex-1">Keep what you pasted</h2>
      <span class="text-[11.5px] text-ink-4">{fmtNum(text.length)} chars</span>
    </div>
    <textarea bind:this={box} bind:value={text} class="field mono text-[12px]! leading-[1.55]! h-[34vh] resize-none! thin-scroll"
              dir={dirOf(text)} spellcheck="false"></textarea>
    <div class="flex items-center gap-3 mt-4">
      <div class="seg">
        <button class:is-on={to === 'note'} onclick={() => (to = 'note')}><Icon name="note" size={13} />Note</button>
        <button class:is-on={to === 'todo'} onclick={() => (to = 'todo')}><Icon name="todo" size={13} />Todo</button>
      </div>
      <span class="text-[12px] text-ink-4">in</span>
      <select class="field w-auto! min-h-[31px]! h-[31px]! text-[12px]! py-0! max-w-[200px]" bind:value={pid}>
        <option value={0}>General</option>
        {#each app.projects as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
      </select>
      <span class="flex-1"></span>
      <button class="btn btn-ghost" onclick={() => app.closeSheet('capture')}>Cancel</button>
      <button bind:this={save} class="btn btn-accent" onclick={keep} disabled={busy || !text.trim()}
              title="Save  (Ctrl+Enter)">
        Save <kbd class="bg-transparent! border-accent-on/30! text-accent-on/80!">↵</kbd>
      </button>
    </div>
  </div>
</Sheet>
