<!--
  A response opened whole, read-only: from a link, a search, the Dashboard,
  a note's "came from", or a card's Open. Its prompt folds when it is more
  than a glance; the foot lists what was made from it.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { icon } from '$lib/icons';
  import { renderBody } from '$lib/render';
  import { dirOf, fmtFull } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import { history, modelName } from './store.svelte';
  import Steps from './Steps.svelte';

  let promptOpen = $state(false);
  const r = $derived(history.peek);
  /** The prompt folds when it is more than a glance. */
  const promptLong = $derived.by(() => {
    const text = r?.prompt || '';
    return text.length > 600 || text.split('\n').length > 8;
  });
  // Another response opened over this one starts with its prompt folded.
  const id = $derived(r?.id);
  $effect(() => { void id; promptOpen = false; });
  // Closed by Esc or the scrim as much as by its own button.
  $effect(() => () => { history.peek = null; });

  function close() { history.peek = null; app.closeSheet('peek'); }

  /** From the "copied to" list, to the thing that was made. */
  function openCopy(c: { kind: string; id: number }) {
    const item = { id: c.id, project_id: r?.project_id || 0 };
    close();
    app.openItem(c.kind, item);
  }

  function showSession() {
    const sid = r!.session_id!;
    const pid = r!.project_id;
    close();
    if (app.pid !== pid) app.go(pid, 'responses').then(() => history.showSession(sid));
    else history.showSession(sid);
  }

  function goToProject() {
    const pid = r!.project_id;
    close();
    app.go(pid, 'responses');
  }
</script>

{#if r}
  <Sheet width={860} onclose={close}>
    <div class="px-6 pt-4 pb-3 border-b border-line shrink-0">
      <div class="flex items-center gap-2 text-[12px] text-ink-3">
        <span class="dot" style="--c: var(--c-{r.project_color})"></span>
        <span>{r.project_name}</span><span>·</span>
        <span>{fmtFull(r.occurred_at)}</span>
        {#if r.model}<span>·</span><span title={r.model}>{modelName(r.model)}</span>{/if}
        {#if r.session_id}
          <span>·</span>
          <button class="hover:text-ink-1 hover:underline underline-offset-2 truncate max-w-[280px]" onclick={showSession}
                  title="Show this session's turns, in order">{r.session || 'Its session'}</button>
        {/if}
        <span class="flex-1"></span>
        <button class="icon-btn" title="Close  (Esc)" onclick={close}><span class="ico">{@html icon('x', 16)}</span></button>
      </div>
    </div>
    <!-- One scroll for all of it: a prompt can be 20,000 characters, and in
         the header it left the answer a sliver. -->
    <div class="flex-1 min-h-0 overflow-y-auto thin-scroll px-6 py-5" data-response-id={r.id} data-pid={r.project_id}>
      {#if r.prompt}
        <div class="peek-prompt" class:is-open={promptOpen}>
          <div class="flex items-center gap-1.5 text-[11.5px] font-semibold text-ink-3 mb-1.5">
            <span class="ico">{@html icon('reply', 11, 2.2)}</span>What you asked
          </div>
          <div class="prose text-[13px]!" dir={dirOf(r.prompt)}>{@html renderBody(r.prompt)}</div>
          {#if promptLong}
            <button class="peek-prompt-more" onclick={() => (promptOpen = !promptOpen)}>
              {promptOpen ? 'Fold the prompt' : 'Show the whole prompt'}
            </button>
          {/if}
        </div>
      {/if}
      {#if r.media?.length}
        <div class="prompt-shots">
          {#each r.media as m (m.id)}
            <button class="shot" onclick={() => app.act('openMedia', m.id, r.media.map(x => x.id))}>
              <img src="/api/media/{m.id}/thumb" alt="" draggable="false">
            </button>
          {/each}
        </div>
      {/if}
      <div class="prose mt-4">{@html renderBody(r.body)}</div>
      {#if history.hasSteps(r)}
        <div class="mt-6 pt-4 border-t border-dashed border-line">
          <div class="flex items-center gap-1.5 text-[11.5px] font-semibold text-ink-3 mb-2">
            <span class="ico">{@html icon('terminal', 12)}</span>What Claude did
          </div>
          <Steps id={r.id} pid={r.project_id} />
        </div>
      {/if}
    </div>
    <div class="px-6 py-3 border-t border-line flex items-center gap-2 flex-wrap shrink-0">
      {#each r.copied_to || [] as c (c.kind + c.id)}
        <button class="link-chip" onclick={() => openCopy(c)} title="Open the {c.kind} made from this">
          <span class="ico">{@html icon(c.kind === 'scratch' ? 'scratch' : c.kind, 12)}</span><span class="truncate">{c.title}</span>
        </button>
      {/each}
      <span class="flex-1"></span>
      <button class="btn btn-sm" onclick={() => app.copyText(r.body)}><span class="ico">{@html icon('copy', 13)}</span>Copy</button>
      <button class="btn btn-sm" onclick={goToProject}><span class="ico">{@html icon('open', 13)}</span>Go to project</button>
    </div>
  </Sheet>
{/if}
