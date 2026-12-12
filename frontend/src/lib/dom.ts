/* DOM helpers shared by the floating pieces. */

import type { Anchor } from './types';

/**
 * Place a floating menu once it is drawn, from its real size: under (or
 * beside) what opened it, over it when there is no room below, else as low as
 * fits - never past an edge, and scrolling when taller than the window.
 *
 * The layout size (`offsetWidth/Height`), never `getBoundingClientRect()`:
 * the pop animation scales the menu while it runs. And never a transform to
 * flip it up - an animation with `fill-mode: both` overrides an inline one,
 * which is how 2.6.1's tall note menu ran off the bottom of the window.
 */
export function fitMenu(el: HTMLElement, a: Anchor) {
  const pad = 6;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  el.style.maxHeight = `${vh - pad * 2}px`;
  el.style.overflowY = 'auto';
  const width = el.offsetWidth;
  const height = el.offsetHeight;
  const gap = a.alignRight ? 6 : 0;
  const x = Math.max(pad, Math.min(a.alignRight ? a.right - width : a.left, vw - width - pad));
  let y = a.bottom + gap;
  if (y + height > vh - pad) {
    const above = a.top - gap - height;
    y = above >= pad ? above : Math.max(pad, vh - pad - height);
  }
  el.style.left = `${x}px`;
  el.style.top = `${y}px`;
  el.style.visibility = 'visible';
}

/** Move an element to <body>, so no ancestor's transform or overflow can
 *  clip or offset a `position: fixed` surface. */
export function portal(node: HTMLElement) {
  document.body.appendChild(node);
  return { destroy() { node.remove(); } };
}

/** Focus an element once it is in the page - `use:autofocus`, or
 *  `use:autofocus={'select'}` to select a box's text as well. */
export function autofocus(node: HTMLElement, mode: 'focus' | 'select' = 'focus') {
  requestAnimationFrame(() => {
    node.focus();
    if (mode === 'select' && node instanceof HTMLInputElement) node.select();
  });
}

/** Whether a key event came from something the user is typing into. */
export function isTyping(event: Event): boolean {
  const t = event.target as HTMLElement | null;
  if (!t) return false;
  return /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable;
}

/** Inside a CodeMirror editor (any of them). */
export function inEditorEl(event: Event): boolean {
  return !!(event.target as HTMLElement | null)?.closest?.('.cm-editor');
}

/** Typing text - a box with words in it, not a switch or a list. Ctrl+A
 *  belongs to the first; on the others the browser selects the whole window. */
export function isTextBox(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  if (el.tagName === 'TEXTAREA' || el.isContentEditable) return true;
  return el instanceof HTMLInputElement && !/^(checkbox|radio|range|button|submit|color|file)$/.test(el.type);
}
