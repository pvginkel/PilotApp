/**
 * Where a jump lands: how far under a scroll view's top a part of it stands, and the scroll margins
 * a jump leaves above its goal (timeline.css), whatever the surface: the timeline, a document's
 * view and a draft's tab.
 */

import { expect, type Locator } from '@playwright/test';

/** Left above an item a jump goes to, clear of the timeline's urgent banner (`.item`, `.prompt`). */
export const ITEM_MARGIN = 80;

/** Left above a block a jump goes to, or above its own section's heading where it has one (`.block`). */
export const BLOCK_MARGIN = 90;

/**
 * Ends the flash a jump gave `part`, which the page ends by itself two seconds later: the browser
 * runs the flash's animation to its end at once, and the page hears its end as it hears any.
 */
export async function endFlash(part: Locator): Promise<void> {
  await part.evaluate((element) => {
    for (const each of element.getAnimations()) if ((each as CSSAnimation).animationName === 'jump') each.finish();
  });
  await expect(part).not.toHaveClass(/\bflash\b/);
}

/** How far under the top of the scroll view `view` the top of `part` stands, in whole pixels. */
export async function topUnder(view: Locator, part: Locator): Promise<number> {
  const [outer, inner] = await Promise.all([view.boundingBox(), part.boundingBox()]);
  return Math.round(inner!.y - outer!.y);
}
