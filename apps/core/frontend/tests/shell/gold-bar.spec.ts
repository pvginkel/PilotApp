/**
 * The button of a condition (F135.2, F148), with the real Core and the tests' harbour, whose condition it is and whose
 * backend it calls: the page shows what the harbour says of the press, or why it refuses one, and one press that writes
 * is under way at a time over the page and the apps in its frames. What opens the button and what a press closes is
 * src/components/shell/gold-bar-button.browser.test.tsx's.
 */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';
import { fog, pilotsFor } from '../support/weather';

const PHONE = { width: 390, height: 844 };

/** What the page sends to the harbour from here on, its frames aside. */
function sentToTheHarbour(page: Page): string[] {
  const sent: string[] = [];
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (request.frame() === page.mainFrame() && pathname.startsWith('/api/harbour/')) sent.push(`${request.method()} ${pathname} ${request.postData()}`);
  });
  return sent;
}

test('a press calls the address that came with the condition once, as whoever presses, and the page says what the app did', { tag: ['@core', '@wire'] }, async ({ page, people, shell, apps, toastHelper }) => {
  await people.signIn({ name: 'Ada Example' });
  await apps.haveWeather(fog({ button: pilotsFor(3) }));
  // No frame of the harbour's is there.
  await shell.open('/lighthouse');
  const sent = sentToTheHarbour(page);
  await shell.goldBadges.click();
  await expect(shell.goldButton).toHaveText('Send the pilots out');
  await shell.goldButton.click();
  await toastHelper.expectSuccessToast('Ada Example sent the pilots out to 3 ships.');
  await expect(shell.goldPopover).toHaveCount(0);
  expect(sent).toEqual(['POST /api/harbour/ui/pilots/3 null']);

  await toastHelper.dismissToast();
  await toastHelper.expectNoToast();
  await page.setViewportSize(PHONE);
  await apps.haveWeather(fog({ words: 'Thick fog', button: pilotsFor(4) }));
  await expect(shell.goldLines).toHaveText('Thick fog');
  await shell.goldLines.click();
  await shell.goldButton.click();
  await expect(shell.goldFlyout).toHaveCount(0);
  await toastHelper.expectSuccessToast('Ada Example sent the pilots out to 4 ships.');
  expect(sent.slice(1)).toEqual(['POST /api/harbour/ui/pilots/4 null']);
});

test('a refusal is there in the app’s words, and one of its page server’s in the page’s own', { tag: '@wire' }, async ({ page, people, shell, apps, toastHelper }) => {
  await people.signIn();
  await apps.haveWeather(fog({ button: pilotsFor(0) }));
  await shell.open('/lighthouse');
  await shell.goldBadges.click();
  await shell.goldButton.click();
  const toast = page.getByTestId('app-shell.toast.item');
  await expect(toast).toContainText('Cannot send the pilots out because no ship waits');
  await expect(toast).toHaveAttribute('data-toast-level', 'error');
  await expect(shell.goldPopover).toHaveCount(0);
  await expect(shell.goldBadges).toBeVisible();
  await toastHelper.dismissToast();
  await toastHelper.expectNoToast();

  await apps.answers('harbour', 'not');
  await expectConsoleError(page, /502/);
  await shell.goldBadges.click();
  await shell.goldButton.click();
  await expect(toast).toContainText('Server error occurred. Please try again later.');
});

test('a press that comes too late for the sign-in is made once that is renewed', { tag: '@auth' }, async ({ page, people, shell, apps, toastHelper }) => {
  const subject = randomUUID();
  await people.signIn({ subject, name: 'Ada Example' });
  await apps.haveWeather(fog({ button: pilotsFor(3) }));
  await shell.open('/lighthouse');
  await shell.hasReadWhatStands();
  await expectConsoleError(page, /401/);
  await people.signInRanOut({ subject, name: 'Ada Example' });
  await shell.goldBadges.click();
  await shell.goldButton.click();
  await toastHelper.expectSuccessToast('Ada Example sent the pilots out to 3 ships.');
  await expect(page).toHaveURL('/lighthouse');
});

test('it does nothing while a press of an app’s waits, and while its own does none of an app’s does', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps, toastHelper }) => {
  const { harbour } = apps;
  await people.signIn({ name: 'Ada Example' });
  await apps.haveWeather(fog({ button: pilotsFor(3) }));
  await shell.open('/harbour');
  const sent = sentToTheHarbour(page);
  await harbour.button('Lift a crate').click();
  await expect(harbour.crates).toHaveText('Crates: 1');
  await shell.goldBadges.click();
  await shell.goldButton.click();
  await expect(shell.goldPopover).toBeVisible();
  expect(sent).toEqual([]);

  // The harbour's answer waits from here on. The word that its crane is done comes to the shell a moment later.
  await apps.answers('harbour', 'late');
  await harbour.press('Set it down');
  await expect(async () => {
    await shell.goldButton.click();
    await expect(shell.goldPopover).toHaveCount(0, { timeout: 100 });
  }).toPass();
  await expect.poll(() => sent).toHaveLength(1);
  await harbour.button('Lift a crate').click();
  await harbour.button('Copy').click();
  await expect(page.getByTestId('app-shell.toast.item')).toHaveText([/Copied from the harbour/]);
  await expect(harbour.crates).toHaveText('Crates: 1');

  await apps.answers('harbour', 'well');
  await toastHelper.waitForToastWithText('Ada Example sent the pilots out to 3 ships.');
  await expect(async () => {
    await harbour.button('Lift a crate').click();
    await expect(harbour.crates).toHaveText('Crates: 2', { timeout: 100 });
  }).toPass();
  expect(sent).toHaveLength(1);
});
