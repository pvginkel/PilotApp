/**
 * The app's keys (F110), beside the library's Esc (pilot-ui's escape.ts), which closes the top-most open thing
 * in ui-conventions.md's order ("Keys"): where the app's own parts stand in that order, and the find field that
 * hears Esc first (`escapeClears`). `?` is the shell's, which opens its list of keys, and so is an Esc that
 * nothing of the app's took.
 */

import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import { LAYERS } from 'pilot-ui';

/**
 * The app's own parts in Esc's order, among the library's layers. Other's consoles lie under everything, and the
 * dashboard's drawer over them alone (items-drawer.tsx), both under a sheet; a reference's popover lies over the
 * others (reference.tsx).
 */
export const APP_LAYERS = {
  console: LAYERS.sheet - 2,
  drawer: LAYERS.sheet - 1,
  reference: LAYERS.popover + 1,
} as const;

/** The keys of a find field whose Esc clears its text while it has any, before anything behind it hears the key. */
export const escapeClears =
  (text: string, clear: () => void) =>
  (event: ReactKeyboardEvent<HTMLInputElement>): void => {
    if (event.key !== 'Escape' || text === '') return;
    event.preventDefault();
    event.stopPropagation();
    clear();
  };
