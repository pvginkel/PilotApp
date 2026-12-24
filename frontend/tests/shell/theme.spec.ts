/**
 * The theme (F109): a theme chosen in the profile menu holding over the OS's and remembered in the
 * browser over a reload (F133). Its dividers and its fields' edge (mockup M3) are
 * src/styles/app-theme.browser.test.tsx's. System, each theme
 * over each of the OS's, and the tint a chosen one paints a phone's browser bar in are
 * theme.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';

test.describe('The theme', () => {
  test('Light holds where the OS is dark, over the template’s tokens too, and is remembered', { tag: '@core' }, async ({ page, people, shell }) => {
    await page.emulateMedia({ colorScheme: 'dark' });
    await people.signIn();
    await shell.open();
    const html = page.locator('html');
    await expect(html).toHaveAttribute('data-theme', 'dark');

    await shell.user.click();
    await shell.theme.selectOption('light');

    await expect(html).toHaveAttribute('data-theme', 'light');
    await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(255, 255, 255)');
    // A token index.css sets in its prefers-color-scheme block, and the mockup never had.
    const secondary = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--secondary').trim());
    expect(secondary).toBe('220 15% 96%');
    expect(await page.evaluate(() => JSON.parse(localStorage.getItem('pilot')!).theme)).toBe('light');

    await shell.open();
    await expect(html).toHaveAttribute('data-theme', 'light');
    await shell.user.click();
    await expect(shell.theme).toHaveValue('light');
  });
});
