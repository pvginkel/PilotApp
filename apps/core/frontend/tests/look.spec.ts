/** The page's theme and size, which its browser keeps (src/lib/look.ts). */

import { expect, test } from './support/fixtures';

test('a reload finds the page in the theme and the size kept for it from its first frame on, and what an app keeps beside them is let be', { tag: '@persist' }, async ({ page }) => {
  await page.goto('/');
  const root = page.locator(':root');
  await expect(root).toHaveAttribute('data-theme', 'light');
  await expect(root).toHaveCSS('zoom', '1');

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
      dataset.first = `${dataset.theme} ${style.zoom}`;
    }).observe(document, { childList: true, subtree: true });
  });
  await page.reload();

  await expect(root).toHaveAttribute('data-first', 'dark 1.1');
  await expect(page.getByRole('heading')).toHaveText('Core');
  await expect(root).toHaveAttribute('data-theme', 'dark');
  await expect(root).toHaveCSS('zoom', '1.1');
  expect(await page.evaluate(() => localStorage.getItem('pilot'))).toBe(theirs);
});
