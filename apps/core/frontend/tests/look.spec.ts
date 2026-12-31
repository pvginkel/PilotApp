/** The page's theme and size, picked in the avatar's menu and kept by its browser (src/lib/look.ts). */

import { expect, test } from './support/fixtures';

test('a theme and a size picked in the avatar’s menu are the page’s at once, and after a reload', { tag: ['@core', '@persist'] }, async ({ page, people, shell }) => {
  const root = page.locator(':root');
  await people.signIn();
  await shell.open();
  await shell.user.click();
  await shell.theme.selectOption('dark');
  await expect(root).toHaveAttribute('data-theme', 'dark');
  await shell.size.focus();
  await page.keyboard.press('End');
  await expect(shell.topBar).toHaveCSS('zoom', '1.1');

  await shell.open();
  await expect(root).toHaveAttribute('data-theme', 'dark');
  await expect(shell.topBar).toHaveCSS('zoom', '1.1');
  await shell.user.click();
  await expect(shell.theme).toHaveValue('dark');
  await expect(shell.size).toHaveValue('4');
});

test('a reload finds the page in the theme and the size kept for it from its first frame on, and what an app keeps beside them is let be', { tag: '@persist' }, async ({ page, people, shell }) => {
  await people.signIn();
  await shell.open();
  const root = page.locator(':root');
  await expect(root).toHaveAttribute('data-theme', 'light');
  await expect(shell.topBar).toHaveCSS('zoom', '1');

  const theirs = JSON.stringify({ theme: 'light', size: 0 });
  await page.evaluate(theirs => {
    localStorage.setItem('pilot', theirs);
    localStorage.setItem('pilot.shell', JSON.stringify({ theme: 'dark', size: 4 }));
  }, theirs);
  // How the root stands once the page has its first element, which no frame has shown yet.
  await page.addInitScript(() => {
    new MutationObserver((_, drawing) => {
      if (!document.querySelector('#root > *')) return;
      drawing.disconnect();
      const { dataset, style } = document.documentElement;
      dataset.first = `${dataset.theme} ${style.getPropertyValue('--zoom')}`;
    }).observe(document, { childList: true, subtree: true });
  });
  await page.reload();

  await expect(root).toHaveAttribute('data-first', 'dark 1.1');
  await expect(shell.topBar).toBeVisible();
  await expect(root).toHaveAttribute('data-theme', 'dark');
  await expect(shell.topBar).toHaveCSS('zoom', '1.1');
  expect(await page.evaluate(() => localStorage.getItem('pilot'))).toBe(theirs);
});
