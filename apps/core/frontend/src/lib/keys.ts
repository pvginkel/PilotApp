/**
 * The page's keys (F110): Esc, by the library's order (pilot-ui's escape.ts), and `?`, which opens the list of keys,
 * neither in a text field nor with a modifier held. A person who works in an app has the focus in its frame, whose keys
 * this page doesn't get. So it listens on the frame's window too, where a key comes behind the app's own handlers: one
 * that the app used is the app's, and so what is open in the app closes before what is open here.
 */

import { useEffect, useRef } from 'react';
import { isPageKey, LAYERS } from 'pilot-ui';

/** Where the list of keys stands in Esc's order: over every other dialog. */
export const KEYS_LAYER = LAYERS.dialog + 1;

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

/** Hears, for as long as the page in a frame is there, its keys that are this page's as if they were pressed here. */
export function hearKeysOf(frame: Window): void {
  frame.addEventListener('keydown', passOn);
}

function passOn(event: KeyboardEvent): void {
  if ((event.key !== 'Escape' && event.key !== '?') || event.defaultPrevented || !isPageKey(event)) return;
  document.dispatchEvent(new KeyboardEvent('keydown', { key: event.key, bubbles: true, cancelable: true }));
}
