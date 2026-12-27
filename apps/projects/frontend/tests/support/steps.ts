import type { Locator } from '@playwright/test';

/** How far the middle of `step` stands under the middle of `scroller`, the box its list scrolls in, in pixels. */
export async function underMiddle(scroller: Locator, step: Locator): Promise<number> {
  const middle = (locator: Locator) =>
    locator.evaluate((element) => {
      const box = element.getBoundingClientRect();
      return box.top + box.height / 2;
    });
  return (await middle(step)) - (await middle(scroller));
}
