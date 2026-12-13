/**
 * The page's clipboard, for a spec of a copy button: `allowClipboard` before the page copies, then
 * `copied` reads what it holds, as text, and `copiedHtml` as HTML; `expectCopied` waits for a copy
 * button's answer, the check in the success green and the toast (F187.3). A page given no
 * permission is refused the copy by the browser itself.
 */

import { expect, type BrowserContext, type Locator, type Page } from '@playwright/test';
import { cssColour } from './contrast';

export async function allowClipboard(context: BrowserContext): Promise<void> {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
}

export function copied(page: Page): Promise<string> {
  return page.evaluate(() => navigator.clipboard.readText());
}

export function copiedHtml(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const [item] = await navigator.clipboard.read();
    return (await item!.getType('text/html')).text();
  });
}

/** `button` copied: its check in the success green, and the toast saying `words`. */
export async function expectCopied(page: Page, button: Locator, words: string): Promise<void> {
  await expect(button).toHaveAttribute('data-copy-state', 'success');
  await expect(button.locator('.lucide-check')).toHaveCSS('color', await cssColour(page, 'hsl(var(--success))'));
  const toast = page.getByTestId('app-shell.toast.item');
  await expect(toast).toContainText(words);
  await expect(toast).toHaveAttribute('data-toast-type', 'success');
}
