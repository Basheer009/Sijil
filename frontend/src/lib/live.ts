/* What an open Claude Code session is doing (3.18). Claude Code's file for a
 * running session says `busy`, `idle` - or `waiting`, with `waitingFor`
 * ("permission prompt"), while it waits on a question to the user. Until 3.18
 * Sijil read anything not busy as idle, so a session asking leave looked
 * done. Every place that shows a session's state asks here. */

export type LiveState = 'asks' | 'busy' | 'idle';

export interface LiveLike { status?: string; waiting_for?: string }

export function liveState(x: LiveLike): LiveState {
  return x.status === 'waiting' ? 'asks' : x.status === 'busy' ? 'busy' : 'idle';
}

/** The word on a row: "needs you", "working", "idle". */
export function liveWord(x: LiveLike): string {
  const s = liveState(x);
  return s === 'asks' ? 'needs you' : s === 'busy' ? 'working' : 'idle';
}

/** A sentence for a tooltip: what it waits on, in Claude Code's words. */
export function liveSentence(x: LiveLike): string {
  const s = liveState(x);
  if (s === 'asks') return x.waiting_for ? `Waiting for you - a ${x.waiting_for}` : 'Waiting for you';
  return s === 'busy' ? 'Working' : 'Idle - your turn';
}

/** The state of several sessions at once (a project's): the most urgent. */
export function mostUrgent(xs: LiveLike[]): LiveState | null {
  if (!xs.length) return null;
  if (xs.some(x => liveState(x) === 'asks')) return 'asks';
  return xs.some(x => liveState(x) === 'busy') ? 'busy' : 'idle';
}
