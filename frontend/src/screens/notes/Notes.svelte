<script lang="ts">
  import NotesList from './NotesList.svelte';
  import NoteView from './NoteView.svelte';
  import NoteMenus from './NoteMenus.svelte';
</script>

<div class="flex-1 min-h-0 flex">
  <NotesList />
  <NoteView />
</div>
<NoteMenus />
