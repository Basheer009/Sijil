// Carried over from the v2 app.js as it was; see git history before v3.
// @ts-nocheck - pure string helpers, typed at their call sites.

export function firstLine(text, limit = 90) {
  for (const raw of String(text || '').split('\n')) {
    const line = raw.trim().replace(/^[#>\-*•●○◆▪·\s]+/, '').trim();
    if (line && /[\p{L}\p{N}]/u.test(line)) {
      return line.length > limit ? `${line.slice(0, limit).trimEnd()}…` : line;
    }
  }
  return '';
}

/** The image in a paste event, if it carries one (a Win+Shift+S capture, an
 *  image copied in a browser, a file copied in Explorer). */
export function pastedImage(event) {
  for (const item of event.clipboardData?.items || []) {
    if (item.kind === 'file' && /^image\//.test(item.type)) return item.getAsFile();
  }
  return null;
}

export function readAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('Could not read that image.'));
    reader.readAsDataURL(file);
  });
}

/** Chromium's clipboard takes PNG only: anything else is redrawn as one. */
export async function toPng(blob) {
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement('canvas');
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  canvas.getContext('2d').drawImage(bitmap, 0, 0);
  return new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
}

export const LINE_TOOLS = {
  sort: { label: 'Sort lines A → Z', run: t => t.split('\n').sort((a, b) => a.localeCompare(b)).join('\n') },
  sortDesc: { label: 'Sort lines Z → A', run: t => t.split('\n').sort((a, b) => b.localeCompare(a)).join('\n') },
  dedupe: { label: 'Remove duplicate lines', run: t => [...new Set(t.split('\n'))].join('\n') },
  blank: { label: 'Remove empty lines', run: t => t.split('\n').filter(l => l.trim()).join('\n') },
  trim: { label: 'Trim trailing spaces', run: t => t.split('\n').map(l => l.replace(/\s+$/, '')).join('\n') },
  upper: { label: 'UPPERCASE', run: t => t.toUpperCase() },
  lower: { label: 'lowercase', run: t => t.toLowerCase() },
};

export function splitSections(body, separator) {
  const sep = (separator || '').trim();
  if (!sep) return [body || ''];
  const out = [[]];
  for (const line of String(body || '').split('\n')) {
    if (line.trim() === sep) out.push([]);
    else out[out.length - 1].push(line);
  }
  return out.map(lines => lines.join('\n').replace(/^\n+|\n+$/g, '')).filter(s => s.trim());
}

/** Lines that look like separators: no letter or digit, repeated. */
export function separatorGuesses(body) {
  const counts = new Map();
  for (const raw of String(body || '').split('\n')) {
    const line = raw.trim();
    if (line.length < 3 || line.length > 40 || /[\p{L}\p{N}]/u.test(line)) continue;
    if (/^[`~]{3}/.test(line) || /^\|/.test(line)) continue;       // fences and tables
    counts.set(line, (counts.get(line) || 0) + 1);
  }
  return [...counts.entries()].filter(([, n]) => n >= 2)
    .sort((a, b) => b[1] - a[1]).slice(0, 4).map(([line, n]) => ({ line, n }));
}
