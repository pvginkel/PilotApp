/** The UI's size as the person picked it (lib/zoom.ts). */

import { rememberInBrowser } from '@/lib/browser-state';
import { startSize } from '@/lib/zoom';

/** The page at a step picked, from 0, 97 %, to 4, 110 %. */
export function pickSize(size: number): void {
  rememberInBrowser({ size });
  startSize();
}
