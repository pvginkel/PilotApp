/** The UI's size as the person picked it (lib/zoom.ts). */

import { onTestFinished } from 'vitest';
import { rememberInBrowser } from '@/lib/browser-state';
import { startSize } from '@/lib/zoom';

/** The page at a step picked, from 0, 97 %, to 4, 110 %, to the test's end; the screen's own again after it. */
export function pickSize(step: number): void {
  const at = (size: number | null) => {
    rememberInBrowser({ size });
    startSize();
  };
  at(step);
  onTestFinished(() => at(null));
}
