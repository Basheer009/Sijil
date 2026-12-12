<!-- Tag a response: comma-separated, with the tags already in use one click away. -->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { autofocus } from '$lib/dom';
  import Sheet from '../../ui/Sheet.svelte';
  import { history, type Response } from './store.svelte';

  let { response }: { response: Response } = $props();
  // Only the starting text comes from the response; after that the box is the user's.
  // svelte-ignore state_referenced_locally
  let text = $state((response.tags || []).join(', '));

  function addTag(name: string) {
    const have = text.split(',').map(t => t.trim()).filter(Boolean);
    if (!have.includes(name)) have.push(name);
    text = have.join(', ');
  }

  function save() {
    const tags = text.split(',').map(t => t.trim()).filter(Boolean);
    app.closeSheet('tagger');
    history.saveTags(response, tags);
  }
</script>

<Sheet width={440} top="20vh">
  <div class="p-5">
    <label class="label" for="tagger-input">Tags</label>
    <input id="tagger-input" class="field" bind:value={text} placeholder="migration, server, keep" use:autofocus={'select'}
           onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); save(); } }}>
    <div class="flex flex-wrap gap-1.5 mt-3">
      {#each app.tags.slice(0, 16) as t (t.id)}
        <button class="chip chip-quiet" onclick={() => addTag(t.name)}>#{t.name}</button>
      {/each}
    </div>
    <div class="flex justify-end gap-2 mt-4">
      <button class="btn btn-ghost" onclick={() => app.closeSheet('tagger')}>Cancel</button>
      <button class="btn btn-accent" onclick={save}>Save</button>
    </div>
  </div>
</Sheet>
