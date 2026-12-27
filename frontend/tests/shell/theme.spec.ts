/**
 * The theme (F109): a theme chosen in the profile menu holding over the OS's and remembered in the
 * browser over a reload (F133). System, each theme over each of the OS's, over the template's tokens
 * too, and the tint a chosen one paints a phone's browser bar in are src/lib/theme.browser.test.tsx's;
 * its dividers and its fields' edge (mockup M3) src/styles/app-theme.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';

test.describe('The theme', () => {
  test('Light chosen in the profile menu holds where the OS is dark, and is remembered', { tag: ['@core', '@persist'] }, async ({ page, people, shell }) => {
    await page.emulateMedia({ colorScheme: 'dark' });
    await people.signIn();
    await shell.open();
    const html = page.locator('html');
    await expect(html).toHaveAttribute('data-theme', 'dark');

    await shell.user.click();
    await shell.theme.selectOption('light');

    await expect(html).toHaveAttribute('data-theme', 'light');
    await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(255, 255, 255)');

    await shell.open();
    await expect(html).toHaveAttribute('data-theme', 'light');
    await shell.user.click();
    await expect(shell.theme).toHaveValue('light');
  });
});
