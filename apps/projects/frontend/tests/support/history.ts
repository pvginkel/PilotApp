/** The browser's history, which is the shell's. */

import type { Page } from '@playwright/test';
import { shellHeard, topPage } from './framed-page';

/** How many entries the tab has, with every move that the app has made. */
export async function historyLength(page: Page): Promise<number> {
  await shellHeard(page);
  return topPage(page).evaluate(() => history.length);
}

/** Types `hash` behind the address that the tab is at, with no load of the page: an entry more. */
export async function typeHash(page: Page, hash: string): Promise<void> {
  await shellHeard(page);
  await topPage(page).evaluate((typed) => (location.hash = typed), hash);
}
