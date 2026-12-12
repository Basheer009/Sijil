<!--
  Settings, in sections - one per part of the app - with Everywhere / This project on top.

  Everything saves as it changes, as v2's did: there is no Save button to
  forget. Under This project only the settings in `OVERRIDABLE` can change;
  each reads "Same as everywhere" until it is changed, and every other row
  says it is set everywhere. A section with nothing to set says so in one
  line instead of growing settings for the sake of it.
-->
<script lang="ts">
  import { app } from '$lib/app.svelte';
  import { GET, POST } from '$lib/api';
  import { fmtBytes, fmtDate, fmtNum, plural, shortPath } from '$lib/format';
  import Sheet from '../../ui/Sheet.svelte';
  import Icon from '../../ui/Icon.svelte';
  import Row from './Row.svelte';
  import Toggle from './Toggle.svelte';
  import Choice from './Choice.svelte';
  import { edit, sections, type Scope } from './edit.svelte';
  import { tabs as tabRegistry, text } from '$lib/registry';

  let { scope = 'all', section = '' }: { scope?: Scope; section?: string } = $props();

  // Opened from the header's ⋯ on a project, it starts on that project. Read
  // once: switching scope afterwards is the sheet's own business.
  // svelte-ignore state_referenced_locally
  edit.start(scope, section);
  if (app.has('claudeSettingsFresh')) app.act('claudeSettingsFresh');

  const SECTIONS = sections();
  const here = $derived(SECTIONS.find(s => s.key === edit.section) || SECTIONS[0]);
  // Each section starts at its top.
  let main: HTMLElement | undefined = $state();
  $effect(() => { void edit.section; void edit.scope; main?.scrollTo(0, 0); });
  const ownCount = $derived(Object.keys(edit.own).length);
  const color = $derived(app.project?.color || 'tan');

  /* ── General ── */
  // The slider's top end means "fill the window" - stored as 0.
  const WIDTH_MAX = 2000;
  const widthValue = $derived(Number(edit.val('read_width')) || WIDTH_MAX);
  let widthDrag = $state<number | null>(null);

  /* ── Claude sessions (3.8) ── */
  // Minutes between syncs (3.10); 0 is off.
  const AUTO_SYNC = [{ value: 0, label: 'Off' }, { value: 5, label: 'Every 5 minutes' },
    { value: 15, label: 'Every 15 minutes' }, { value: 30, label: 'Every 30 minutes' },
    { value: 60, label: 'Every hour' }, { value: 180, label: 'Every 3 hours' }];
  let claudeInfo = $state<{ installed: boolean } | null>(null);
  $effect(() => {
    if (edit.section === 'sessions' && !claudeInfo) GET('/api/claude/info').then(r => { claudeInfo = r; }).catch(() => {});
  });
  // Sijil as an MCP server for every Claude Code session (3.11).
  let mcp = $state<{ claude: boolean; registered: boolean; current: boolean; program: boolean } | null>(null);
  let mcpBusy = $state(false);
  $effect(() => {
    if (edit.section === 'mcp' && !mcp) GET('/api/mcp/status').then(r => { mcp = r; }).catch(() => {});
  });
  // What each tool may do, with its switch (3.13). Off is a list of names,
  // so a tool added later starts on.
  let mcpTools = $state<{ name: string; title: string; description: string; read_only: boolean }[]>([]);
  $effect(() => {
    if (edit.section === 'mcp' && !mcpTools.length) GET('/api/mcp/tools').then(r => { mcpTools = r.tools; }).catch(e => app.fail(e));
  });
  const toolsOff = $derived((edit.val('mcp_tools_off') || []) as string[]);
  function setTool(name: string, on: boolean) {
    edit.set('mcp_tools_off', on ? toolsOff.filter(x => x !== name) : [...toolsOff, name]);
  }
  async function mcpSwitch(on: boolean) {
    mcpBusy = true;
    try {
      mcp = await POST(on ? '/api/mcp/connect' : '/api/mcp/disconnect', {});
      app.say(on ? 'Connected. Claude Code sessions started from now on can use Sijil.' : 'Disconnected. New Claude Code sessions will not see Sijil.', 'sage');
    } catch (error) { app.fail(error); }
    finally { mcpBusy = false; }
  }
  // The ways to open Claude a project's ⋯ offers besides plain `claude`.
  let launchLine = $state('');
  const launchers = $derived(((edit.val('claude_launchers') || []) as string[]));
  function addLauncher() {
    const line = launchLine.trim().replace(/^claude\s+/i, '');
    launchLine = '';
    if (!line || launchers.includes(line)) return;
    edit.set('claude_launchers', [...launchers, line]);
  }

  /* ── Commands (3.6) ── */
  let hideWord = $state('');
  async function addHidden() {
    const word = hideWord.trim().split(/\s+/).join(' ');
    const have = (app.settings.hidden_commands || []) as string[];
    hideWord = '';
    if (!word || have.some(w => w.toLowerCase() === word.toLowerCase())) return;
    await app.setSetting('hidden_commands', [...have, word]);
  }
  // What can answer on this machine - Claude Code, Ollama and its models -
  // asked once per opening, and again when Ollama's address changes.
  let ai = $state({ available: true, claude: true, ollama: false, ollama_models: [] as string[], asked: false });
  async function askAi() {
    try { ai = { ...(await GET('/api/ai/status')), asked: true }; } catch { /* the rows stand without it */ }
  }
  askAi();
  const aiAvailable = $derived(ai.available);
  const ollamaModels = $derived([...new Set([...ai.ollama_models, ...(app.settings.ollama_model ? [app.settings.ollama_model] : [])])]);
  let ollamaUrl = $state(app.settings.ollama_url || 'http://localhost:11434');
  async function saveOllamaUrl() {
    const v = ollamaUrl.trim() || 'http://localhost:11434';
    if (v !== app.settings.ollama_url) await app.setSetting('ollama_url', v);
    await askAi();
  }
  // Ollama picked with no model yet: its first one, rather than a switch
  // that cannot answer.
  $effect(() => {
    if (app.settings.ai_provider === 'ollama' && !app.settings.ollama_model && ai.ollama_models.length) {
      app.setSetting('ollama_model', ai.ollama_models.find(m => !/embed/i.test(m)) || ai.ollama_models[0]);
    }
  });

  function previewWidth(v: number) {
    widthDrag = v;
    app.previewWidth(v >= WIDTH_MAX ? 0 : v);
  }
  async function commitWidth(v: number) {
    await edit.set('read_width', v >= WIDTH_MAX ? 0 : v);
    widthDrag = null;
    // What is on screen is whatever applies there, which may be the project's.
    app.previewWidth(app.setting('read_width'));
  }

  /* ── Media ── */
  // With no folder chosen the inbox finds Windows' own; the server says which.
  let inboxFolder = $state('');
  $effect(() => {
    if (edit.section !== 'media' || app.settings.screenshots_dir || inboxFolder) return;
    GET('/api/media/inbox').then(r => { inboxFolder = r.folder || ''; }).catch(() => {});
  });
  const screenshotFolder = $derived(app.settings.screenshots_dir || inboxFolder || "Windows' own Screenshots folder");

  async function pickScreenshotFolder() {
    try {
      const r = await POST('/api/pick-folder', {});
      if (!r.path) return;
      await app.setSetting('screenshots_dir', r.path);
      app.say(`The inbox now watches ${shortPath(r.path)}.`, 'sage');
    } catch (error) { app.fail(error); }
  }

  const skipped = $derived((app.settings.screenshots_skipped || []).length);
  const clearedAt = $derived(Number(app.settings.screenshots_cleared_at) || 0);

  async function showHiddenShots() {
    await app.setSetting('screenshots_skipped', []);
    await app.setSetting('screenshots_cleared_at', 0);
    app.say('Skipped and cleared screenshots are back in the inbox.', 'sage');
  }

  /* ── Notes ── */
  // `note_toolbar`'s default, as config.DEFAULTS has it - for Reset.
  const TOOLBAR_DEFAULT = ['find', 'wrap', 'numbers', 'copy', 'archive', 'delete'];
  const toolbarChanged = $derived(JSON.stringify(app.settings.note_toolbar || TOOLBAR_DEFAULT) !== JSON.stringify(TOOLBAR_DEFAULT));

  /* ── Backups ── */
  // The notebook's size and counts move while Sijil runs; read them fresh.
  $effect(() => {
    if (edit.section === 'backups') {
      GET('/api/stats').then(s => { app.stats = s; }).catch(() => {});
      GET('/api/steps/stats').then(s => { steps = s; }).catch(() => {});
    }
  });

  /* What Claude did - commands, their output, agents, messages - in a file
     of its own beside the notebook (3.5). Read from the logs; emptying it
     touches nothing the user wrote. */
  let steps = $state<{ steps: number; commands: number; agents: number; messages: number;
    with_output: number; bytes: number; path: string } | null>(null);
  let clearing = $state(false);
  async function clearSteps(outputOnly: boolean) {
    const what = outputOnly
      ? 'Remove the output of every command? The command lines, agents and messages stay.'
      : 'Remove every command, agent and message read from the logs? A log Claude Code still has brings its own back when it is read again; older ones are gone for good.';
    if (!confirm(what)) return;
    clearing = true;
    try {
      steps = await POST('/api/steps/clear', { output_only: outputOnly });
      app.say(outputOnly ? 'Command output removed.' : 'Steps removed.', 'sage');
    } catch (error) { app.fail(error); }
    finally { clearing = false; }
  }

  const KEYS: [string[], string][] = [
    [['Ctrl', 'K'], 'jump'], [['Ctrl', 'Shift', 'F'], 'search everywhere'], [['Ctrl', 'Tab'], 'next tab'],
    [['Ctrl', 'Shift', 'N'], 'this place in a new window'], [['Ctrl', 'B'], 'sidebar'], [['/'], 'search this tab'],
    [['1…7'], 'tabs'], [['↑', '↓', '←', '→'], 'walk a list and its folders'], [['N'], 'new'],
    [['R'], 'refresh'], [['M'], 'docs of every project'], [['D'], "this place's dashboard"],
    [['Ctrl', 'D'], "every project's"], [['E'], 'edit a note'], [['F3'], 'next match'], [['Ctrl', 'V'], 'anywhere to capture'],
  ];
  // What a search box understands (3.13), in About: what to type, what it finds.
  const SEARCH_HELP: [string, string][] = [
    ['sync timer', 'Every word, in any order: only what holds both.'],
    ['sync timer tray', 'Three words: all three must be there. Each word you add narrows it.'],
    ['"auto sync"', 'Quotes keep words together, as a phrase.'],
    ['sync -tray', 'A minus leaves out what holds that word.'],
    ['sess', 'The last word also finds words it begins: session, sessions.'],
    ['ipboard', 'When no whole word matches, Sijil looks inside words: clipboard.'],
    ['#important', 'In Notes, the notes with that tag. In Sessions, pick a tag from the button beside the dates.'],
    ['note 12 · todo:7 · turn 3345', 'In Search Everywhere, that item by its number - the one a Claude Code session uses (note:12).'],
  ];
  const EDITOR_KEYS: [string[], string][] = [
    [['Ctrl', 'F'], 'find'], [['Ctrl', 'H'], 'replace'], [['Ctrl', 'G'], 'go to line'], [['Ctrl', 'D'], 'duplicate line'],
    [['Alt', '↑', '↓'], 'move lines'], [['Alt', 'Z'], 'wrap'], [['Ctrl', 'Shift', 'S'], 'export a copy'],
  ];
</script>

<Sheet width={960} class="h-[min(740px,86vh)]" bodyClass="flex overflow-hidden!">
  {#snippet head()}
    <h2 class="font-display text-[17px] font-bold">Settings</h2>
    {#if edit.canPlace}
      <div class="seg ml-2" role="tablist" aria-label="Which settings">
        <button class:is-on={!edit.place} role="tab" aria-selected={!edit.place} onclick={() => (edit.scope = 'all')}
                title="Settings for every project and General">
          <Icon name="globe" size={13} />Everywhere
        </button>
        <button class:is-on={edit.place} role="tab" aria-selected={edit.place} onclick={() => (edit.scope = 'place')}
                title="What this project does differently">
          <span class="dot" style="--c: var(--c-{color})"></span>This project
          <span class="text-ink-3 font-normal max-w-[160px] truncate">· {app.project?.name}</span>
        </button>
      </div>
    {/if}
    <span class="flex-1"></span>
  {/snippet}

  <nav class="w-[204px] shrink-0 rounded-bl-[15px] border-r border-line bg-surface-0 overflow-y-auto thin-scroll p-2 flex flex-col gap-0.5" aria-label="Sections">
    {#each SECTIONS as s, i (s.key)}
      {#if s.panel && s.panel.group !== SECTIONS[i - 1]?.panel?.group}
        <div class="nav-group">{s.panel.group}</div>
      {/if}
      <button class="sec" class:is-active={edit.section === s.key} class:dim={!edit.sectionOpen(s)}
              onclick={() => (edit.section = s.key)}
              title={edit.sectionOpen(s) ? '' : 'Nothing here can differ per project'}>
        <Icon name={s.icon} size={15} />
        <span class="flex-1 truncate">{s.label}</span>
        {#if edit.place && edit.sectionOwn(s)}<span class="own-dot" title="This project has its own here"></span>{/if}
      </button>
    {/each}
  </nav>

  <div class="flex-1 min-w-0 overflow-y-auto thin-scroll px-7 py-6" bind:this={main}>
    {#if edit.place && !here.panel}
      <div class="scope-note">
        <Icon name="settings" size={14} class="text-accent mt-[1px]" />
        <div class="flex-1">
          Only what can differ per project changes here; the rest is set once, everywhere.
          {#if ownCount}
            <b class="text-ink-1">{app.project?.name}</b> has its own value for {plural(ownCount, 'setting')}.
          {/if}
        </div>
        {#if ownCount}<button class="btn btn-sm" onclick={() => edit.resetAll()}>Use everywhere’s for all</button>{/if}
      </div>
    {/if}

    <div class="mb-4">
      <h3 class="font-display text-[16px] font-bold text-ink-1">{here.label}</h3>
      <p class="text-[12.5px] text-ink-3 mt-0.5">{(edit.place && here.panel?.here) || here.blurb}</p>
      {#if edit.place && !edit.sectionOpen(here)}
        <p class="text-[12px] text-ink-4 mt-1.5">Nothing here can differ per project.</p>
      {/if}
    </div>

    {#if here.panel}
      {@const Panel = here.panel.component}
      <Panel {...here.panel.props} place={edit.place} />

    {:else if edit.section === 'tabs'}
      {@const hidden = (edit.val('hidden_tabs') || []) as string[]}
      <div class="label">{edit.place ? `Tabs in ${app.project?.name || 'this project'}` : 'Tabs in every project'}</div>
      <div class="panel mb-3">
        <Row key="hidden_tabs" label="Shown tabs" hint={edit.place ? 'This project only - the rest follow Everywhere.' : 'A project can keep its own list: switch to This project.'} />
        {#each [...tabRegistry.values()].sort((a, b) => a.order - b.order) as t (t.key)}
          {@const on = !hidden.includes(t.key)}
          <div class="tab-row">
            <Icon name={text(t.icon)} size={15} />
            <span class="flex-1 min-w-0">
              <span class="block text-[13px] font-[550] text-ink-1">{text(t.label)}</span>
              {#if t.key === 'cmem' && !app.claudeMemAvailable}<span class="block text-[11.5px] text-ink-4">Shows once the claude-mem plugin has a database on this computer.</span>{/if}
            </span>
            <Toggle checked={on} label={`Show ${text(t.label)}`}
                    disabled={edit.locked('hidden_tabs') || (on && tabRegistry.size - hidden.length <= 1)}
                    onchange={async v => {
                      await edit.set('hidden_tabs', v ? hidden.filter(k => k !== t.key) : [...hidden, t.key]);
                      app.leaveHiddenTab();
                    }} />
          </div>
        {/each}
      </div>
      <p class="quiet">Hiding a tab takes it off the bar and out of Ctrl+Tab. Nothing in it is deleted, and a search or a link can still open what is there.</p>

    {:else if edit.section === 'general'}
      <div class="label">Look</div>
      <div class="panel mb-6">
        <Row key="theme" label="Theme" hint="Every window follows it, title bar included.">
          <Choice key="theme" options={[{ value: 'dark', label: 'Dark', icon: 'moon' }, { value: 'light', label: 'Light', icon: 'sun' }]} />
        </Row>
        <Row key="entry_font_size" label="Text size" hint="What sessions and notes are read at.">
          <input type="range" min="11" max="17" class="w-[150px]" value={edit.val('entry_font_size')}
                 onchange={e => edit.set('entry_font_size', Number(e.currentTarget.value))}>
          <span class="w-9 text-[12px] text-ink-3 tabular-nums text-right">{edit.val('entry_font_size')}px</span>
        </Row>
        <Row key="read_width" label="Reading width" stack
             hint="How wide sessions, notes, Docs and Library files grow. Also from the arrows beside the search box.">
          <input type="range" min="640" max={WIDTH_MAX} step="20" class="flex-1" value={widthValue}
                 oninput={e => previewWidth(Number(e.currentTarget.value))}
                 onchange={e => commitWidth(Number(e.currentTarget.value))}>
          <span class="w-12 text-[12px] text-ink-3 tabular-nums text-right">
            {app.widthLabel((widthDrag ?? widthValue) >= WIDTH_MAX ? 0 : (widthDrag ?? widthValue))}
          </span>
        </Row>
      </div>

      <div class="label">Places</div>
      <div class="panel mb-6">
        <Row key="project_tab" label="A project opens on" hint="Which tab you land on when you switch to a project.">
          <select class="field w-auto! min-h-[28px]! h-7! py-0! text-[12px]!" value={edit.val('project_tab')}
                  onchange={e => edit.set('project_tab', e.currentTarget.value)}>
            <option value="remember">The tab you left it on</option>
            <option value="responses">Sessions, always</option>
            <option value="keep">Whichever tab is showing</option>
          </select>
        </Row>
        <Row key="project_order" label="Order projects by" hint="The list in the sidebar.">
          <Choice key="project_order" options={[{ value: 'activity', label: 'Latest work' }, { value: 'name', label: 'Name' }, { value: 'size', label: 'Size' }]} />
        </Row>
        <Row key="paste_target" label="A paste becomes" hint="What Ctrl+V makes when nothing is focused. A picture always goes to Media.">
          <Choice key="paste_target" map={v => (v === 'todo' ? 'todo' : 'note')}
                  options={[{ value: 'note', label: 'Note', icon: 'note' }, { value: 'todo', label: 'Todo', icon: 'todo' }]} />
        </Row>
        <Row key="project_groups" label="Groups of projects"
             hint={'Headings in the sidebar that fold, each holding the projects dragged onto it. Off: one list.'
               + (app.groups.length && !edit.val('project_groups')
                 ? (app.groups.length === 1 ? ' Your group is kept for when it is on.' : ` Your ${app.groups.length} groups are kept for when it is on.`)
                 : '')}>
          <Toggle key="project_groups" />
        </Row>
      </div>

      <div class="label">Window</div>
      <div class="panel mb-6">
        <Row key="keep_running" label="Keep Sijil running when its window closes"
             hint="Closing the window leaves Sijil running in the tray, beside the clock. Click its icon to bring the window back; right-click it to quit.">
          <Toggle key="keep_running" />
        </Row>
      </div>

      <div class="label">Library</div>
      <div class="panel mb-6">
        <Row key="show_library" label="Show the Library"
             hint="Text files and folders you import - kept as they are, read in a view of their own and split into sections at a line you choose. It belongs to no project, and sits in the sidebar under General.">
          <Toggle key="show_library" />
        </Row>
      </div>

      <div class="label">Launch &amp; search</div>
      <div class="panel">
        <Row key="launch_splash" label="Show the sync on a launch screen" hint="Off: Sijil opens straight away and reads Claude's sessions in the background.">
          <Toggle key="launch_splash" />
        </Row>
        <Row key="search_history" label="Recent searches"
             hint={(app.settings.search_history || []).length
               ? `Search Everywhere remembers your last ${plural((app.settings.search_history || []).length, 'search', 'searches')} to pick from.`
               : 'Search Everywhere remembers your searches to pick from. None yet.'}>
          <button class="btn btn-sm" disabled={!(app.settings.search_history || []).length}
                  onclick={() => app.setSetting('search_history', [])}>Clear</button>
        </Row>
      </div>

    {:else if edit.section === 'sessions'}
      <div class="label">Reading them</div>
      <div class="panel">
        <Row key="sync_sessions_on_launch" label="Read new responses every time Sijil opens"
             hint="From ~/.claude/projects. The sync button and R read them any time.">
          <Toggle key="sync_sessions_on_launch" />
        </Row>
        <Row key="auto_sync_minutes" label="Sync on its own"
             hint={edit.val('auto_sync_minutes') > 0
               ? 'Counted from the last sync, whichever started it. It goes on while Sijil waits in the tray.'
               : 'Off: Sijil reads new turns when it opens and when you ask.'}>
          <select class="field w-auto! min-h-[28px]! h-7! py-0! text-[12px]!" value={String(edit.val('auto_sync_minutes') || 0)}
                  onchange={e => edit.set('auto_sync_minutes', Number(e.currentTarget.value))}>
            {#each AUTO_SYNC as o (o.value)}<option value={String(o.value)}>{o.label}</option>{/each}
          </select>
        </Row>
        <Row label="Folders and links"
             hint="Which Claude Code folders feed which project, which are switched off, and what is waiting to be filed.">
          <button class="btn btn-sm" onclick={() => app.act('openSessions', edit.place ? 'project' : 'all')}>
            <Icon name="link" size={13} />{edit.place ? 'This project’s folders…' : 'Claude sessions…'}
          </button>
        </Row>
        <Row label="Sync now" hint={app.lastSync ? `Last read ${fmtDate(app.lastSync)}.` : 'Read every linked folder for new turns.'}>
          <button class="btn btn-sm" disabled={!!app.syncing} onclick={() => app.syncSessions()}>
            <span class:animate-spin={app.syncing} class="inline-flex"><Icon name="refresh" size={13} /></span>Sync
          </button>
        </Row>
      </div>

      <div class="label mt-6">Showing them</div>
      <div class="panel">
        <Row key="default_range" label="Opens on" hint="How far back the Sessions tab looks when a place opens. A filter always looks at all time.">
          <Choice key="default_range" options={[{ value: 'today', label: 'Today' }, { value: 'week', label: 'This week' },
            { value: 'month', label: 'This month' }, { value: 'all', label: 'All time' }]} />
        </Row>
        <Row key="collapse_threshold" label="Fold a long response after" hint="Longer ones show their start and a Show all.">
          <Choice key="collapse_threshold" options={[{ value: 800, label: '800' }, { value: 1400, label: '1,400' },
            { value: 3000, label: '3,000 chars' }, { value: 0, label: 'Never' }]} />
        </Row>
        <Row key="entries_expanded" label="Open long responses expanded" hint="The expand and collapse button on the Sessions toolbar sets this too: what you chose last is how they open next time.">
          <Toggle key="entries_expanded" />
        </Row>
        <Row key="keep_command_output" label="Keep what each command printed" hint="Its start and its end. Off: logs read from now on keep the command lines only. Settings › Backups can remove what is kept.">
          <Toggle key="keep_command_output" />
        </Row>
        <Row key="search_expand" label="Searching opens every match in full" hint="And lands on the first hit, instead of showing the matching lines as excerpts.">
          <Toggle key="search_expand" />
        </Row>
      </div>

      <div class="label mt-6">Opening Claude</div>
      <div class="panel">
        <Row key="claude_launchers" stack label="More ways to open Claude"
             hint="A project's ⋯ opens Claude in the project's folder - plain, the last session again, or with a model the project used lately. Each line here adds one more: what goes after claude.">
          <div class="flex flex-col gap-2">
            {#if launchers.length}
              <div class="flex flex-wrap items-center gap-1.5">
                {#each launchers as line (line)}
                  <span class="hide-chip mono" dir="ltr">
                    <span>claude {line}</span>
                    <button title="Remove" onclick={() => edit.set('claude_launchers', launchers.filter(x => x !== line))}>
                      <Icon name="x" size={11} stroke={2.4} />
                    </button>
                  </span>
                {/each}
              </div>
            {/if}
            <div class="flex items-center gap-1.5">
              <span class="mono text-[12px] text-ink-3">claude</span>
              <input class="field h-7! min-h-[28px]! w-[300px]! text-[12px]! mono" dir="ltr" spellcheck="false"
                     placeholder="--model sonnet --permission-mode plan" bind:value={launchLine}
                     onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); addLauncher(); } }}>
              {#if launchLine.trim()}<button class="btn btn-sm" onclick={addLauncher}>Add</button>{/if}
            </div>
            {#if claudeInfo && !claudeInfo.installed}
              <p class="text-[11.5px] text-tone-rose">Claude Code was not found on this computer.</p>
            {/if}
          </div>
        </Row>
      </div>

    {:else if edit.section === 'mcp'}
      <!-- 3.11: one switch for every project - Claude Code keeps it in its
           user settings, and the session's folder picks the project. Its own
           section since 3.13, with a switch for each tool. -->
      <div class="panel">
        <Row label="Let Claude Code sessions use Sijil"
             hint={mcp?.registered && !mcp.current
               ? 'Connected to another copy of Sijil - Connect points it here.'
               : 'Through MCP: a session can search and read your notes, todos and past sessions, any project\'s docs and Claude memory, and write notes and todos - marked as Claude\'s, its notes in a From Claude folder. Your own notes are never changed. Sijil has to be open (or in the tray).'}>
          {#if mcp && !mcp.claude}
            <span class="text-[12px] text-tone-rose">Claude Code was not found.</span>
          {:else if mcp?.current}
            <span class="inline-flex items-center gap-1 text-[12px] text-tone-sage"><Icon name="check" size={12} stroke={2.6} />Connected</span>
            <button class="btn btn-sm" disabled={mcpBusy} onclick={() => mcpSwitch(false)}>Disconnect</button>
          {:else}
            <button class="btn btn-sm" disabled={mcpBusy || !mcp || !mcp.program} onclick={() => mcpSwitch(true)}
                    title={mcp && !mcp.program ? 'SijilMCP.exe is not beside Sijil.exe' : 'Adds Sijil to Claude Code for every project (claude mcp add --scope user)'}>
              {#if mcpBusy}<span class="spinner w-3! h-3!"></span>{:else}<Icon name="claude" size={13} />{/if}Connect
            </button>
          {/if}
        </Row>
        <Row label="The MCP log" hint="Every call a session made: the tool, what it asked, its folder and project, and what it was told. The newest 300 are kept.">
          <button class="btn btn-sm" onclick={() => app.act('mcpLog')}><Icon name="history" size={13} />Open the log</button>
        </Row>
      </div>

      <div class="label mt-6">What a session may do</div>
      <div class="panel">
        {#each mcpTools as t (t.name)}
          <Row label={t.title} hint={t.description}>
            <span class="tool-kind" class:writes={!t.read_only}>{t.read_only ? 'reads' : 'writes'}</span>
            <Toggle checked={!toolsOff.includes(t.name)} label={t.title} onchange={on => setTool(t.name, on)} />
          </Row>
        {:else}
          <div class="px-4 py-3 quiet">Reading the tools…</div>
        {/each}
      </div>
      <p class="quiet mt-2 px-1 leading-relaxed">A tool switched off is refused at once, in every session. Sessions started after the change do not see it at all; one already open still lists it until it is restarted.</p>

    {:else if edit.section === 'commands'}
      {@const hiddenCmds = (app.settings.hidden_commands || []) as string[]}
      {@const grouped = new Set(app.commandHideGroups.flatMap(([, list]) => list.map(e => e.toLowerCase())))}
      {@const groups = [...app.commandHideGroups.map(([label, list]) => [label, hiddenCmds.filter(e => list.some(l => l.toLowerCase() === e.toLowerCase()))] as [string, string[]]),
                        ['Added by you', hiddenCmds.filter(e => !grouped.has(e.toLowerCase()))] as [string, string[]]].filter(([, list]) => list.length)}
      <div class="label">Commands Claude ran</div>
      <div class="panel mb-3">
        <Row key="hidden_commands" stack label="Left out of Sessions › Commands"
             hint="The Commands list in Sessions shows only what you could run again: builds, tests, starting the app, your project's own tools. Everything Claude runs to look around, move files, use git or try a script it just wrote is left out - these are those commands. Nothing is deleted: Every command still shows them all.">
          <div class="flex flex-col gap-2.5">
            {#each groups as [label, list] (label)}
              <div>
                <div class="text-[11.5px] font-semibold text-ink-3 mb-1">{label}</div>
                <div class="flex flex-wrap items-center gap-1.5">
                  {#each list as w (w)}
                    <span class="hide-chip mono" dir="ltr">
                      <span>{w}</span>
                      <button title="Show {w} again" onclick={() => app.setSetting('hidden_commands', hiddenCmds.filter(x => x !== w))}>
                        <Icon name="x" size={11} stroke={2.4} />
                      </button>
                    </span>
                  {/each}
                </div>
              </div>
            {/each}
            <div class="flex items-center gap-1.5">
              <input class="field h-7! min-h-[28px]! w-[240px]! text-[12px]! mono" dir="ltr" spellcheck="false"
                     placeholder="Leave out more: curl, adb shell am…" bind:value={hideWord}
                     onkeydown={e => { if (e.key === 'Enter') { e.preventDefault(); addHidden(); } }}>
              {#if hideWord.trim()}<button class="btn btn-sm" onclick={addHidden}>Add</button>{/if}
            </div>
            <p class="text-[11.5px] text-ink-4 leading-relaxed">
              One word leaves out every command of that program (git). More words leave out only the commands that start with them (adb shell input). cat > is a cat that writes a file.
              A line with a command worth keeping stays: in cd app && npm test && git commit, npm test is kept.
              Scripts Claude writes for the moment (python -, node -e), and commands that use its temporary files, are always left out.
              Faster than here: right-click a command in Sessions › Commands › Never show.
            </p>
          </div>
        </Row>
      </div>
      <div class="flex items-center gap-2">
        <!-- null is the default list: a list setting takes its default back for anything else. -->
        <button class="btn btn-sm btn-ghost" onclick={() => app.setSetting('hidden_commands', null)}>Back to the usual list</button>
        {#if hiddenCmds.length}
          <button class="btn btn-sm btn-ghost" onclick={() => app.setSetting('hidden_commands', [])}>Hide none</button>
        {/if}
      </div>
      <p class="quiet mt-3">Your own saved commands, in the Commands tab, are never left out.</p>

    {:else if edit.section === 'notes'}
      <div class="label">New notes</div>
      <div class="panel mb-6">
        <Row key="note_format" label="A new note starts as" hint="Text is always being edited. Markdown reads rendered, and edits on E.">
          <Choice key="note_format" options={[{ value: 'text', label: 'Text', icon: 'fileText' }, { value: 'markdown', label: 'Markdown', icon: 'hash' }]} />
        </Row>
        <Row key="note_dblclick_edit" label="Double-click a Markdown note to edit it" hint="Off: a double-click selects a word, as it does anywhere else.">
          <Toggle key="note_dblclick_edit" />
        </Row>
      </div>

      <div class="label">The editor</div>
      <div class="panel">
        <Row key="note_full_width" label="Edit at full width" hint="A note being edited fills its pane. The reading width is for Read.">
          <Toggle key="note_full_width" />
        </Row>
        <Row key="note_wrap" label="Wrap long lines" hint="Also Word wrap in a note's ⋯ menu, or Alt+Z.">
          <Toggle key="note_wrap" />
        </Row>
        <Row key="note_line_numbers" label="Line numbers" hint="Beside the text, in the gutter.">
          <Toggle key="note_line_numbers" />
        </Row>
        <Row key="note_complete" label="Suggest words already in the note" hint="After three letters, the longer words this note already has that start with them. Tab takes one; Enter is still a new line.">
          <Toggle key="note_complete" />
        </Row>
        <Row key="note_margins" label="Margins" hint="The room either side of the text. None starts it right after the line numbers and runs it up to the scrollbar.">
          <Choice key="note_margins" options={[{ value: 'comfortable', label: 'Comfortable' }, { value: 'compact', label: 'Compact' }, { value: 'none', label: 'None' }]} />
        </Row>
        <Row key="scratch_font_size" label="Editor text size" hint="The editor's own size, apart from the reading text.">
          <input type="range" min="10" max="24" class="w-[150px]" value={edit.val('scratch_font_size')}
                 onchange={e => edit.set('scratch_font_size', Number(e.currentTarget.value))}>
          <span class="w-9 text-[12px] text-ink-3 tabular-nums text-right">{edit.val('scratch_font_size')}px</span>
        </Row>
        <Row key="note_toolbar" label="The note's bar" hint="Which actions sit on it; the rest are in its ⋯ menu. Change them from Customize toolbar… there.">
          {#if app.has('customizeNoteToolbar')}
            <button class="btn btn-sm" onclick={() => { app.closeSheet(); app.act('customizeNoteToolbar'); }}>Customize…</button>
          {/if}
          <button class="btn btn-sm" disabled={!toolbarChanged} onclick={() => app.setSetting('note_toolbar', TOOLBAR_DEFAULT)}>Reset</button>
        </Row>
      </div>

    {:else if edit.section === 'media'}
      <div class="label">Screenshot inbox</div>
      <div class="panel mb-6">
        <Row key="screenshots_dir" label="Screenshots folder" stack hint="Where the Media tab's inbox looks for new screenshots - the last 14 days of them.">
          <span class="mono text-[11.5px] text-ink-2 truncate flex-1 min-w-0" title={screenshotFolder}>{screenshotFolder}</span>
          {#if app.settings.screenshots_dir}
            <button class="btn btn-sm btn-ghost" title="Windows' own Screenshots folder" onclick={() => app.setSetting('screenshots_dir', '')}>Default</button>
          {/if}
          <button class="btn btn-sm" onclick={pickScreenshotFolder}><Icon name="folderOpen" size={13} />Choose…</button>
        </Row>
        <Row key="screenshots_skipped" label="Hidden from the inbox"
             hint={skipped || clearedAt
               ? [skipped ? `${plural(skipped, 'screenshot')} skipped one by one` : '', clearedAt ? `cleared ${fmtDate(clearedAt)}` : ''].filter(Boolean).join(' · ') + '.'
               : 'Nothing - every recent screenshot is offered.'}>
          <button class="btn btn-sm" disabled={!skipped && !clearedAt} onclick={showHiddenShots}>Show them again</button>
        </Row>
      </div>
      <div class="label">The grid</div>
      <div class="panel">
        <Row key="media_tile" label="Tile size" hint="Also from the size control above the grid.">
          <Choice key="media_tile" options={[{ value: 's', label: 'Small' }, { value: 'm', label: 'Medium' }, { value: 'l', label: 'Large' }]} />
        </Row>
      </div>

    {:else if edit.section === 'pad'}
      <div class="panel">
        <Row key="pad_auto_keep" label="Keep every new file automatically"
             hint="On each sync, each new file at the top of a session's scratchpad is copied, as it is, into Sijil's data folder - before Windows clears it. Never a folder, nor a file over 50 MB.">
          <Toggle key="pad_auto_keep" />
        </Row>
      </div>

    {:else if edit.section === 'smart'}
      <div class="panel">
        <Row key="show_related" label="Show related notes, answers and todos"
             hint="Under a note, what else in the notebook is about the same thing - found in Sijil's own index, from every project. Nothing leaves the machine.">
          <Toggle key="show_related" />
        </Row>
        <Row key="ai_enabled" label="Ask AI, when I ask"
             hint="Adds Ask about this (on a note, a response, a doc, a command or a todo), Create todos from this, Link to related todos, Related read by AI, Suggest a title, and What did I do? Each runs only when you choose it, and reads only the text it is given.">
          <Toggle key="ai_enabled" disabled={!aiAvailable} />
        </Row>
        <Row key="ai_provider" label="Who answers"
             hint={app.settings.ai_provider === 'ollama'
               ? 'A model on this machine, through the Ollama app. Nothing leaves the computer; a small model is quick and less careful.'
               : 'Your own Claude Code (claude -p), on your subscription, with no tools - no files, no shell, no web.'}>
          <Choice key="ai_provider" options={[{ value: 'claude', label: 'Claude Code' }, { value: 'ollama', label: 'Ollama (local)' }]} />
        </Row>
        {#if app.settings.ai_provider === 'ollama'}
          <Row key="ollama_model" label="Which model"
               hint={!ai.asked ? 'Looking for Ollama…' : ai.ollama ? `The models Ollama has on this machine (${ai.ollama_models.length}).` : 'Ollama is not answering - start the Ollama app, then look again.'}>
            {#if ollamaModels.length}
              <select class="field h-8! text-[12.5px] max-w-[220px]" value={app.settings.ollama_model}
                      onchange={e => app.setSetting('ollama_model', e.currentTarget.value)}>
                {#each ollamaModels as m (m)}<option value={m}>{m}</option>{/each}
              </select>
            {/if}
            <button class="icon-btn" title="Look again" onclick={askAi}><Icon name="refresh" size={14} /></button>
          </Row>
          <Row key="ollama_url" label="Ollama's address" hint="Where Ollama listens. Its own default is http://localhost:11434.">
            <input class="field h-8! text-[12.5px] mono w-[230px]" bind:value={ollamaUrl} onchange={saveOllamaUrl}
                   onkeydown={e => { if (e.key === 'Enter') (e.currentTarget as HTMLInputElement).blur(); }}>
          </Row>
        {:else}
          <Row key="ai_model" label="Which Claude" hint="Haiku answers in seconds and costs least; the others think harder.">
            <Choice key="ai_model" options={[{ value: 'haiku', label: 'Haiku' }, { value: 'sonnet', label: 'Sonnet' }, { value: 'opus', label: 'Opus' }]} />
          </Row>
        {/if}
        <Row label="The AI log" hint="Every request: what was asked, the text sent, and what came back. The newest 300 are kept.">
          <button class="btn btn-sm" onclick={() => app.act('aiLog')}><Icon name="history" size={13} />Open the log</button>
        </Row>
      </div>
      {#if ai.asked && !aiAvailable}
        <p class="quiet mt-3">Neither Claude Code's <code>claude</code> command nor Ollama was found on this machine, so Sijil cannot ask anything.</p>
      {:else if ai.asked && app.settings.ai_provider !== 'ollama' && !ai.claude}
        <p class="quiet mt-3">Claude Code's <code>claude</code> command was not found on this machine - switch to Ollama to ask a local model.</p>
      {/if}

    {:else if edit.section === 'backups'}
      <div class="panel mb-6">
        <Row key="backup_on_launch" label="Back up every time Sijil opens" hint="A copy of the whole notebook, taken before anything else runs.">
          <Toggle key="backup_on_launch" />
        </Row>
        <Row key="backups_keep" label="Keep launch backups" hint="The newest ones. A backup you make yourself is never removed.">
          <Choice key="backups_keep" options={[{ value: 5, label: '5' }, { value: 10, label: '10' }, { value: 20, label: '20' }, { value: 50, label: '50' }]} />
        </Row>
        <Row label="Back up now, or restore" hint="Restoring backs up the current state first, so it can be undone.">
          <button class="btn btn-sm" onclick={() => app.openSheet('backups')}><Icon name="database" size={13} />Backup &amp; restore…</button>
        </Row>
      </div>
      <div class="label">The notebook</div>
      <div class="panel px-4 py-3 text-[12px] text-ink-3 leading-relaxed">
        <div class="flex items-center gap-2">
          <Icon name="database" size={14} />
          <span class="mono text-[11.5px] truncate flex-1" title={app.stats.db_path as any}>{app.stats.db_path}</span>
          <button class="btn btn-sm" onclick={() => app.reveal(app.stats.db_path as any)}>Show</button>
        </div>
        <div class="mt-1.5">
          {fmtNum(app.stats.responses)} responses · {fmtNum(app.stats.notes)} notes · {fmtNum(app.stats.todos)} open todos
          · {fmtNum(app.stats.media)} pictures · {fmtBytes(app.stats.db_bytes)}
        </div>
        <div class="mt-1 text-ink-4">Pictures (<span class="mono">media</span>) and kept Scratchpad files sit beside it, and are not in a backup.</div>
      </div>

      <div class="label mt-6">What Claude did</div>
      <div class="panel px-4 py-3 text-[12px] text-ink-3 leading-relaxed">
        <div class="flex items-center gap-2">
          <Icon name="terminal" size={14} />
          <span class="mono text-[11.5px] truncate flex-1" title={steps?.path}>{steps?.path || '…'}</span>
          {#if steps}<button class="btn btn-sm" onclick={() => app.reveal(steps!.path)}>Show</button>{/if}
        </div>
        {#if steps}
          <div class="mt-1.5">
            {fmtNum(steps.commands)} commands ({fmtNum(steps.with_output)} with output) · {fmtNum(steps.agents)} agents
            · {fmtNum(steps.messages)} messages · {fmtBytes(steps.bytes)}
          </div>
        {/if}
        <div class="mt-1 text-ink-4">
          Read from Claude Code's session logs, and kept in a file of its own: it is not in a backup, and removing it
          touches nothing you wrote. Claude Code deletes its logs after 30 days - what is here from older sessions
          cannot be read again.
        </div>
        <div class="flex gap-2 mt-2.5">
          <button class="btn btn-sm" disabled={clearing || !steps?.with_output} onclick={() => clearSteps(true)}>Remove the output</button>
          <button class="btn btn-sm btn-danger" disabled={clearing || !steps?.steps} onclick={() => clearSteps(false)}>Remove everything</button>
        </div>
      </div>

    {:else if edit.section === 'about'}
      <div class="panel px-4 py-3.5 flex items-center gap-3 mb-6">
        <Icon name="logo" size={18} class="text-accent" />
        <span class="text-[13px]">Sijil <span class="ver-pill cursor-default! ml-1">v{app.version}</span></span>
        <span class="flex-1"></span>
        <button class="btn btn-sm" onclick={() => app.openSheet('news')}><Icon name="sparkle" size={13} />What's new</button>
      </div>
      <div class="label">Keys</div>
      <div class="panel px-4 py-3 keys">
        {#each KEYS as [ks, what]}
          <span class="key">{#each ks as k}<kbd>{k}</kbd>{/each}<span>{what}</span></span>
        {/each}
      </div>
      <div class="label mt-5">In the note editor</div>
      <div class="panel px-4 py-3 keys">
        {#each EDITOR_KEYS as [ks, what]}
          <span class="key">{#each ks as k}<kbd>{k}</kbd>{/each}<span>{what}</span></span>
        {/each}
      </div>
      <!-- 3.13: what a search box understands, by example. -->
      <div class="label mt-5">Searching</div>
      <div class="panel">
        {#each SEARCH_HELP as [typed, what] (typed)}
          <div class="search-ex">
            <span class="flex flex-wrap gap-1.5">{#each typed.split(' · ') as t (t)}<code>{t}</code>{/each}</span>
            <span>{what}</span>
          </div>
        {/each}
      </div>
      <div class="text-[12px] text-ink-3 leading-relaxed mt-2.5 px-1 flex flex-col gap-1.5">
        <p>The same rules in every box: the one at the top searches the tab on screen; <kbd>Ctrl</kbd><kbd>Shift</kbd><kbd>F</kbd> searches everything, in every project. Capitals never matter.</p>
        <p>Sessions and notes match whole words, the last word also as a beginning. Todos, commands, the Scratchpad, pictures, the Library, docs and memory match any part of a word.</p>
        <p>Not understood: regular expressions, <code>OR</code> (any one of the words), and <code>*</code> or <code>?</code> inside a word. Every word you type narrows the search; to find either of two things, search for each.</p>
      </div>
    {/if}
  </div>
</Sheet>

<style>
  .sec {
    display: flex; align-items: center; gap: 10px;
    height: 34px; padding: 0 10px;
    border-radius: 9px;
    font-size: 13px; color: rgb(var(--text-2));
    text-align: start;
    transition: background-color .12s, color .12s, opacity .12s;
  }
  .sec:hover { background: rgb(var(--surface-2)); color: rgb(var(--text-1)); }
  .sec.is-active { background: rgb(var(--surface-3)); color: rgb(var(--text-1)); font-weight: 600; }
  .sec.is-active :global(.ico) { color: rgb(var(--accent)); }
  .sec.dim { opacity: .42; }
  .sec.dim.is-active { opacity: .7; }
  .nav-group { padding: 14px 10px 5px; font-size: 11px; font-weight: 650; color: rgb(var(--text-4)); }
  .own-dot { width: 7px; height: 7px; border-radius: 99px; background: rgb(var(--accent)); flex: none; }

  .scope-note {
    display: flex; align-items: flex-start; gap: 10px;
    margin-bottom: 20px; padding: 10px 12px;
    border-radius: 11px;
    font-size: 12.5px; line-height: 1.5; color: rgb(var(--text-2));
    background: rgb(var(--accent) / .08);
    border: 1px solid rgb(var(--accent) / .25);
  }
  .quiet { font-size: 12.5px; color: rgb(var(--text-4)); }
  .hide-chip {
    display: inline-flex; align-items: center; gap: 3px;
    height: 26px; padding: 0 4px 0 9px;
    border-radius: 7px; font-size: 12px;
    color: rgb(var(--text-2));
    background: rgb(var(--surface-2));
    border: 1px solid rgb(var(--line));
  }
  .hide-chip button {
    display: inline-flex; align-items: center; justify-content: center;
    width: 18px; height: 18px; border-radius: 5px; color: rgb(var(--text-4));
  }
  .hide-chip button:hover { color: rgb(var(--text-1)); background: rgb(var(--surface-3)); }
  .tab-row {
    display: flex; align-items: center; gap: 12px;
    padding: 10px 16px;
    border-bottom: 1px solid rgb(var(--line));
    color: rgb(var(--text-3));
  }
  .tab-row:last-child { border-bottom: 0; }

  .tool-kind {
    font-size: 10.5px; font-weight: 600; letter-spacing: .02em;
    padding: 1px 7px; border-radius: 99px;
    color: rgb(var(--text-3)); box-shadow: inset 0 0 0 1px rgb(var(--line-2));
  }
  .tool-kind.writes { color: rgb(var(--c-amber)); box-shadow: inset 0 0 0 1px rgb(var(--c-amber) / .45); }
  .search-ex {
    display: grid; grid-template-columns: minmax(170px, 38%) 1fr; gap: 14px; align-items: baseline;
    padding: 9px 16px; border-bottom: 1px solid rgb(var(--line));
    font-size: 12.5px; color: rgb(var(--text-2));
  }
  .search-ex:last-child { border-bottom: 0; }
  .search-ex code, .text-ink-3 code {
    font-family: var(--font-mono); font-size: 12px; padding: 1px 6px; border-radius: 5px;
    color: rgb(var(--text-1)); background: rgb(var(--surface-2)); box-shadow: inset 0 0 0 1px rgb(var(--line));
  }
  .keys { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 12px; color: rgb(var(--text-3)); }
  .key { display: inline-flex; align-items: center; gap: 3px; }
  .key span { margin-left: 4px; }
</style>
