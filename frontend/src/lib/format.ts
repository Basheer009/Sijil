/* Numbers, sizes and dates as the app writes them. */

import { blockDir, localMidnight } from './render';
import { clock } from './clock.svelte';

/** "tide_pool" -> "TP", "WebShop" -> "WS", "API" -> "AP": a badge, not a
 *  logo - two letters that tell projects apart at a glance. */
export function initials(name: string | null | undefined): string {
  const text = String(name || '').trim();
  const words = text.split(/[\s_\-.]+/).filter(Boolean);
  if (words.length > 1) return (words[0][0] + words[1][0]).toUpperCase();
  const caps = text.match(/[A-Z]/g) || [];
  if (caps.length > 1 && caps.length < text.length) return (caps[0] + caps[1]).toUpperCase();
  return text.slice(0, 2).toUpperCase();
}

export function dirOf(text: string | null | undefined): 'ltr' | 'rtl' {
  return text ? blockDir(String(text).slice(0, 400)) : 'ltr';
}

export function fmtNum(n: number | null | undefined): string { return (n ?? 0).toLocaleString(); }

export function fmtBytes(bytes: number | null | undefined): string {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** i).toFixed(i ? 1 : 0)} ${units[i]}`;
}

export function fmtChars(n: number | null | undefined): string {
  const v = n || 0;
  return v >= 1000 ? `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k` : String(v);
}

/** Tokens: 940, 51k, 6.3M, 2.41B. */
export function fmtTokens(n: number | null | undefined): string {
  const v = n || 0;
  for (const [size, unit] of [[1e9, 'B'], [1e6, 'M'], [1e3, 'k']] as [number, string][]) {
    // 999,700 is 1M, not 1000k.
    if (v >= size * 0.9995) {
      const x = v / size;
      return `${x < 10 && unit !== 'k' ? x.toFixed(unit === 'B' ? 2 : 1) : x < 10 ? x.toFixed(1) : fmtNum(Math.round(x))}${unit}`;
    }
  }
  return String(Math.round(v));
}

export function fmtUsd(n: number | null | undefined): string {
  const v = n || 0;
  if (v > 0 && v < 0.01) return 'under $0.01';
  return v < 10 ? `$${v.toFixed(2)}` : `$${fmtNum(Math.round(v))}`;
}

/** Relative while recent, a date after that. Reads the ticking `clock`, so
 *  every "just now" on screen ages by itself. Hours are "3h ago", never a
 *  clock time: "03:02" between "4m ago" and "2d ago" read as no age at all.
 *  A place that wants the time of day uses `fmtTime`. */
export function fmtDate(seconds: number | null | undefined): string {
  if (!seconds) return '';
  const date = new Date(seconds * 1000);
  const mins = (clock.now - date.getTime()) / 60000;
  if (mins < 1) return 'just now';
  if (mins < 60) return `${Math.floor(mins)}m ago`;
  if (mins < 60 * 24) return `${Math.floor(mins / 60)}h ago`;
  const days = Math.round((+localMidnight(new Date(clock.now)) - +localMidnight(date)) / 86400000);
  if (days === 1) return 'yesterday';
  if (days < 7) return `${days}d ago`;
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleDateString([], { day: 'numeric', month: 'short', year: sameYear ? undefined : '2-digit' });
}

export function fmtTime(seconds: number | null | undefined): string {
  return seconds ? new Date(seconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
}

export function fmtFull(seconds: number | null | undefined): string {
  return seconds ? new Date(seconds * 1000).toLocaleString() : '—';
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${fmtNum(n)} ${n === 1 ? one : many}`;
}

/** The last part of a path: a file's or a folder's own name. */
export function shortPath(name: string | null | undefined): string {
  const parts = String(name || '').split(/[\\/]/).filter(Boolean);
  return parts.length ? parts[parts.length - 1] : String(name || '');
}

/** `claude-opus-5-5` reads as Opus 5.5, `claude-haiku-4-5-20251001` as Haiku 4.5
 *  (3.4; here since 3.6, for the Dashboard too). */
export function modelName(id: string): string {
  const parts = (id || '').replace(/^claude-/, '').split('-').filter(p => !/^\d{8}$/.test(p));
  if (!parts.length || !parts[0]) return id || '';
  const family = parts[0][0].toUpperCase() + parts[0].slice(1);
  return parts.length > 1 ? `${family} ${parts.slice(1).join('.')}` : family;
}
