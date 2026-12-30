/**
 * A done work item's full debrief on a phone (F26.10), a view with an arrow back and no cross: its table fits
 * the screen, a long name cut short, and a tap on a row goes to its section. That it is pushed over the
 * debrief's, and that Back goes through both, is tests/work/full-debrief.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { debriefOf, SECTIONS } from '@/testing/debrief';
import { tap } from 'pilot-ui/testing/touch';

/** A phone's zoom, its page's 32 px to the window's 30. */
const PHONE_ZOOM = 32 / 30;

test('fits its table to a phone’s screen, a long name cut short, and a tap on a row goes to its section; its arrow is back, with no cross', async () => {
  await page.viewport(390, 844);
  const onBack = vi.fn();
  const { title, back, close, body, index, rows, rowNames, sections } = await debriefOf({ full: true, onBack });
  await expect.element(title).toHaveTextContent('Full debrief');
  await expect.element(rows).toHaveLength(SECTIONS.length);
  expect(close.query()).toBeNull();
  await expect.element(back).toHaveAttribute('title', 'Back');

  expect(boxOf(index).right).toBeLessThanOrEqual(boxOf(body).right);
  const long = rowNames.nth(1).element();
  expect(long.scrollWidth).toBeGreaterThan(long.clientWidth);
  const { left, top, width, height } = boxOf(rows.nth(1));
  await tap({ x: left + width / 2, y: top + height / 2 });
  await expect.poll(() => Math.abs(boxOf(sections.nth(1)).top - boxOf(body).top - 8 * PHONE_ZOOM)).toBeLessThanOrEqual(1);

  await back.click();
  expect(onBack).toHaveBeenCalledOnce();
});
