/**
 * The page's clipboard, for a spec of a copy button: `allowClipboard` before the page copies, then
 * `copied` reads what it holds, as text; `pressCopy` presses a copy button and sees its answer, the
 * check in the success green and the toast (F187.3). A page given no permission is refused the copy
 * by the browser itself.
 */

import { expect, type BrowserContext, type Locator, type Page } from '@playwright/test';
import { cssColour } from './contrast';
import { AroundPage } from './page-objects/around-page';

export async function allowClipboard(context: BrowserContext): Promise<void> {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
}

export function copied(page: Page): Promise<string> {
  return page.evaluate(() => navigator.clipboard.readText());
}

/** What each copy button showed as its check came: its state, and the check's colour. */
type Checks = WeakMap<Node, { state: string | undefined; colour: string }>;

/**
 * Presses `button`, a copy button, and sees its answer: its check in the success green, and the toast
 * saying `words`. The check stands for a second and a half, which a spec on a busy host can come too
 * late for, so the page notes it as it comes.
 */
export async function pressCopy(page: Page, button: Locator, words: string): Promise<void> {
  const colour = await cssColour(page, 'hsl(var(--success))');
  const checks = await page.evaluateHandle(() => {
    const noted: Checks = new WeakMap();
    new MutationObserver((changes) => {
      for (const { target } of changes) {
        const check = (target as HTMLElement).querySelector('.lucide-check');
        if (check !== null) noted.set(target, { state: (target as HTMLElement).dataset.copyState, colour: getComputedStyle(check).color });
      }
    }).observe(document.body, { subtree: true, attributeFilter: ['data-copy-state'] });
    return noted;
  });
  await button.click();
  await expect.poll(() => button.evaluate((element, noted) => noted.get(element), checks)).toEqual({ state: 'success', colour });
  const toast = new AroundPage(page).toasts;
  await expect(toast).toContainText(words);
  await expect(toast).toHaveAttribute('data-toast-type', 'success');
}
