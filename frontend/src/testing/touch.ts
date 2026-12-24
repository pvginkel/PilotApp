/** A finger on the page, through the browser's own input, where `userEvent` has the mouse alone: a touch pans what scrolls under it, and a tap is a touch's click. */

import { cdp } from 'vitest/browser';

/** A place in the window, in its pixels. */
export interface Point {
  x: number;
  y: number;
}

const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', ...touchPoints: Point[]) =>
  cdp().send('Input.dispatchTouchEvent', { type, touchPoints });

/** A tap at a place, whatever stands there. */
export async function tap(at: Point): Promise<void> {
  await touch('touchStart', at);
  await touch('touchEnd');
}
