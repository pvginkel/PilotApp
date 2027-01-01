/**
 * The page's theme and size, picked in the avatar's menu and kept by its browser (src/lib/look.ts), also those that it had
 * kept for Pilot before this page was there (src/exceptions/before-the-shell.ts).
 */

import type { Page } from '@playwright/test';
import { expect, test } from './support/fixtures';

/** From the next load on the root has in `data-first` how it stood once the page had its first element, which no frame had shown yet. */
const noteTheFirst = (page: Page) =>
  page.addInitScript(() => {
    new MutationObserver((_, drawing) => {
      if (!document.querySelector('#root > *')) return;
      drawing.disconnect();
      const { dataset, style } = document.documentElement;
      dataset.first = `${dataset.theme} ${style.getPropertyValue('--zoom')}`;
    }).observe(document, { childList: true, subtree: true });
  });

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
  await noteTheFirst(page);
  await page.reload();

  await expect(root).toHaveAttribute('data-first', 'dark 1.1');
  await expect(shell.topBar).toBeVisible();
  await expect(root).toHaveAttribute('data-theme', 'dark');
  await expect(shell.topBar).toHaveCSS('zoom', '1.1');
  expect(await page.evaluate(() => localStorage.getItem('pilot'))).toBe(theirs);
});

test('a browser that had Pilot before this page opens it in the theme and the size that it had, and a pick here leaves what it kept then', { tag: '@persist' }, async ({ page, people, shell }) => {
  await people.signIn();
  const before = JSON.stringify({ theme: 'dark', size: 4, project: 'moss', notificationsOffered: true, subscribedFor: 'ada' });
  // As the page's first load finds it.
  await page.addInitScript((before) => void (localStorage.getItem('pilot') ?? localStorage.setItem('pilot', before)), before);
  await noteTheFirst(page);
  await shell.open();
  const root = page.locator(':root');
  await expect(root).toHaveAttribute('data-first', 'dark 1.1');

  await shell.user.click();
  await shell.theme.selectOption('light');
  await expect(root).toHaveAttribute('data-theme', 'light');
  await page.reload();
  await expect(root).toHaveAttribute('data-first', 'light 1.1');
  const kept = await page.evaluate(() => ['pilot', 'pilot.shell'].map((entry) => localStorage.getItem(entry)));
  expect(kept[0]).toBe(before);
  expect(JSON.parse(kept[1]!)).toEqual({ theme: 'light', size: 4, notificationsOffered: true, subscribedFor: 'ada' });
});
