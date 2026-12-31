/**
 * The app's keys (F110), beside the library's Esc (pilot-ui's escape.ts), which closes the top-most open thing
 * in ui-conventions.md's order ("Keys"): where the app's own parts stand in that order, the find field that
 * hears Esc first (`escapeClears`), and `?`, which opens the keys list, though not in a text field, nor with a
 * modifier held.
 */

import { useEffect, useRef, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import { isPageKey, LAYERS } from 'pilot-ui';

/**
 * The app's own parts in Esc's order, among the library's layers. Other's consoles lie under everything, the
 * dashboard's drawer over them alone (items-drawer.tsx), and the usage ring's popover over both
 * (agents-usage-ring.tsx), all three under a sheet; a reference's popover lies over the others
 * (reference.tsx), and the keys list over every other dialog (keys-list.tsx).
 */
export const APP_LAYERS = {
  console: LAYERS.sheet - 3,
  drawer: LAYERS.sheet - 2,
  usage: LAYERS.sheet - 1,
  reference: LAYERS.popover + 1,
  keys: LAYERS.dialog + 1,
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

/** Listens for `?` while the shell is mounted, which calls `onKeysList`. */
export function useKeysListKey(onKeysList: () => void): void {
  const keysListRef = useRef(onKeysList);
  useEffect(() => {
    keysListRef.current = onKeysList;
  });
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== '?' || !isPageKey(event)) return;
      event.preventDefault();
      keysListRef.current();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, []);
}
