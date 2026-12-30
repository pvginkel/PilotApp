/** A done line's actions on a screen with no hover wider than a phone (F13.8): shown always. Under a mouse they are item.browser.test.tsx's and item-line-acts.browser.test.tsx's. */

import { describe, expect, test } from 'vitest';
import { boxOf } from 'pilot-ui/testing/boxes';
import { lineOf, surveyed, TENT } from '@/testing/item-line';
import { ADA } from '@/testing/on-timeline';
import { done } from '@/testing/timeline';

describe('A done line’s actions, on a screen with no hover wider than a phone', () => {
  test('show always', async () => {
    const at = await lineOf({ ...TENT, done: done({ by: ADA, undo: true }) });

    expect(matchMedia('(hover: hover)').matches).toBe(false);
    await expect.element(at.root).toHaveAttribute('data-state', 'done');
    for (const action of [at.open, at.undo, at.link, at.discuss]) await expect.element(action).toBeVisible();
  });

  test('and a done work item’s Debrief after them', async () => {
    const at = await lineOf(surveyed({ debriefed: true }));

    await expect.element(at.root).toHaveAttribute('data-state', 'done');
    for (const shown of [at.open, at.link, at.discuss, at.debrief]) await expect.element(shown).toBeVisible();
    expect(boxOf(at.discuss).right).toBeCloseTo(boxOf(at.debrief).left, 0);
  });
});
