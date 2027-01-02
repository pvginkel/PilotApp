/** The page's own clock, which a spec has installed with `page.clock.install()`. */

import type { Page } from '@playwright/test';

/** Stops it where it stands, however long the page takes to hear of it: the date there. From there on it goes as the test says. */
export async function stopClock(page: Page): Promise<number> {
  const date = await page.evaluate(() => new Date().getTime());
  // Playwright refuses to stop the clock at a date that the page is past. So the date stands still before the clock does.
  await page.clock.setFixedTime(date);
  await page.clock.pauseAt(date);
  // The date goes with the clock again.
  await page.clock.setSystemTime(date);
  return date;
}
