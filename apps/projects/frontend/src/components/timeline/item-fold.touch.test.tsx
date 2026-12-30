/** An open item's fold under a finger on a phone (F12.3); under a mouse and the keyboard it is item-fold.browser.test.tsx's. */

import { expect, test, vi } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { feedOf } from '@/testing/feed';
import { item, prose, timeline } from '@/testing/timeline';
import { tap } from 'pilot-ui/testing/touch';
import { writes } from '@/testing/writes';

const LONG = Array.from({ length: 12 }, (_, index) => `Paragraph ${index + 1}: tie the tent down before the wind turns.`).join('\n\n');
const storm = item({ kind: 'notice', title: 'Storm tonight', body: [prose(LONG)] });

/** A finger's tap on the middle of an element. */
function tapOn(part: Locator): Promise<void> {
  const { left, top, width, height } = boxOf(part);
  return tap({ x: left + width / 2, y: top + height / 2 });
}

test('a tap on the kind folds it and a tap on it unfolds it, as off a phone', async () => {
  await page.viewport(390, 844);
  const press = { fold: vi.fn(() => Promise.resolve()), unfold: vi.fn(() => Promise.resolve()) };
  const { item: box, scrollTo, redraw } = await feedOf({ data: timeline([storm]), writes: writes(press) });
  const root = box(storm.id);
  const whole = boxOf(root).height;
  // Taller than the window, and the timeline opens at its end.
  await scrollTo(0);

  await tapOn(root.getByTestId('timeline.item.kind'));
  expect(press.fold.mock.calls).toEqual([[storm.id]]);
  await redraw({ data: timeline([{ ...storm, folded: true }]) });
  await expect.element(root).toHaveAttribute('data-folded', 'true');
  await expect.element(root.getByTestId('timeline.item.fold')).toHaveAttribute('inert', '');
  expect(boxOf(root).height).toBeLessThan(whole / 2);

  await tapOn(root);
  expect(press.unfold.mock.calls).toEqual([[storm.id]]);
  await redraw({ data: timeline([storm]) });
  await expect.element(root).toHaveAttribute('data-folded', 'false');
  expect(boxOf(root).height).toBe(whole);
});
