/* A selection in rendered text, turned back into markdown.
 *
 * `Selection.toString()` gives the text a reader sees with every marker the
 * renderer drew stripped: a list comes out as bare lines, a heading as a
 * sentence, a code block without its fence. What the user copied out of a
 * response is markdown, so that is what goes on the clipboard, into a note
 * or a todo. The HTML is `renderBody`'s, so only its shapes need knowing. */

const BLOCK = new Set(['P', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'UL', 'OL', 'BLOCKQUOTE', 'FIGURE', 'PRE', 'TABLE', 'HR', 'DIV']);

function inline(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) return node.nodeValue || '';
  if (node.nodeType !== Node.ELEMENT_NODE && node.nodeType !== Node.DOCUMENT_FRAGMENT_NODE) return '';
  const el = node as HTMLElement;
  const inner = () => Array.from(node.childNodes).map(inline).join('');
  switch (el.tagName) {
    case 'BR': return '\n';
    case 'BUTTON': return '';
    case 'STRONG': case 'B': { const t = inner(); return t.trim() ? `**${t}**` : t; }
    case 'EM': case 'I': { const t = inner(); return t.trim() ? `*${t}*` : t; }
    case 'CODE': { const t = el.textContent || ''; return t ? '`' + t + '`' : ''; }
    case 'IMG': return el.dataset.media ? `![${el.getAttribute('alt') || ''}](media:${el.dataset.media})` : '';
    case 'A': {
      const t = inner();
      const href = el.getAttribute('href') || '';
      return !href || t === href ? t : `[${t}](${href})`;
    }
    case 'U': { const t = inner(); return el.title ? `[${t}](${el.title})` : t; }
    default: return inner();
  }
}

function cells(row: Element) {
  return '| ' + Array.from(row.children).map(c => inline(c).replace(/\|/g, '\\|').trim()).join(' | ') + ' |';
}

function table(el: Element): string {
  const rows = Array.from(el.querySelectorAll('tr'));
  if (!rows.length) return '';
  const head = rows[0].querySelector('th') ? rows[0] : null;
  const out = rows.map(cells);
  // A table without its header row is still a table: a pipe table needs a
  // header and a divider, so the first row selected stands in for one.
  out.splice(1, 0, '|' + ' --- |'.repeat(rows[0].children.length));
  if (!head && rows.length === 1) return out[0];
  return out.join('\n');
}

/** Each block of a container, as markdown, in order. */
function blocks(node: Node): string[] {
  const out: string[] = [];
  let run = '';
  const flush = () => { if (run.trim()) out.push(run.trim()); run = ''; };
  for (const child of Array.from(node.childNodes)) {
    const el = child as HTMLElement;
    if (child.nodeType !== Node.ELEMENT_NODE || !BLOCK.has(el.tagName)) { run += inline(child); continue; }
    flush();
    const md = block(el);
    if (md.trim()) out.push(md);
  }
  flush();
  return out;
}

function block(el: HTMLElement): string {
  switch (el.tagName) {
    case 'H1': case 'H2': case 'H3': case 'H4': case 'H5': case 'H6': {
      // renderBody draws every heading as an <h3>, its level in the class.
      const level = el.classList.contains('h1') ? 1 : el.classList.contains('h2') ? 2
        : el.tagName === 'H3' ? 3 : Number(el.tagName[1]);
      return '#'.repeat(level) + ' ' + inline(el).trim();
    }
    case 'UL': case 'OL':
      return Array.from(el.children).filter(li => li.tagName === 'LI').map((li, k) => {
        const mark = (li as HTMLElement).dataset.md || (el.tagName === 'OL' ? `${k + 1}. ` : '- ');
        return mark + inline(li).trim();
      }).join('\n');
    case 'BLOCKQUOTE':
      return inline(el).trim().split('\n').map(line => '> ' + line).join('\n');
    case 'PRE': return '```\n' + (el.textContent || '').replace(/\n$/, '') + '\n```';
    case 'TABLE': return table(el);
    case 'HR': return '---';
    case 'FIGURE': {
      const t = el.querySelector('table');
      if (t) return table(t);
      const pre = el.querySelector('pre');
      return pre ? block(pre) : '';
    }
    case 'P': return inline(el).trim();
    default: return blocks(el).join('\n\n');
  }
}

/**
 * The selection as markdown. A selection inside one block is that block's
 * text with its inline marks - part of one bullet is not a list; one that
 * spans blocks keeps each block's markers.
 */
export function selectionMarkdown(sel: Selection | null): string {
  if (!sel || sel.isCollapsed || !sel.rangeCount) return '';
  const plain = sel.toString();
  try {
    const range = sel.getRangeAt(0);
    const common = range.commonAncestorContainer;
    // Within one run of text there is nothing to mark.
    if (common.nodeType !== Node.ELEMENT_NODE) return plain;
    const at = common as HTMLElement;
    // Inside a code block, the text is the code.
    if (at.closest('pre')) return plain;
    const fragment = range.cloneContents();
    // The shared ancestor is the one thing a fragment leaves out: several
    // items of one list come back as bare <li>s, rows of one table as <tr>s.
    const wrapIn = at.closest('ul, ol, table, blockquote');
    if (wrapIn && (at === wrapIn || ['TBODY', 'THEAD', 'TR'].includes(at.tagName))) {
      const shell = wrapIn.cloneNode(false) as HTMLElement;
      shell.appendChild(fragment);
      return block(shell) || plain;
    }
    const md = blocks(fragment).join('\n\n');
    return md.trim() ? md : plain;
  } catch {
    return plain;
  }
}

/** The selection's own HTML, for a paste into something that renders it. */
export function selectionHtml(sel: Selection | null): string {
  if (!sel || sel.isCollapsed || !sel.rangeCount) return '';
  const box = document.createElement('div');
  box.appendChild(sel.getRangeAt(0).cloneContents());
  box.querySelectorAll('button').forEach(b => b.remove());
  return box.innerHTML;
}
