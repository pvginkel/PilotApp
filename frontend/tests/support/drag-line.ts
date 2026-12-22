import type { Locator, Page } from '@playwright/test';

/** Presses a drag line at its middle and moves it `by` pixels across, rightwards the positive; `drop` false holds it there. */
export async function dragLine(page: Page, line: Locator, by: number, drop = true): Promise<void> {
  const box = (await line.boundingBox())!;
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + by, y, { steps: 4 });
  if (drop) await page.mouse.up();
}
