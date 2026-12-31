/**
 * What the shell tells each app's page, with the real shell and the tests' tiny app in its frames: who is signed in, and
 * the theme and the size of the UI, which the page has before anybody sees it, and hears of each change of, the system's
 * theme too. A change that comes before the page has its answer is pilot-core-frame's connect.test.ts's.
 */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import type { FramesPage } from '../support/page-objects/frames-page';

/** From here on each load of the page keeps, on its root, how a frame's page looked each time that the frame came in sight. */
async function keepFirstSights(page: Page): Promise<void> {
  await page.addInitScript(() => {
    if (window.parent !== window) return;
    new MutationObserver((changes) => {
      for (const { target, oldValue } of changes) {
        if (!(target instanceof HTMLIFrameElement) || !oldValue?.includes('opening') || target.classList.contains('opening')) continue;
        const { dataset, style } = target.contentDocument!.documentElement;
        const root = document.documentElement;
        root.dataset.sights = `${root.dataset.sights ?? ''}${target.title}: ${dataset.theme} ${style.getPropertyValue('--zoom')}; `;
      }
    }).observe(document, { attributes: true, attributeOldValue: true, attributeFilter: ['class'], subtree: true });
  });
}

/** The theme and the zoom that an app's page stands in now. */
const looksOf = (apps: FramesPage, app: 'harbour' | 'lighthouse') =>
  apps[app].inside.locator(':root').evaluate(({ dataset, style }: HTMLElement) => `${dataset.theme} ${style.getPropertyValue('--zoom')}`);

test('the theme and the size are an app’s page’s before anybody sees it, and at each change, out of view too', { tag: ['@core', '@platform'] }, async ({ page, people, shell, apps }) => {
  await keepFirstSights(page);
  await page.emulateMedia({ colorScheme: 'dark' });
  await people.signIn();
  await page.goto('/logo.png');
  await page.evaluate(() => localStorage.setItem('pilot.shell', JSON.stringify({ theme: 'system', size: 4 })));
  await shell.open('/harbour');
  await expect(apps.harbour.name).toBeVisible();
  await expect(page.locator(':root')).toHaveAttribute('data-sights', 'Harbour: dark 1.1; ');
  await expect(apps.harbour.look).toHaveText('dark at 1.1 at first');

  await apps.entry('Lighthouse').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await expect(page.locator(':root')).toHaveAttribute('data-sights', 'Harbour: dark 1.1; Lighthouse: dark 1.1; ');
  await page.emulateMedia({ colorScheme: 'light' });
  for (const app of ['harbour', 'lighthouse'] as const) await expect.poll(() => looksOf(apps, app)).toBe('light 1.1');
  await shell.user.click();
  await shell.theme.selectOption('dark');
  await shell.size.fill('1');
  for (const app of ['harbour', 'lighthouse'] as const) await expect.poll(() => looksOf(apps, app)).toBe('dark 1');
});

test('where nobody has picked a size, a frame takes the one of its window as the shell does', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await expect.poll(() => looksOf(apps, 'harbour')).toBe('light 1');
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => looksOf(apps, 'harbour')).toBe(`light ${32 / 30}`);
});

test('who is signed in is an app’s to know, and it hears where Core says something else of them', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  const subject = randomUUID();
  await page.clock.install();
  const { handle, avatar_slot: slot } = await people.signIn({ subject, name: 'Ada Example' });
  await shell.open('/harbour');
  await expect(apps.harbour.person).toHaveText(`Ada Example, @${handle}, AE in ${slot}`);

  // The page reads the person again as it comes back into view after a while.
  await people.firstSignIn({ subject, name: 'Ada of the Harbour' });
  await page.clock.fastForward(6 * 60_000);
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })));
  await expect(apps.harbour.person).toContainText(`Ada of the Harbour, @${handle}`);
});
