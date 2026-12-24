/** A finger on the page, through the browser's own input, where `userEvent` has the mouse alone: a touch pans what scrolls under it, and a tap is a touch's click. */

import { cdp } from 'vitest/browser';

/** A place in the window, in its pixels. */
interface Point {
  x: number;
  y: number;
}

const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', ...touchPoints: Point[]) =>
  cdp().send('Input.dispatchTouchEvent', { type, touchPoints });

/**
 * A tap at a place, whatever stands there, which is over once this answers: its click comes when the
 * finger is up, and the browser shows the press for a moment after that, by which time a test may
 * have moved on.
 */
export async function tap(at: Point): Promise<void> {
  const clicked = new Promise((done) => window.addEventListener('click', done, { capture: true, once: true }));
  await touch('touchStart', at);
  await touch('touchEnd');
  await clicked;
  while (document.querySelector(':active') !== null) await new Promise(requestAnimationFrame);
}
