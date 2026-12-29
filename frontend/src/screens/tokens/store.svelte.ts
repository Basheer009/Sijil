/* Token use (3.20): how much of Claude the sessions used, what is always in
 * front of it, and what would make it lighter. A view beside Activity - in
 * Home for every project, in a project's first tab for one - never a place
 * of its own. Read from `/api/tokens`; nothing here is worked out twice. */

import { app } from '$lib/app.svelte';
import { GET } from '$lib/api';
import { dayKey } from '$lib/render';

export interface Use {
  calls: number; tokens: number; into: number; output: number; read: number; cost: number;
  unpriced: number; agents_cost: number; steps: number; context: number; peak: number;
}
export interface Part { kind: string; name: string; tokens: number; n: number; chars: number }
export interface Advice {
  key: 'context' | 'file' | 'skills' | 'agents' | 'mcp' | 'hooks';
  tokens: number; share: number; save: number; peak?: number; n?: number; name?: string; top?: number;
  project_id?: number; project?: string; projects?: number;
}
interface Data {
  total: Use; before: Use | null; priced_on: string; since: string;
  models: (Use & { model: string })[];
  days: { day: string; tokens: number; output: number; cost: number; calls: number }[];
  sessions: (Use & { session_id: string; project_id: number; title: string; ended_at: number; last: string; model: string })[];
  sessions_total: number;
  projects?: (Use & { id: number; name: string; color: string; sessions: number; start: number })[];
  start?: { session_id: string; at: number; model: string; total: number; parts: Part[] } | null;
  advice: Advice[];
  counting: { done: number; total: number } | null;
}

export const RANGES = [{ days: 7, label: '7 days' }, { days: 30, label: '30 days' }, { days: 0, label: 'All' }];

class Tokens {
  place = $state('all');
  days = $state(30);
  data = $state<Data | null>(null);
  loading = $state(false);
  /** A project's first tab shows this instead of its activity. */
  inProject = $state(false);
  private ticket = 0;

  get all() { return this.place === 'all'; }

  show(place: string | number) {
    const next = String(place);
    if (next !== this.place) this.data = null;
    this.place = next;
    return this.load();
  }

  setDays(days: number) {
    this.days = days;
    return this.load();
  }

  async load({ quiet = false } = {}) {
    const ticket = ++this.ticket;
    if (!quiet) this.loading = true;
    try {
      const data = await GET(`/api/tokens?place=${encodeURIComponent(this.place)}&days=${this.days}`);
      if (ticket === this.ticket) this.data = data;
    } catch (error) { if (!quiet) app.fail(error); }
    finally { if (ticket === this.ticket) this.loading = false; }
  }

  /** The chart: a bar a day, scaled to the fullest. */
  bars = $derived.by(() => {
    const days = this.data?.days || [];
    const max = Math.max(1, ...days.map(d => d.tokens));
    const today = dayKey(Date.now() / 1000);
    return days.map((d, i) => {
      const date = new Date(`${d.day}T12:00:00`);
      return {
        ...d,
        h: d.tokens ? Math.max(2, Math.round((d.tokens / max) * 100)) : 0,
        today: d.day === today,
        weekend: [5, 6].includes(date.getDay()),
        label: date.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }),
        short: date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' }),
        tick: i === 0 || d.day === today || days.length <= 7 || (date.getDate() === 1 && i > 3 && i < days.length - 3),
      };
    });
  });

  /** What loads at the start, the MCP servers as one row. */
  start = $derived.by(() => {
    const parts = this.data?.start?.parts || [];
    const servers = parts.filter(p => p.kind === 'mcp');
    const rows: (Part & { inside?: Part[] })[] = parts.filter(p => p.kind !== 'mcp' && p.kind !== 'hooks');
    for (const kind of ['mcp', 'hooks']) {
      const inside = kind === 'mcp' ? servers : parts.filter(p => p.kind === kind);
      if (inside.length) {
        rows.push({ kind, name: '', n: inside.length, chars: 0, tokens: inside.reduce((n, p) => n + p.tokens, 0), inside });
      }
    }
    return rows.sort((a, b) => b.tokens - a.tokens);
  });
}

export const tokens = new Tokens();
