/**
 * The toasts that the apps raise, which the shell draws, with the real shell and the tests' tiny app in its frames: a
 * hidden app's too, one in the place of the app's last of the same name, and an error's detail where Core lets the page
 * show it. How a toast looks is pilot-ui's toast.browser.test.tsx's, and what its copy button copies toast-copy's.
 */

import { expect, test } from '../support/fixtures';
import { People } from '../support/people';
import { startSecondCore } from '../support/second-core';

test('a second one of the same name takes the place of the first, and the same name in another app is another', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  const toasts = page.getByTestId('app-shell.toast.item');
  await page.clock.install();
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Copy').click();
  await expect(toasts).toContainText(['Copied from the harbour, 1']);
  await expect(toasts).toHaveAttribute('data-toast-level', 'success');
  await page.clock.runFor(10_000);
  await apps.harbour.button('Copy').click();
  await expect(toasts).toContainText(['Copied from the harbour, 2']);
  await expect(toasts).toHaveCount(1);
  // It stands its own 15 seconds, the page's own toasts' time.
  await page.clock.runFor(10_000);
  await expect(toasts).toHaveCount(1);

  await apps.entry('Lighthouse').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await apps.lighthouse.button('Copy').click();
  await expect(toasts).toHaveCount(2);
  // A hidden app raises one too, and takes its own away.
  await apps.harbour.press('Copy');
  await expect(toasts).toContainText(['Copied from the lighthouse, 1', 'Copied from the harbour, 3']);
  await apps.harbour.press('Take the copy back');
  await expect(toasts).toContainText(['Copied from the lighthouse, 1']);
  await expect(toasts).toHaveCount(1);
  await page.clock.runFor(16_000);
  await expect(toasts).toHaveCount(0);
});

test('an error has its detail to copy where Core lets the page show it, and stands for as long as the app says', { tag: '@wire' }, async ({ page, people, shell, apps }) => {
  const toasts = page.getByTestId('app-shell.toast.item');
  await page.clock.install();
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Lift').click();
  await expect(toasts).toContainText(['The crane is stuck']);
  await expect(toasts).toHaveAttribute('data-toast-level', 'error');
  await expect(toasts.getByTestId('app-shell.toast.copy-button')).toBeVisible();
  await page.clock.runFor(2500);
  await expect(toasts).toHaveCount(1);
  await page.clock.runFor(1000);
  await expect(toasts).toHaveCount(0);
});

test('on the stage where Core lets no page show such, an error has nothing to copy', { tag: '@wire' }, async ({ page, auth, apps, backendUrl }) => {
  const production = await startSecondCore(backendUrl, { STAGE: 'prd' });
  try {
    const setup = page.waitForResponse((response) => response.url().endsWith('/ui-setup'));
    await new People(page, auth, production.frontendUrl).signIn();
    await page.goto(`${production.frontendUrl}/harbour`);
    await apps.harbour.button('Lift').click();
    const toast = page.getByTestId('app-shell.toast.item');
    await expect(toast).toContainText('The crane is stuck');
    expect(await (await setup).json()).toMatchObject({ stage: 'prd', expose_internals: false });
    await expect(toast).toHaveCSS('opacity', '1');
    await expect(toast.getByTestId('app-shell.toast.copy-button')).toHaveCount(0);
  } finally {
    // Before the page's stream breaks.
    await page.goto('about:blank');
    await production.dispose();
  }
});
