/* A clock that ticks every 30 seconds. Relative times read `clock.now`, so
 * "just now" turns into "3m ago" on screen without anything else changing -
 * with Date.now() nothing re-rendered and "just now" stayed forever. */

class Clock {
  now = $state(Date.now());

  constructor() {
    setInterval(() => { this.now = Date.now(); }, 30_000);
  }
}

export const clock = new Clock();
