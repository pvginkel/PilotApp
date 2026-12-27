/** Where a browser test's elements stand and what scrolls them, in the window's pixels as Playwright's `boundingBox()` gives them. */

import type { Locator } from 'vitest/browser';

/** The locator's element's box, which must be one, as plain figures: a `DOMRect` has none of its own, so that `toEqual` holds for any two. */
export const boxOf = (locator: Locator): DOMRect => locator.element().getBoundingClientRect().toJSON() as DOMRect;

/** How far the middle of `step` stands under the middle of `scroller`, the box its list scrolls in, in pixels. */
export function underMiddle(scroller: Locator, step: Locator): number {
  const [box, own] = [boxOf(scroller), boxOf(step)];
  return own.top + own.height / 2 - (box.top + box.height / 2);
}

/** How far `scroller` is scrolled, and the furthest it scrolls. */
export function scrolled(scroller: Locator): { top: number; furthest: number } {
  const { scrollTop, scrollHeight, clientHeight } = scroller.element();
  return { top: scrollTop, furthest: scrollHeight - clientHeight };
}

/** How far each edge of `frame` stands from the window's, and how far the page scrolls, in whole pixels: `FILLED` for one that fills the window. */
export function fromTheWindow(frame: Locator): Record<'left' | 'top' | 'right' | 'bottom' | 'across' | 'down', number> {
  const { left, top, right, bottom } = boxOf(frame);
  window.scrollTo(10_000, 10_000);
  const off = (length: number) => Math.abs(Math.round(length));
  return { left: off(left), top: off(top), right: off(right - innerWidth), bottom: off(bottom - innerHeight), across: off(scrollX), down: off(scrollY) };
}

export const FILLED = { left: 0, top: 0, right: 0, bottom: 0, across: 0, down: 0 };

/** The words of each element the locator finds, in order. */
export const textsOf = (locator: Locator): (string | null)[] => locator.elements().map((element) => element.textContent);
