/* A todo given to Claude (4.0): what the server says of it, in words. The
 * doing is `sijil/runs.py`. */

export type RunState = 'working' | 'asks' | 'answered' | 'failed' | 'stopped' | 'gone';

export interface Run {
  id: number;
  todo_id: number;
  /** What `claude agents` calls it; '' once it was put away. */
  job_id: string;
  session_id: string;
  folder: string;
  mode: 'look' | 'change';
  model: string;
  sent: string;
  worktree: string;
  state: RunState;
  waits: string;
  said: string;
  changes: { path: string; added: number; removed: number; new: boolean }[];
  context: number;
  started_at: number;
  asked_at: number;
  ended_at: number;
}

/** What the sheet is told before anything runs. */
export interface GivePlan {
  folder: string;
  cannot: string;
  /** The projects it can be worked on in, when it has no folder of its own (General). */
  places: { id: number; name: string }[];
  cannot_change: string;
  uncommitted: number;
  words: Record<'look' | 'change', string>;
}

export const atWork = (r?: Run | null) => r?.state === 'working' || r?.state === 'asks';

export const RUN_WORD: Record<RunState, string> = {
  working: 'Claude is working on it', asks: 'Claude needs you', answered: 'Claude answered',
  failed: 'Claude could not do it', stopped: 'Stopped', gone: 'Claude Code lost this one',
};

/** Past this, each further message reads a great deal again. */
export const LONG_CONTEXT = 200_000;
