import type { Page } from '@playwright/test';

/** Counts the clicks that reach the page's document from here on: what it returns answers the count so far. */
export async function heardClicks(page: Page): Promise<() => Promise<number>> {
  await page.evaluate(() => {
    const counter = window as unknown as { heardClicks: number };
    counter.heardClicks = 0;
    document.addEventListener('click', () => (counter.heardClicks += 1));
  });
  return () => page.evaluate(() => (window as unknown as { heardClicks: number }).heardClicks);
}
