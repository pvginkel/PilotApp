/**
 * The narrow width (F98.2): a window from 744 px and below 1200 px on a screen that is no phone's
 * (use-phone.ts), the wide layout but for the project list, a drawer opened from the top bar. A
 * phone, on its side too, is never at the narrow width.
 */

import { useSyncExternalStore } from 'react';

const narrow = window.matchMedia(
  '(not ((max-width: 743px) or (max-device-width: 599px) or (max-device-height: 599px))) and (width < 1200px)',
);

function subscribe(listener: () => void): () => void {
  narrow.addEventListener('change', listener);
  return () => narrow.removeEventListener('change', listener);
}

export function useNarrow(): boolean {
  return useSyncExternalStore(subscribe, () => narrow.matches);
}
