/**
 * The theme (F109): a theme chosen in the profile menu holding over the OS's and remembered in the
 * browser over a reload (F133). The dark theme's dividers stand at 26 % lightness and its fields'
 * edge, a token of its own, at 36 %; the light theme's both at 91 % (mockup M3). System, each theme
 * over each of the OS's, and the tint a chosen one paints a phone's browser bar in are
 * theme.browser.test.tsx's.
 */

import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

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

  test('Dark draws the dividers at 26 % and a field’s edge, a token of its own, at 36 %; Light both at 91 %', async ({
    page,
    people,
    projects,
    timeline,
    chat,
    panel,
  }) => {
    await page.emulateMedia({ colorScheme: 'dark' });
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Contrast'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    const token = (name: string) => page.evaluate((each) => getComputedStyle(document.documentElement).getPropertyValue(each).trim(), name);

    expect(await token('--border')).toBe('216 28% 26%');
    expect(await token('--input')).toBe('216 24% 36%');
    await expect(panel.head).toHaveCSS('border-bottom-color', await cssColour(page, 'hsl(216 28% 26%)'));
    await expect(chat.box).toHaveCSS('border-top-color', await cssColour(page, 'hsl(216 24% 36%)'));

    await page.emulateMedia({ colorScheme: 'light' });
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    expect(await token('--border')).toBe('220 13% 91%');
    expect(await token('--input')).toBe('220 13% 91%');
    await expect(chat.box).toHaveCSS('border-top-color', await cssColour(page, 'hsl(220 13% 91%)'));
  });
});
