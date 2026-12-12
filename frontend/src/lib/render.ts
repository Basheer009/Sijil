// Carried over from the v2 app.js as it was; see git history before v3.
// @ts-nocheck - pure string helpers, typed at their call sites.

import { icon } from './icons';

export const ARABIC = /[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]/;
// Box-drawing and heavy rules. Transcripts are full of rendered tables whose
// alignment only survives in a monospace, non-wrapping, LTR-isolated block.
export const BOXART = /[─-╿▀-▟]/;
export const BULLET = /^\s*([-*+•●○◆▪·‣]|\d{1,2}[.)])\s+/;

export function esc(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** Undo esc(). The clipboard wants what was typed, not the entities. */
export function unesc(s) {
  return s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
}

export function escAttr(s) {
  return esc(s).replace(/"/g, '&quot;');
}

export const COPY_ICON = icon('copy', 12, 2);

/**
 * A block of code or a rendered table, with its own copy button.
 *
 * The text rides on the button as a data attribute rather than being read back
 * out of the DOM on click: the <pre> content has been through esc() and had
 * its trailing whitespace trimmed, and what belongs on the clipboard is what
 * was written, character for character.
 */
export function copyButton(raw, what) {
  return '<button type="button" class="copy-btn" data-copy="' + escAttr(raw) + '"' +
    ` title="Copy" aria-label="Copy this ${what}">` + COPY_ICON +
    '<span class="copy-btn-label">Copy</span>' +
    '<span class="copy-btn-done">Copied</span></button>';
}

export function codeBlock(raw, inner) {
  return '<figure class="code-block">' + copyButton(raw, 'block') + '<pre>' + inner + '</pre></figure>';
}

/* ────────────────────────────── pipe tables ─────────────────────────────
 * A markdown table has to become a real <table>. A row alone is not enough to
 * start one - a sentence may contain a pipe - so a table is only recognised by
 * its delimiter row, `|---|:--:|`, which nothing else looks like. */
export const TABLE_ROW = /^\s*\|.*\|\s*$/;
export const TABLE_DIV = /^\s*\|?[\s:|-]*-[-\s:|]*\|?\s*$/;

export function tableCells(line) {
  let row = line.trim();
  if (row.startsWith('|')) row = row.slice(1);
  if (row.endsWith('|')) row = row.slice(0, -1);
  // An escaped pipe is content, not a column break.
  return row.split(/(?<!\\)\|/).map(cell => cell.trim().replace(/\\\|/g, '|'));
}

export function tableAligns(divider) {
  return tableCells(divider).map(cell => {
    const left = cell.startsWith(':');
    const right = cell.endsWith(':');
    if (left && right) return 'center';
    if (right) return 'right';
    return '';
  });
}

export function renderTable(header, aligns, rows, raw) {
  const dir = blockDir([...header, ...rows.flat()].join(' '));
  const cell = (text, tag, i) => {
    const align = aligns[i] ? ` style="text-align:${aligns[i]}"` : '';
    return `<${tag}${align}>${inlineMarkup(text)}</${tag}>`;
  };
  const head = `<thead><tr>${header.map((c, i) => cell(c, 'th', i)).join('')}</tr></thead>`;
  // A short row is padded rather than dropped: losing it loses its data.
  const body = rows.map(row =>
    `<tr>${header.map((_, i) => cell(row[i] ?? '', 'td', i)).join('')}</tr>`).join('');
  return '<figure class="code-block table-block">' + copyButton(raw, 'table') +
    `<div class="table-scroll"><table dir="${dir}">${head}<tbody>${body}</tbody></table></div></figure>`;
}

export const ARABIC_ALL = /[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]/g;
export const LATIN_ALL = /[A-Za-z]/g;

/**
 * Direction of a block: whichever script most of its letters belong to.
 *
 * Not the first strong character. That is the Unicode default and exactly
 * wrong here, where an English paragraph routinely opens with an Arabic label
 * and a first-letter rule set the whole line right-to-left. Code spans are
 * left out: a path says nothing about the sentence's language.
 */
export function blockDir(text) {
  const prose = text.replace(/`[^`]*`/g, ' ');
  const ar = (prose.match(ARABIC_ALL) || []).length;
  const la = (prose.match(LATIN_ALL) || []).length;
  return ar > la ? 'rtl' : 'ltr';
}

/** Inline markup, applied to one line of raw text. */
export function inlineMarkup(raw) {
  // Split on code spans first and only mark up what falls outside them, so a
  // `**` or a URL inside backticks stays literal. No sentinel to collide with.
  const parts = esc(raw).split(/(`[^`]+`)/);
  const isCode = part => part.length > 2 && part.startsWith('`') && part.endsWith('`');
  const out = parts.map(part => {
    if (isCode(part)) {
      // The span itself is the copy target: a button on every inline span
      // would shred the line. This is what makes a cheat sheet usable.
      const body = part.slice(1, -1);
      return '<code class="copyable" data-copy="' + escAttr(unesc(body)) +
        '" title="Click to copy">' + body + '</code>';
    }
    return part
      // ![caption](media:12) - a picture from the Media tab, which a click
      // opens in the viewer. Written by "Copy as markdown" or by pasting an
      // image into a note.
      .replace(/!\[([^\]]*)\]\(media:(\d+)\)/g,
        '<img class="md-media" src="/api/media/$2/file" data-media="$2" alt="$1" title="$1" loading="lazy">')
      // [text](target): a web link opens; a relative one (another .md file)
      // cannot go anywhere from here, so it reads as its text, underlined.
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
        '<a href="$2" target="_blank" rel="noreferrer noopener">$1</a>')
      .replace(/\[([^\]]+)\]\(([^\s)]+)\)/g, '<u class="decoration-dotted" title="$2">$1</u>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>')
      .replace(/(^|[\s(])_([^_]{2,})_/g, '$1<em>$2</em>')
      // A bare URL - but not one already inside the href written above.
      .replace(/(^|[^"=>])(https?:\/\/[^\s<)"']+)/g,
        '$1<a href="$2" target="_blank" rel="noreferrer noopener">$2</a>');
  });
  // A bold that wraps a code span has its two `**` in different parts, so the
  // per-part rule never sees a pair. Leftovers are paired here, in order,
  // across the parts; an odd one out stays as it was typed.
  const loose = [];
  out.forEach((part, i) => {
    if (isCode(parts[i])) return;
    let at = part.indexOf('**');
    while (at !== -1) { loose.push([i, at]); at = part.indexOf('**', at + 2); }
  });
  const usable = loose.length - (loose.length % 2);
  for (let k = usable - 1; k >= 0; k -= 1) {
    const [i, at] = loose[k];
    out[i] = out[i].slice(0, at) + (k % 2 ? '</strong>' : '<strong>') + out[i].slice(at + 2);
  }
  return out.join('');
}

/** Strip the indent every line shares, so transcripts indented by two spaces
 *  do not read as one giant code block. */
export function dedent(text) {
  const lines = text.split('\n').filter(l => l.trim());
  if (!lines.length) return text;
  let min = Infinity;
  for (const line of lines) {
    const indent = line.length - line.trimStart().length;
    if (indent < min) min = indent;
    if (min === 0) break;
  }
  if (!min || min === Infinity) return text;
  return text.split('\n').map(l => l.slice(min)).join('\n');
}

export const RULE = /^(-{3,}|\*{3,}|_{3,}|={3,})\s*$/;

/**
 * Markdown-shaped rendering for responses and notes.
 *
 * Deliberately not a full markdown parser. What has to survive is fenced code,
 * box-drawing tables, pipe tables, lists, headings, rules, quotes, bold,
 * inline code - and mixed Arabic/English, whose direction is set per block.
 */
export function renderBody(text, limit = 0) {
  if (!text) return '';
  let truncated = false;
  if (limit && text.length > limit) {
    text = text.slice(0, limit);
    truncated = true;
  }
  const lines = dedent(text.replace(/\r\n?/g, '\n')).split('\n');
  const out = [];
  let i = 0;

  const flushPara = buf => {
    if (!buf.length) return;
    const dir = blockDir(buf.join('\n'));
    // A line that disagrees with its paragraph gets its own direction, the
    // way a bullet does - an Arabic sentence under an English one.
    const html = buf.map(line => (blockDir(line) !== dir && /\S/.test(line)
      ? `<span class="bidi-line" dir="${blockDir(line)}">${inlineMarkup(line)}</span>`
      : inlineMarkup(line)));
    out.push(`<p dir="${dir}">${html.join('<br>')}</p>`);
    buf.length = 0;
  };

  const para = [];
  while (i < lines.length) {
    const line = lines[i];

    if (/^\s*```/.test(line)) {
      flushPara(para);
      const fence = [];
      i += 1;
      while (i < lines.length && !/^\s*```/.test(lines[i])) fence.push(lines[i++]);
      i += 1;
      const code = fence.join('\n');
      out.push(codeBlock(code, `<code>${esc(code)}</code>`));
      continue;
    }

    if (TABLE_ROW.test(line) && lines[i + 1] !== undefined
        && lines[i + 1].includes('|') && TABLE_DIV.test(lines[i + 1])) {
      flushPara(para);
      const start = i;
      const header = tableCells(line);
      const aligns = tableAligns(lines[i + 1]);
      i += 2;
      const rows = [];
      while (i < lines.length && TABLE_ROW.test(lines[i])) rows.push(tableCells(lines[i++]));
      out.push(renderTable(header, aligns, rows, lines.slice(start, i).join('\n')));
      continue;
    }

    if (BOXART.test(line) || /^ {4,}\S/.test(line)) {
      flushPara(para);
      const block = [];
      while (i < lines.length &&
             (BOXART.test(lines[i]) || /^ {4,}/.test(lines[i]) || !lines[i].trim())) {
        // A blank line only continues the block if more of it follows.
        if (!lines[i].trim() &&
            !(lines[i + 1] && (BOXART.test(lines[i + 1]) || /^ {4,}\S/.test(lines[i + 1])))) break;
        block.push(lines[i++]);
      }
      const boxed = block.join('\n').replace(/\s+$/, '');
      out.push(codeBlock(boxed, esc(boxed)));
      continue;
    }

    // A rule only at column zero and only on a line of its own.
    if (RULE.test(line)) {
      flushPara(para);
      out.push('<hr>');
      i += 1;
      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      flushPara(para);
      const level = heading[1].length;
      const cls = level === 1 ? ' class="h1"' : level === 2 ? ' class="h2"' : '';
      out.push(`<h3${cls} dir="${blockDir(heading[2])}">${inlineMarkup(heading[2])}</h3>`);
      i += 1;
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      flushPara(para);
      const quote = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ''));
      out.push(`<blockquote dir="${blockDir(quote.join(' '))}">${quote.map(inlineMarkup).join('<br>')}</blockquote>`);
      continue;
    }

    if (BULLET.test(line)) {
      flushPara(para);
      const items = [];
      const marks = [];
      while (i < lines.length && BULLET.test(lines[i])) {
        // The marker as typed rides on the item: a selection copied out of
        // the page is turned back into markdown from it (selmd.ts).
        marks.push(lines[i].match(BULLET)[0].replace(/[•●○◆▪·‣]/, '-').replace(/\s+$/, ' '));
        items.push(lines[i].replace(BULLET, ''));
        i += 1;
        // A wrapped continuation line is indented and not itself a bullet.
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !BULLET.test(lines[i])
               && !BOXART.test(lines[i])) {
          items[items.length - 1] += ' ' + lines[i].trim();
          i += 1;
        }
      }
      // Each item decides its own direction too: one Arabic bullet in an
      // English list is an Arabic line, not a reason to flip the other nine.
      const dir = blockDir(items.join(' '));
      // Still one flat list, but drawn the way it was typed: `1.` keeps its
      // number (a `<ul>` drew a bullet), and an indented item sits indented
      // under the one above with a hollow bullet (it sat level with it).
      out.push(`<ul dir="${dir}">${items.map((t, k) => {
        const own = blockDir(t);
        const level = Math.min(4, Math.floor((marks[k].match(/^\s*/)?.[0].length || 0) / 2));
        const num = marks[k].match(/(\d{1,2})[.)]/);
        const cls = [num ? 'is-num' : '', level ? `lv-${level}` : ''].filter(Boolean).join(' ');
        return `<li data-md="${escAttr(marks[k])}"${cls ? ` class="${cls}"` : ''}${num ? ` data-n="${num[1]}"` : ''}`
          + `${own !== dir ? ` dir="${own}"` : ''}>${inlineMarkup(t)}</li>`;
      }).join('')}</ul>`);
      continue;
    }

    if (!line.trim()) { flushPara(para); i += 1; continue; }
    para.push(line);
    i += 1;
  }
  flushPara(para);
  if (truncated) out.push('<p class="text-ink-4">…</p>');
  return out.join('');
}

/* ─────────────────────────────── searching ───────────────────────────────
 * The box is parsed once, here, and the marks, the per-card count and the
 * excerpt windows all read that one list. `db.parse_search()` splits it the
 * same way on the server, which keeps the rows and their marks in step. */

export function searchTerms(raw) {
  const terms = [];
  const re = /"([^"]*)"|(\S+)/g;
  let m;
  while ((m = re.exec(raw || '')) !== null) {
    const quoted = m[1] !== undefined;
    let term = quoted ? m[1] : m[2];
    // `-foo` is why a row is *here*. It is never something to mark.
    if (!quoted && term.startsWith('-') && term.length > 1) continue;
    term = term.trim();
    // One character marks half the alphabet, so a single letter narrows the
    // list without highlighting.
    if (term.length > 1) terms.push(term);
  }
  // Longest first, so `"session sync"` wins the overlap against `sync`.
  return terms.sort((a, b) => b.length - a.length);
}

/** Does the text answer the box (3.13)? Every word somewhere in it, "a
 *  phrase" together, none of the -words - the server's rules, for the lists
 *  the page filters itself: todos, commands, the scratchpad. They took the
 *  whole box as one piece of text, so `sync timer` found only that phrase. */
let _wanted = { q: null, want: [], avoid: [] };
export function matchesQuery(texts, raw) {
  if (_wanted.q !== raw) {
    const want = [], avoid = [];
    const re = /"([^"]*)"|(\S+)/g;
    let m;
    while ((m = re.exec(raw || '')) !== null) {
      const quoted = m[1] !== undefined;
      let term = (quoted ? m[1] : m[2]).trim().toLowerCase();
      let into = want;
      if (!quoted && term.startsWith('-') && term.length > 1) { term = term.slice(1); into = avoid; }
      if (term) into.push(term);
    }
    _wanted = { q: raw, want, avoid };
  }
  const hay = (Array.isArray(texts) ? texts : [texts]).map(s => String(s || '').toLowerCase()).join(String.fromCharCode(10));
  return _wanted.want.every(t => hay.includes(t)) && !_wanted.avoid.some(t => hay.includes(t));
}

export function reEscape(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

export function termsRegex(terms) {
  return terms.length ? new RegExp(`(${terms.map(reEscape).join('|')})`, 'gi') : null;
}

// Module-level, not component state: it is read from inside render helpers,
// and a write to a reactive property there re-triggers the running effect.
let _queryRe = { q: null, re: null };
export function queryRegex(q) {
  if (_queryRe.q !== q) _queryRe = { q, re: termsRegex(searchTerms(q)) };
  return _queryRe.re;
}
// The same, for Search Everywhere's own box.
let _evRe = { q: null, re: null };
/** The same, for Search Everywhere's own box. */
export function evRegex(q) {
  if (_evRe.q !== q) _evRe = { q, re: termsRegex(searchTerms(q)) };
  return _evRe.re;
}

export function countMatches(text, re) {
  if (!re || !text) return 0;
  return (text.match(re) || []).length;
}

/** Mark the terms in already-escaped text, never landing inside an entity. */
export function markEscaped(text, re) {
  if (!re) return text;
  return text.split(/(&[a-zA-Z]+;|&#\d+;)/g)
    .map(part => (part.startsWith('&') ? part : part.replace(re, '<mark class="hit">$1</mark>')))
    .join('');
}

/**
 * Mark the terms in rendered HTML: text only, never inside a tag. Splitting on
 * `<…>` is safe only because the HTML is ours - `renderBody` escapes every `<`
 * in the content - which also keeps a `<mark>` out of `data-copy="…"`.
 */
export function markHtml(html, re) {
  if (!re) return html;
  return html.split(/(<[^>]*>)/g)
    .map(seg => (seg.startsWith('<') ? seg : markEscaped(seg, re)))
    .join('');
}

/**
 * The parts of a body that matched, instead of the first N characters.
 * A collapsed card renders the head of a response, and for a 12 KB answer the
 * hit is almost never there. Returns null when nothing matched.
 */
export function excerptWindows(text, re, pad = 260) {
  if (!re || !text) return null;
  re.lastIndex = 0;
  const spans = [];
  let m;
  while ((m = re.exec(text)) !== null) spans.push([m.index, m.index + m[0].length]);
  re.lastIndex = 0;
  if (!spans.length) return null;
  const windows = [];
  for (const [from, to] of spans) {
    const start = text.lastIndexOf('\n', Math.max(0, from - pad)) + 1;
    let end = text.indexOf('\n', to + pad);
    if (end === -1) end = text.length;
    const last = windows[windows.length - 1];
    if (last && start <= last[1] + 120) last[1] = Math.max(last[1], end);
    else windows.push([start, end]);
  }
  return {
    windows: windows.map(([a, b]) => text.slice(a, b)),
    head: windows[0][0] > 0,
    tail: windows[windows.length - 1][1] < text.length,
  };
}

/* ──────────────────────────────── days ───────────────────────────────────
 * Calendar days, not 24-hour spans. "Yesterday" at 00:30 is the thing you did
 * an hour ago. */

export function localMidnight(date) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

/** A local calendar day as `YYYY-MM-DD` - the shape SQLite's
 *  `date(…, 'localtime')` gives the per-day counts, so the two line up. */
export function dayKey(seconds) {
  const d = new Date((seconds || 0) * 1000);
  const two = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

export function dayLabel(seconds) {
  const date = new Date((seconds || 0) * 1000);
  const days = Math.round((localMidnight(new Date()) - localMidnight(date)) / 86400000);
  const sameYear = date.getFullYear() === new Date().getFullYear();
  const full = date.toLocaleDateString([], {
    weekday: 'long', day: 'numeric', month: 'long', year: sameYear ? undefined : 'numeric',
  });
  if (days <= 0) return { label: 'Today', hint: full };
  if (days === 1) return { label: 'Yesterday', hint: full };
  if (days < 7) return { label: `${days} days ago`, hint: full };
  const weeks = Math.floor(days / 7);
  return { label: full, hint: weeks < 9 ? `${weeks} week${weeks === 1 ? '' : 's'} ago` : '' };
}
