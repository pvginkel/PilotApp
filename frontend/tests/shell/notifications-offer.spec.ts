/**
 * The gold bar's offer of the browser's notifications (F146.2): Turn on asks the permission from its
 * tap, on a phone as off one, and subscribes the browser with the worker's fake push service; after
 * that, or after the profile page's switch, it never shows in that browser again, a reload included.
 * What it says, where it stands, that Not now puts it away and that a refused permission has none are
 * src/components/shell/notifications-offer.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { waitTestEvent } from '../support/helpers';
import type { FormTestEvent } from '@/lib/test/test-events';

const SUBSCRIPTIONS = '/api/people/self/push-subscriptions';

test.describe("The notifications' offer", () => {
  test('Turn on asks the permission from its tap and writes the subscription; it never shows again', { tag: '@core' }, async ({ page, people, shell, profile, browserPush }) => {
    await browserPush.install();
    await people.signIn();
    await shell.open();
    await expect(shell.offer).toBeVisible();
    // The phone's frame has it as well: it is answered there.
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(shell.topBar).toHaveCount(0);
    const written = page.waitForRequest((request) => request.method() === 'POST' && new URL(request.url()).pathname === SUBSCRIPTIONS);
    const turnedOn = waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'shell.notifications-offer' && event.phase === 'success');

    await shell.offerOn.click();

    await expect(shell.offer).toHaveCount(0);
    await turnedOn;
    expect(await browserPush.prompts()).toBe(1);
    expect((await written).postDataJSON()).toEqual(await browserPush.subscription());

    await shell.open('/profile');
    await expect(profile.device).toHaveAttribute('aria-checked', 'true');
    await expect(shell.offer).toHaveCount(0);
  });

  test("goes once the profile page's switch turns them on, and stays away once it turns them off", async ({ page, people, shell, profile, browserPush }) => {
    await browserPush.install();
    await people.signIn();
    await shell.open('/profile');
    await expect(shell.offer).toBeVisible();

    await profile.turnDevice();
    await expect(shell.offer).toHaveCount(0);
    await profile.turnDevice();

    await expect(profile.device).toHaveAttribute('aria-checked', 'false');
    await expect(shell.offer).toHaveCount(0);

    // The browser keeps that it was answered.
    await page.reload();
    await expect(profile.device).toBeEnabled();
    await expect(profile.device).toHaveAttribute('aria-checked', 'false');
    await expect(shell.offer).toHaveCount(0);
  });
});
