/* The contract between the shell and the screens.
 *
 * The shell (rail, header, tabs, keys, menus, sheets) knows no screen by
 * name. Each screen registers what it is - a tab of a place, a view of its
 * own, a kind of item that can be opened, a sheet - from its own module, and
 * `screens/index.ts` imports every screen once. Adding a screen touches that
 * one line and nothing else in the shell. */

import type { Component } from 'svelte';

export interface TabDef {
  key: string;
  /** Left to right. Responses 10, Docs 20, Notes 30, Todos 40, Media 50,
   *  Scratchpad 60, claude-mem 70. */
  order: number;
  icon: string | (() => string);
  label: string | (() => string);
  hint: string | (() => string);
  /** The badge on the tab, or nothing. */
  count?: () => number | string | null | undefined;
  /** Whether the place on screen has this tab. `pid` 0 is General. */
  visible?: (pid: number) => boolean;
  component: Component;
  /** The tab came into view, or its place changed while it was showing. */
  load: () => unknown;
  /** About to leave the tab, or the place: save whatever is being typed. */
  leave?: () => unknown;
  /** The place changed - drop what belonged to the old one. Called before
   *  `load`, for every tab, so a tab not on screen is not left stale. */
  reset?: (pid: number) => void;
  /** The header box: its placeholder, and what typing in it does. */
  placeholder?: () => string;
  onSearch?: (q: string) => unknown;
  onSearchEnter?: (e: KeyboardEvent) => unknown;
  /** A key nothing global took, while this tab is showing and no sheet is
   *  open. Return true to say it was handled. */
  onKey?: (e: KeyboardEvent, typing: boolean) => boolean | void;
  /** The N key: a new thing of this tab's kind. */
  newItem?: () => unknown;
  /** Show the reading-width control in the header for this tab. */
  widthControl?: boolean;
  /** Where the search box is among the hits it steps through (Enter, F3),
   *  for the "3/17" beside it - or null when this tab does not step. */
  hits?: () => { pos: number; count: number } | null;
}

export interface ViewDef {
  key: string;
  component: Component;
  /** Drawn in the header in place of the place's name and tabs. */
  header?: Component;
  /** Drawn in the header's second row, where a place has its tabs - level
   *  with the search box (the Library's "Split on" bar). */
  bar?: Component;
  placeholder?: () => string;
  onSearch?: (q: string) => unknown;
  onKey?: (e: KeyboardEvent, typing: boolean) => boolean | void;
  leave?: () => unknown;
  widthControl?: boolean;
  onSearchEnter?: (e: KeyboardEvent) => unknown;
  hits?: () => { pos: number; count: number } | null;
  /** No header at all (the Dashboard draws its own). */
  bare?: boolean;
}

/** Something that can be opened by kind - from a search, a link, a toast. */
export interface KindDef {
  kind: string;
  /** Open it where it lives. `item` carries at least `id` and `project_id`. */
  reveal: (item: any, q?: string) => unknown;
  /** Its own windowed place, when it has one; null keeps it in this window
   *  (the Library belongs to no place). */
  placeOf?: (item: any) => number | null;
}

export interface SheetDef {
  kind: string;
  component: Component<any>;
  /** Esc closes it (default). A sheet with layers of its own handles Esc
   *  itself and returns true from `onEscape` while it has one to close. */
  onEscape?: () => boolean;
}

/** A section of Settings another screen brings (3.16: Claude Code's own
 *  settings). `component` is given `place` - This project is chosen - and
 *  `props`. */
export interface SettingsPanelDef {
  key: string;
  /** The heading it sits under in the list of sections. */
  group: string;
  label: string;
  icon: string;
  blurb: string;
  /** The blurb under This project. */
  here?: string;
  /** Whether a project can have its own. */
  perProject: boolean;
  component: Component<any>;
  props?: Record<string, unknown>;
}

/** Pieces a screen adds to the shell's own regions. */
export type SlotName = 'rail-library' | 'overlay';

export const tabs = new Map<string, TabDef>();
export const views = new Map<string, ViewDef>();
export const kinds = new Map<string, KindDef>();
export const sheets = new Map<string, SheetDef>();
export const settingsPanels = new Map<string, SettingsPanelDef>();
export const slots = new Map<SlotName, Component[]>();

export function registerTab(def: TabDef) { tabs.set(def.key, def); }
export function registerView(def: ViewDef) { views.set(def.key, def); }
export function registerKind(def: KindDef) { kinds.set(def.kind, def); }
export function registerSheet(def: SheetDef) { sheets.set(def.kind, def); }
export function registerSettingsPanel(def: SettingsPanelDef) { settingsPanels.set(def.key, def); }
export function registerSlot(name: SlotName, component: Component) {
  slots.set(name, [...(slots.get(name) || []), component]);
}

export const text = (v: string | (() => string)) => (typeof v === 'function' ? v() : v);
