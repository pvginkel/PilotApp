/**
 * Where a jump lands: how far under a scroll view's top a part of it stands, and the scroll margins
 * a jump leaves above its goal (timeline.css), whatever the surface: the timeline, a document's
 * view and a draft's tab.
 */

import type { Locator } from '@playwright/test';

/** Left above an item a jump goes to, clear of the timeline's urgent banner (`.item`, `.prompt`). */
export const ITEM_MARGIN = 80;

/** Left above a block a jump goes to, or above its own section's heading where it has one (`.block`). */
export const BLOCK_MARGIN = 90;

/** How far under the top of the scroll view `view` the top of `part` stands, in whole pixels. */
export async function topUnder(view: Locator, part: Locator): Promise<number> {
  const [outer, inner] = await Promise.all([view.boundingBox(), part.boundingBox()]);
  return Math.round(inner!.y - outer!.y);
}
