/* The launch screen. It is plain markup in index.html - up from the first
 * paint, before any script - and this drives it from the sync's progress
 * (`/api/sessions/progress`) and takes it down. */

const el = (name: string) => document.querySelector<HTMLElement>(`[data-splash="${name}"]`);
const root = () => document.getElementById('splash');

let state = { phase: '', done: 0, total: 0, label: '', backfill: false, result: '', leaving: false };

function draw() {
  const s = state;
  let status = 'Opening your notebook';
  let percent = 4;
  if (s.result) { status = s.result; percent = 100; }
  else if (s.phase === 'read' && s.total) {
    status = s.backfill ? 'Reading every session once, for images and whole prompts' : 'Reading Claude sessions';
    percent = Math.round(8 + 80 * s.done / s.total);
  } else if (s.phase === 'file') {
    status = 'Filing new responses';
    percent = Math.round(88 + 12 * (s.total ? s.done / s.total : 0));
  }
  const bar = el('bar');
  if (bar) bar.style.width = `${percent}%`;
  const st = el('status');
  if (st) st.textContent = status;
  const detail = el('detail');
  if (detail) {
    const reading = s.phase === 'read' && s.total && !s.result
      ? `${s.label} · ${s.done.toLocaleString()} of ${s.total.toLocaleString()} sessions` : '';
    detail.textContent = reading;
  }
}

export const splash = {
  version(v: string) { const e = el('version'); if (e) e.textContent = v ? `v${v}` : ''; },

  progress(p: { phase?: string; done?: number; total?: number; label?: string; backfill?: boolean }) {
    if (!p?.phase) return;
    state = { ...state, phase: p.phase, done: p.done || 0, total: p.total || 0, label: p.label || '', backfill: !!p.backfill };
    draw();
  },

  result(text: string) { state = { ...state, result: text }; draw(); },

  /** "Open now" appears once the sync has taken a moment. */
  allowSkip(after: number) {
    setTimeout(() => {
      const skip = el('skip');
      if (!skip || state.result || state.leaving) return;
      skip.hidden = false;
      skip.onclick = () => splash.hide();
    }, after);
  },

  /** Take it down - with a moment for the result line to be read. */
  hide() {
    const r = root();
    if (!r || state.leaving) return;
    state.leaving = true;
    setTimeout(() => {
      r.classList.add('is-leaving');
      setTimeout(() => r.remove(), 320);
    }, state.result ? 650 : 0);
  },
};
