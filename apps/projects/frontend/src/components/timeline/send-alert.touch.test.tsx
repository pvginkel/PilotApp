/** Pilot's alert under a finger on a phone (F168.6): one line, cut with an ellipsis, which a tap opens and closes. */

import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { alertIn, GEAR } from '@/testing/alert';
import { boxOf } from 'pilot-ui/testing/boxes';
import { documentOf, sheetOf } from '@/testing/sheet';
import { tap } from 'pilot-ui/testing/touch';

test('is one line, cut with an ellipsis, with a chevron; a tap opens and closes it, and it is closed each time the document opens', async () => {
  await page.viewport(390, 844);
  const opened = async () => {
    const { screen, root } = await sheetOf({ data: documentOf(GEAR), view: true });
    return { screen, alert: alertIn(root) };
  };
  const tapOn = (part: Locator) => {
    const { left, top, width, height } = boxOf(part);
    return tap({ x: left + width / 2, y: top + height / 2 });
  };
  const { screen, alert } = await opened();
  const [first, last] = [alert.paragraphs.first(), alert.paragraphs.last()];
  const cut = () => first.element().scrollWidth > first.element().clientWidth;

  await expect.element(alert.root).toHaveAttribute('data-open', 'false');
  await expect.element(alert.toggle).toHaveAttribute('aria-expanded', 'false');
  const { whiteSpace, textOverflow } = getComputedStyle(first.element());
  expect({ whiteSpace, textOverflow }).toEqual({ whiteSpace: 'nowrap', textOverflow: 'ellipsis' });
  expect(cut()).toBe(true);
  await expect.element(last).not.toBeVisible();
  await expect.element(alert.go).not.toBeVisible();

  await tapOn(first);
  await expect.element(alert.root).toHaveAttribute('data-open', 'true');
  await expect.element(alert.toggle).toHaveAttribute('aria-expanded', 'true');
  await expect.element(last).toBeVisible();
  await expect.element(alert.go).toBeVisible();
  expect(cut()).toBe(false);
  await tapOn(alert.toggle);
  await expect.element(alert.root).toHaveAttribute('data-open', 'false');
  await expect.element(alert.go).not.toBeVisible();

  await tapOn(first);
  await expect.element(alert.root).toHaveAttribute('data-open', 'true');
  await screen.unmount();
  const again = await opened();
  await expect.element(again.alert.root).toHaveAttribute('data-open', 'false');
});
