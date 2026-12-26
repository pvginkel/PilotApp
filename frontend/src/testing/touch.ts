/**
 * A finger on the page, through the browser's own input, where `userEvent` and a locator's `click()`
 * have the mouse alone: a touch pans what scrolls under it, and a tap is a touch's click.
 */

import { commands, type Locator } from 'vitest/browser';
import { boxOf } from '@/testing/boxes';
import type { Point } from '@/testing/commands';

/**
 * A tap at a place, whatever stands there, which is over once this answers: its click comes when the
 * finger is up, and the browser shows the press for a moment after that, by which time a test may
 * have moved on.
 */
export async function tap(at: Point): Promise<void> {
  const clicked = new Promise((done) => window.addEventListener('click', done, { capture: true, once: true }));
  await commands.finger([at]);
  await clicked;
  while (document.querySelector(':active') !== null) await new Promise(requestAnimationFrame);
}

/** A tap on the middle of an element. */
export function tapOn(part: Locator): Promise<void> {
  const { left, top, width, height } = boxOf(part);
  return tap({ x: left + width / 2, y: top + height / 2 });
}

/** How many moves a finger's pan has. */
const MOVES = 10;

/**
 * A finger's pan from a place, `by` pixels across and down: what scrolls under it follows, less some 15
 * pixels in which the browser tells a pan from a tap, and stands where the finger left it. From the
 * window's edge it is the edge's swipe.
 */
export async function pan(from: Point, by: Point): Promise<void> {
  const way = Array.from({ length: MOVES + 1 }, (_, move) => ({ x: from.x + (by.x * move) / MOVES, y: from.y + (by.y * move) / MOVES }));
  await commands.finger(way);
}
