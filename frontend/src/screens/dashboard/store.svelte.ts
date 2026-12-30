/* The charts and counts: Home's *Activity* (every project, 3.18) and a
 * project's own first tab, the icon one (3.18; until then one Dashboard with
 * a place picker, where General passed for a project). Read-only; every row
 * opens the thing it names. */

import { app } from '$lib/app.svelte';
import { GET } from '$lib/api';
import { dayKey } from '$lib/render';
import { fmtNum } from '$lib/format';

/** `all`, or a project id - as a string. */
export type DashPlace = string;

interface Trend { text: string; dir: number }

/** This week against the week before, as words and a direction. */
function trend(now: number, before: number): Trend {
  if (!before && !now) return { text: 'nothing either week', dir: 0 };
  if (!before) return { text: 'new this week', dir: 1 };
  const pct = Math.round(((now - before) / before) * 100);
  if (Math.abs(pct) < 5) return { text: 'about the same as last week', dir: 0 };
  return { text: `${pct > 0 ? '+' : ''}${pct}% on last week`, dir: pct > 0 ? 1 : -1 };
}

const s = (n: number) => (n === 1 ? '' : 's');

const LIVE_EVERY = 5 * 60_000;

class Dashboard {
  place = $state<DashPlace>('all');
  data = $state<any>(null);
  loading = $state(false);

  get all() { return this.place === 'all'; }
  get title() { return this.all ? 'Every project' : app.placeName(Number(this.place)); }

  /** Show `place` ('all' or a project id): what was on screen for another
   *  place goes at once. */
  show(place: string | number) {
    const next = String(place);
    if (next !== this.place) this.data = null;
    this.place = next;
    return this.load();
  }

  /** Read the page. Opened, refreshed or moved to another place it shows
   *  the progress, never the last numbers (3.14) - and while Claude's
   *  sessions are being read it waits for them, or it would count without
   *  what the sync is filing. `quiet`: after a sync that brought something,
   *  the numbers already on screen are replaced when the new ones come. */
  async load({ quiet = false } = {}) {
    const asked = this.place;
    const ticket = ++this.ticket;
    if (!quiet) this.loading = true;
    try {
      this.slow = app.syncing;
      for (let waited = 0; app.syncing && waited < 120_000; waited += 250) {
        await new Promise(r => setTimeout(r, 250));
      }
      const data = await GET(`/api/dashboard?place=${encodeURIComponent(asked)}`);
      // A slow answer for a place the picker has since left - or one a newer
      // load has overtaken - is dropped.
      if (this.place === asked && ticket === this.ticket) { this.data = data; this.loadedAt = Date.now(); }
    } catch (error) { if (!quiet) app.fail(error); }
    finally {
      if (ticket === this.ticket) { this.loading = false; this.slow = false; }
    }
  }

  /** After a sync that brought something. The charts read all there is, and
   *  while Claude works a live sync brings something twice a minute (3.20.1): the
   *  numbers on screen are then renewed every few minutes, and once more when
   *  it is quiet again. A sync the user asked for shows at once. */
  follow(showing: () => boolean) {
    const wait = app.syncing && !app.quietSync ? 0 : this.loadedAt + LIVE_EVERY - Date.now();
    clearTimeout(this.later);
    if (wait <= 0) this.load({ quiet: true });
    else this.later = setTimeout(() => { if (showing() && !this.loading) this.load({ quiet: true }); }, wait);
  }
  private loadedAt = 0;
  private later: ReturnType<typeof setTimeout> | undefined;

  private ticket = 0;
  /** The load is waiting for a sync to finish. */
  slow = $state(false);

  /** The Claude sessions open now (3.6) come with the page, and are asked
   *  again every few seconds while it is on screen - busy and idle change
   *  by the minute, the rest of the page does not. */
  async refreshLive() {
    if (!this.data || document.hidden) return;
    const asked = this.place;
    try {
      const items: any[] = (await GET('/api/sessions/live')).items;
      if (this.place !== asked || !this.data) return;
      const pid = Number(asked);
      this.data = { ...this.data, live: asked === 'all' ? items : pid ? items.filter(s => s.project_id === pid) : [] };
    } catch { /* the next tick */ }
  }

  /** Models by turns, each with a meter scaled to the most used. */
  models = $derived.by(() => {
    const rows: any[] = this.data?.models || [];
    const total = rows.reduce((a, m) => a + m.n, 0);
    const max = Math.max(1, ...rows.map(m => m.n));
    return rows.map(m => ({ ...m, w: Math.round((m.n / max) * 100), pct: total ? Math.round((m.n / total) * 100) : 0 }));
  });

  /* ── what the page draws ──────────────────────────────────────────────── */
  tiles = $derived.by(() => {
    const t = this.data?.totals;
    if (!t) return [];
    return [
      { key: 'responses', label: 'Responses this week', value: t.responses_week,
        sub: trend(t.responses_week, t.responses_prev_week),
        note: `${fmtNum(t.sessions_week)} session${s(t.sessions_week)} · ${fmtNum(t.responses)} all time` },
      { key: 'todos', label: 'Open todos', value: t.todos_open,
        sub: { text: `${t.todos_done_week} done, ${t.todos_added_week} added this week`, dir: 0 }, note: '' },
      { key: 'notes', label: 'Notes', value: t.notes,
        sub: { text: `${t.notes_week} written or edited this week`, dir: 0 }, note: '' },
      { key: 'media', label: 'Pictures', value: t.media,
        sub: { text: `${t.media_week} added this week`, dir: 0 }, note: '' },
      { key: 'streak', label: 'Days in a row', value: this.data.streak,
        sub: { text: 'with Claude, up to today', dir: 0 }, note: '' },
    ];
  });

  /** The 30-day chart: one bar a day, scaled to the busiest. The days come
   *  keyed `YYYY-MM-DD` local, the shape `dayKey` makes. */
  days = $derived.by(() => {
    const days: { day: string; responses: number; notes: number; done: number }[] = this.data?.activity || [];
    const max = Math.max(1, ...days.map(d => d.responses));
    const today = dayKey(Date.now() / 1000);
    return days.map((d, i) => {
      const date = new Date(`${d.day}T12:00:00`);
      return {
        ...d,
        h: d.responses ? Math.max(3, Math.round((d.responses / max) * 100)) : 0,
        today: d.day === today,
        weekend: [5, 6].includes(date.getDay()),
        label: date.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }),
        short: date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' }),
        // The first of a month, unless its label would run into an end's.
        tick: i === 0 || d.day === today || (date.getDate() === 1 && i > 3 && i < days.length - 3),
      };
    });
  });

  busiest = $derived(Math.max(0, ...(this.data?.activity || []).map((d: any) => d.responses)));

  hours = $derived.by(() => {
    const hours: number[] = this.data?.hours || [];
    const max = Math.max(1, ...hours);
    const total = hours.reduce((a, b) => a + b, 0);
    return hours.map((n, h) => ({
      h, n, pct: total ? Math.round((n / total) * 100) : 0,
      size: n ? Math.max(3, Math.round((n / max) * 100)) : 0,
    }));
  });

  /** The busiest stretch of the day, in words. Four hours, wrapping past
   *  midnight, because a night owl's peak straddles it. */
  peak = $derived.by(() => {
    const hours: number[] = this.data?.hours || [];
    const total = hours.reduce((a, b) => a + b, 0);
    if (!total) return '';
    let best = 0;
    let at = 0;
    for (let h = 0; h < 24; h += 1) {
      const n = hours[h] + hours[(h + 1) % 24] + hours[(h + 2) % 24] + hours[(h + 3) % 24];
      if (n > best) { best = n; at = h; }
    }
    const fmt = (h: number) => `${String(h % 24).padStart(2, '0')}:00`;
    return `${Math.round((best / total) * 100)}% of answers came between ${fmt(at)} and ${fmt(at + 4)}`;
  });

  /** Projects that moved this week or have something open, with a meter
   *  scaled to the busiest of them. */
  projects = $derived.by(() => {
    const rows = (this.data?.projects || []).filter((p: any) => p.responses_week || p.todos_open);
    const max = Math.max(1, ...rows.map((p: any) => p.responses_week));
    return rows.slice(0, 12).map((p: any) => ({ ...p, w: Math.round((p.responses_week / max) * 100) }));
  });

  quiet = $derived((this.data?.projects || []).filter((p: any) => !p.responses_week && !p.todos_open).length);

  /** Open todos, grouped by where they live, the fullest first. */
  todoGroups = $derived.by(() => {
    const groups = new Map<number, { key: number; name: string; color: string; items: any[] }>();
    for (const t of this.data?.todos || []) {
      const key = t.project_id || 0;
      if (!groups.has(key)) groups.set(key, { key, name: t.project_name || 'General', color: t.project_color || 'sky', items: [] });
      groups.get(key)!.items.push(t);
    }
    return [...groups.values()].sort((a, b) => b.items.length - a.items.length);
  });
}

export const dashboard = new Dashboard();
