/* The media screen: the Media tab, the picture viewer, and what other screens
 * ask of them - pasting or dropping a picture anywhere, opening one from a
 * response card, a note, a search hit or the shell's picture menu. */

import { registerKind, registerSheet, registerTab } from '$lib/registry';
import { app } from '$lib/app.svelte';
import Media from './Media.svelte';
import Viewer from './Viewer.svelte';
import { media, mediaMarkdown, type MediaItem } from './store.svelte';

registerTab({
  key: 'media', order: 50, icon: 'image', label: 'Media',
  hint: 'Screenshots and images - pasted, dropped, or shown to Claude',
  count: () => app.overview.summary.media,
  component: Media,
  // The inbox comes with the tab: it is the screenshots folder as it is now.
  load: () => media.load(true),
  reset: () => media.reset(),
  placeholder: () => 'Search captions and prompts…',
  onSearch: () => media.load(),
});

// Opened by kind - a search hit, a link chip, `?open=media:12:3`. The arrows
// walk only that one; from the grid they walk the grid.
registerKind({ kind: 'media', reveal: (item: { id: number }) => media.open(item.id, [item.id]) });

registerSheet({
  kind: 'viewer',
  component: Viewer,
  // Esc un-zooms first; a box being typed in lets go (and saves) before the
  // viewer closes.
  onEscape: () => {
    if (media.mv.zoom) { media.mv.zoom = false; return true; }
    const active = document.activeElement as HTMLElement | null;
    if (active?.closest?.('.viewer') && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName)) active.blur();
    return false;
  },
});

// Returns the pictures it made (each with `created`) - the notes editor
// writes `![title](media:ID)` for what it pasted.
app.provide('uploadImages', (files: Iterable<File | null>, opts: { reveal?: boolean; pid?: number } = {}) => media.upload(files, opts));
// The search box's "Paste an image" and "Add images…": into the place on screen.
app.provide('pasteImage', () => media.pasteImage());
app.provide('addImageFiles', (paths: string[] | null = null) => media.addFiles(paths));
app.provide('openMedia', (id: number, ids: number[] | null = null) => media.open(id, ids));
// `item` a picture (or just `{id}`); with none, `src` is an image's address
// in the page - the window's own right-click menu knows only that.
app.provide('copyMediaPath', (item: { id: number } | null, src = '') => media.copyPath(item, src));
app.provide('copyMediaImage', (item: { id: number }) => media.copyImage(item));
app.provide('copyMediaMarkdown', (item: Partial<MediaItem> & { id: number }) => media.copyMarkdown(item));
app.provide('mediaMarkdown', (item: Partial<MediaItem> & { id: number }) => mediaMarkdown(item));
app.provide('noteFromMedia', (item: Partial<MediaItem> & { id: number }) => media.noteFrom(item));
app.provide('todoFromMedia', (item: Partial<MediaItem> & { id: number }) => media.todoFrom(item));
// For Settings' "Screenshots folder" control: the window's folder dialog.
app.provide('pickScreenshotFolder', () => media.pickFolder());

// The inbox watches whatever folder the setting names - changed here, in
// Settings, or in another window.
app.settingHooks.push((key) => {
  if (key === 'screenshot_inbox' || key === 'screenshots_dir' || key === 'screenshots_cleared_at') {
    media.inbox = [];
    if (media.onScreen()) media.loadInbox();
  }
});
