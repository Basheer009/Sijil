/* Home (3.18): what needs you, what is running, where to pick up, and the
 * open todos - every project at once. It took the Dashboard's place at the
 * top of the sidebar; the charts are its second view, Activity, and token
 * use (3.20) its third.
 *
 * The sessions open now are the app's own poll (`app.live`, every 10 s);
 * the rest is `/api/home`, asked when Home opens and again after a sync that
 * filed something. */

import { app } from '$lib/app.svelte';
import { GET, PATCH, POST } from '$lib/api';
import { dashboard } from '../dashboard/store.svelte';
import { tokens } from '../tokens/store.svelte';

export type HomeMode = 'home' | 'activity' | 'tokens';

export interface Pickup {
  id: number; name: string; color: string; last_at: number;
  response_id: number | null; prompt: string; session_id: string; session_title: string;
  todos_open: number; folder: string; uncommitted: number | null;
}

/** The morning summary (4.0): the last day's work, and a few words on it. */
export interface Morning {
  today: string; day: string; turns: number; done: number; answered: number;
  projects: { id: number; name: string; color: string; turns: number }[];
  said: string; by: string; error: string; ask: boolean;
}

class Home {
  morning = $state<Morning | null>(null);
  /** The words are being written. */
  writing = $state(false);
  mode = $state<HomeMode>('home');
  data = $state<{ pickup: Pickup[]; todos: { items: any[]; total: number; due: any[]; answers?: any[] } } | null>(null);
  loading = $state(false);
  private ticket = 0;

  /** Open Home - in the main window: a project window has none. */
  async open(mode: HomeMode | null = null) {
    if (app.focused) return app.openWindow(null, { tab: 'home' });
    if (mode) this.mode = mode;
    await app.setView('home');
    // Sijil opens where it was left (3.18), Home included.
    app.settings.last_tab = 'home';
    PATCH('/api/settings', { last_tab: 'home' }).catch(() => {});
    return this.enter();
  }

  setMode(mode: HomeMode) {
    this.mode = mode;
    return this.enter();
  }

  private enter() {
    if (this.mode === 'tokens') return tokens.show('all');
    return this.mode === 'activity' ? dashboard.show('all') : this.load();
  }

  async load({ quiet = false } = {}) {
    const ticket = ++this.ticket;
    if (!quiet && !this.data) this.loading = true;
    try {
      const data = await GET('/api/home');
      if (ticket !== this.ticket) return;
      this.data = data;
      this.morning = data.morning || null;
      if (this.morning?.ask && !document.hidden) this.write();
    } catch (error) { if (!quiet) app.fail(error); }
    finally { if (ticket === this.ticket) this.loading = false; }
  }

  /** Have the day's words written: once by itself, `again` on a click. */
  async write(again = false) {
    if (this.writing) return;
    this.writing = true;
    try {
      this.morning = (await POST('/api/morning', { again })).morning;
    } catch (error) { if (again) app.fail(error); }
    finally { this.writing = false; }
  }
}

export const home = new Home();
