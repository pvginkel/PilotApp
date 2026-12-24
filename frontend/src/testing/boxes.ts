/** Where a browser test's elements stand and what scrolls them, in the window's pixels as Playwright's `boundingBox()` gives them. */

import type { Locator } from 'vitest/browser';

/** The locator's element's box, which must be one. */
export const boxOf = (locator: Locator): DOMRect => locator.element().getBoundingClientRect();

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

/** The words of each element the locator finds, in order. */
export const textsOf = (locator: Locator): (string | null)[] => locator.elements().map((element) => element.textContent);
