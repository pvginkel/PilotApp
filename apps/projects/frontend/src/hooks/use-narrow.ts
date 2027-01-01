/**
 * The narrow width (F98.2): a window from 744 px and below 1200 px on a screen that is no phone's
 * (pilot-ui's use-phone.ts), the wide layout but for the project list, a drawer opened from a project's head. A
 * phone, on its side too, is never at the narrow width.
 */

import { useSyncExternalStore } from 'react';

const NARROW = '(not ((max-width: 743px) or (max-device-width: 599px) or (max-device-height: 599px))) and (width < 1200px)';

let query: MediaQueryList | undefined;
/**
 * The query, made as the frame is first drawn and so after the phone's, which the UI's size goes by (main.tsx):
 * the page tells of its queries in the order they were made, and a window that crosses both has the phone's size
 * before anything is drawn anew.
 */
const narrow = (): MediaQueryList => (query ??= window.matchMedia(NARROW));

function subscribe(listener: () => void): () => void {
  narrow().addEventListener('change', listener);
  return () => narrow().removeEventListener('change', listener);
}

export function useNarrow(): boolean {
  return useSyncExternalStore(subscribe, () => narrow().matches);
}
