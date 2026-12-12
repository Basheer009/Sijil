/* The Claude folders: which of Claude Code's session folders feed which
 * project. Read by the survey (`/api/sessions/survey`), which walks every
 * log - so it is kept between openings of the sheet and re-read only after
 * a sync, or when the user asks for a rescan. */

import { app } from '$lib/app.svelte';
import { GET, PATCH, POST } from '$lib/api';

export interface Workspace {
  cwd: string;
  folder: string;
  label: string;
  project_id: number | null;
  internal: boolean;
  linked: number;
  /** A folder Claude Code was opened in whose logs it has since deleted (it
   *  keeps them 30 days): nothing to sync, but its docs can still be linked. */
  nologs?: boolean;
  stored: number;
  new_responses: number;
  latest: number;
  suggested_name: string;
}

export interface Survey {
  root: string;
  exists: boolean;
  workspaces: Workspace[];
  new_responses: number;
}

class Sessions {
  survey = $state<Survey | null>(null);
  busy = $state(false);

  async load(rescan = false) {
    this.busy = true;
    try {
      this.survey = await GET<Survey>(`/api/sessions/survey${rescan ? '?rescan=true' : ''}`);
    } catch (error) { app.fail(error); } finally { this.busy = false; }
  }

  /** Switch a folder on or off, or send it to another project. Shown at once;
   *  the server's answer only matters when it refuses. */
  async link(w: Workspace, fields: Partial<Pick<Workspace, 'linked' | 'project_id'>>) {
    if (!this.survey) return;
    const next = { ...w, ...fields };
    this.survey = { ...this.survey, workspaces: this.survey.workspaces.map(x => (x.cwd === w.cwd ? next : x)) };
    try {
      await PATCH('/api/sessions/link', { cwd: next.cwd, project_id: next.project_id ?? null, linked: !!next.linked });
    } catch (error) { app.fail(error); }
  }

  async forgetDeletions() {
    if (!confirm('Deleted responses will be filed again on the next sync. Continue?')) return;
    try {
      const result = await POST('/api/sessions/forget-deletions', {});
      app.say(result.forgotten
        ? `${result.forgotten} deleted responses can come back on the next sync.`
        : 'Nothing had been deleted.', 'sage');
    } catch (error) { app.fail(error); }
  }
}

export const sessions = new Sessions();
