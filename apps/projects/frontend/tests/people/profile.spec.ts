/**
 * What the shell's profile page (F134) has of this app's: the switch of this browser's notifications, its subscription
 * from the worker's fake push service (F146.1), which Sign out removes (F146.3) and without that signs nobody out, and
 * the offer over the page, which goes with it and stays away (F146.2); and the switch *Join projects started on my
 * behalf* (F134.2). The page itself, its alarms switch and a plain Sign out are Core's suite's.
 */

import { randomUUID } from 'node:crypto';
import type { Page, Request } from '@playwright/test';
import { isRequestTo } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { waitForUiState } from '../support/helpers';
import { createToastHelper } from '../support/helpers/toast-helpers';
import { holdAnswers } from '../support/network';

const SUBSCRIPTIONS = '/api/projects/ui/people/self/push-subscriptions';
const SIGN_OUT = '/api/core/ui/auth/logout';
const JOIN_CALLS = '/api/projects/ui/people/self/join-calls';

/** The next write of this browser's subscription, by method. */
function subscriptionWrite(page: Page, method: 'POST' | 'DELETE'): Promise<Request> {
  return page.waitForRequest((request) => request.method() === method && new URL(request.url()).pathname === SUBSCRIPTIONS);
}

test.describe("The profile page's notifications switch", () => {
  test("starts off in a browser that has not answered the permission, and on asks it from the tap and writes the browser's subscription", { tag: ['@core', '@platform'] }, async ({ page, people, profile, browserPush }) => {
    await browserPush.install();
    await people.signIn();
    await profile.open();
    await waitForUiState(topPage(page), 'notifications.device', 'ready');

    await expect(profile.device).toHaveAttribute('role', 'switch');
    await expect(profile.device).toHaveAccessibleName('Notify me on this device');
    await expect(profile.device).toHaveAttribute('aria-checked', 'false');
    await expect(profile.device).toBeEnabled();
    await expect(profile.deviceNote).toHaveText(
      'A notification on this device of what waits on you in your projects, and of the alarms.',
    );
    expect(await browserPush.prompts()).toBe(0);

    const written = subscriptionWrite(page, 'POST');
    await profile.turnDevice();

    await expect(profile.device).toHaveAttribute('aria-checked', 'true');
    expect(await browserPush.prompts()).toBe(1);
    const subscription = await browserPush.subscription();
    expect(subscription?.endpoint).toMatch(/\/api\/projects\/testing\/push-service\/push\//);
    const request = await written;
    expect(request.postDataJSON()).toEqual(subscription);
    expect((await request.response())?.status()).toBe(204);

    await page.reload();
    await expect(profile.device).toHaveAttribute('aria-checked', 'true');
  });

  test('off deletes the subscription and leaves the permission granted, so on again asks nothing', { tag: '@platform' }, async ({ page, people, around, profile, browserPush }) => {
    await browserPush.install();
    await people.signIn();
    await profile.open();
    // The offer of the notifications goes with the switch turned on, and stays away once it is off again.
    await expect(around.offer).toBeVisible();
    await profile.turnDevice();
    await expect(around.offer).toHaveCount(0);
    const { endpoint } = (await browserPush.subscription())!;

    const deleted = subscriptionWrite(page, 'DELETE');
    await profile.turnDevice();

    await expect(profile.device).toHaveAttribute('aria-checked', 'false');
    const request = await deleted;
    expect(new URL(request.url()).searchParams.get('endpoint')).toBe(endpoint);
    expect((await request.response())?.status()).toBe(204);
    expect(await browserPush.subscription()).toBeNull();
    expect(await topPage(page).evaluate(() => Notification.permission)).toBe('granted');
    await expect(around.offer).toHaveCount(0);

    // The browser keeps that the offer was answered.
    await page.reload();
    await expect(profile.device).toBeEnabled();
    await expect(profile.device).toHaveAttribute('aria-checked', 'false');
    await expect(around.offer).toHaveCount(0);
    await profile.turnDevice();
    await expect(profile.device).toHaveAttribute('aria-checked', 'true');
    expect(await browserPush.prompts()).toBe(1);
  });

  test('refused at its prompt it stays off, writes nothing, and says the site settings undo it', { tag: '@platform' }, async ({ page, people, around, profile, browserPush }) => {
    await browserPush.install({ answer: 'denied' });
    await people.signIn();
    await profile.open();
    const writes: string[] = [];
    const isSubscriptions = isRequestTo(SUBSCRIPTIONS);
    page.on('request', (request) => {
      if (isSubscriptions(request)) writes.push(request.method());
    });

    const refused = await profile.turnDevice('error');

    expect(refused.fields).toMatchObject({ permission: 'denied' });
    await expect(profile.device).toHaveAttribute('aria-checked', 'false');
    await expect(profile.deviceNote).toHaveText('This browser blocks Pilot’s notifications: its site settings for Pilot unblock them.');
    expect(await browserPush.subscription()).toBeNull();
    expect(writes).toEqual([]);

    // The permission as the browser holds it when the page loads, by which the offer stays away too.
    await page.reload();
    await expect(profile.deviceNote).toHaveText('This browser blocks Pilot’s notifications: its site settings for Pilot unblock them.');
    await expect(around.offer).toHaveCount(0);
  });

  test("reads off for a person signing in where the browser's subscription is another's, and on makes it theirs", { tag: '@platform' }, async ({ page, people, profile, browserPush }) => {
    await browserPush.install();
    await people.signIn();
    await profile.open();
    await profile.turnDevice();
    const { endpoint } = (await browserPush.subscription())!;

    // Another person signs in where the first one's session ended without a sign-out.
    await people.signIn();
    await page.reload();
    await expect(profile.device).toBeEnabled();
    await expect(profile.device).toHaveAttribute('aria-checked', 'false');

    const written = subscriptionWrite(page, 'POST');
    await profile.turnDevice();

    await expect(profile.device).toHaveAttribute('aria-checked', 'true');
    expect((await written).postDataJSON()).toMatchObject({ endpoint });
  });

  test("Sign out deletes the browser's subscription and unsubscribes it before the session ends", { tag: '@platform' }, async ({ page, people, around, profile, browserPush }) => {
    await browserPush.install();
    await people.signIn();
    await profile.open();
    await profile.turnDevice();
    const { endpoint } = (await browserPush.subscription())!;
    const sent: string[] = [];
    page.on('request', (request) => {
      const { pathname } = new URL(request.url());
      if (pathname === SUBSCRIPTIONS || pathname === SIGN_OUT) sent.push(`${request.method()} ${pathname}`);
    });
    const deleted = subscriptionWrite(page, 'DELETE');
    const unsubscribed = topPage(page).waitForFunction(() => localStorage.getItem('playwright.push.subscription') === null);
    const signOut = page.waitForRequest(isRequestTo(SIGN_OUT));

    await around.user.click();
    await around.signOut.click();

    const request = await deleted;
    expect(new URL(request.url()).searchParams.get('endpoint')).toBe(endpoint);
    expect((await request.response())?.status()).toBe(204);
    await unsubscribed;
    await signOut;
    expect(sent).toEqual([`DELETE ${SUBSCRIPTIONS}`, `GET ${SIGN_OUT}`]);
  });

  test("Sign out where the server refuses to delete the browser's subscription says so, and signs nobody out until it is deleted", { tag: '@auth' }, async ({
    page,
    people,
    around,
    profile,
    browserPush,
    frontendUrl,
  }) => {
    const toasts = createToastHelper(topPage(page));
    const subject = randomUUID();
    await browserPush.install();
    await people.signIn({ subject });
    await profile.open();
    await profile.turnDevice();
    const { endpoint } = (await browserPush.subscription())!;
    const sent: string[] = [];
    page.on('request', (request) => {
      const { pathname } = new URL(request.url());
      if (pathname === SUBSCRIPTIONS || pathname === SIGN_OUT) sent.push(`${request.method()} ${pathname}`);
    });
    const signIn = async () => (await page.context().cookies(frontendUrl)).map(({ name }) => name).sort();

    // Without the editor role the API refuses the delete.
    await people.withoutRole({ subject });
    const refused = subscriptionWrite(page, 'DELETE');
    await around.user.click();
    await around.signOut.click();

    expect((await (await refused).response())?.status()).toBe(403);
    await toasts.waitForToastWithText('No recognized role -- access denied');
    expect((await browserPush.subscription())?.endpoint).toBe(endpoint);
    expect(await signIn()).toEqual(['access_token', 'id_token', 'refresh_token']);
    await toasts.waitForToastViewportDismissed();

    // The same page, on which the next Sign out goes through, the role there again.
    await people.firstSignIn({ subject });
    const signOut = page.waitForRequest(isRequestTo(SIGN_OUT));
    await around.user.click();
    await around.signOut.click();
    await signOut;
    expect(sent).toEqual([`DELETE ${SUBSCRIPTIONS}`, `DELETE ${SUBSCRIPTIONS}`, `GET ${SIGN_OUT}`]);
  });
});

test.describe("The profile page's switch Join projects started on my behalf", () => {
  test('turns off and on again, stays as turned, and leaves the alarms switch as it stood; the page stands before the switch is read', { tag: '@persist' }, async ({ page, people, profile }) => {
    const me = await people.signIn();
    await profile.open();

    await profile.turnJoinCalls();
    await expect(profile.joinCalls).toHaveAttribute('aria-checked', 'false');
    await expect(profile.alarms).toHaveAttribute('aria-checked', 'true');
    expect(await people.joinsCalls()).toBe(false);
    expect((await people.self()).alarms).toBe(true);
    // Core has the person, by whom the app opens, and the backend the switch, for which the page doesn't wait.
    const switchIsRead = await holdAnswers(page, JOIN_CALLS);
    await page.reload();
    await expect(profile.handle).toHaveText(me.handle!);
    await expect(profile.alarms).toHaveAttribute('aria-checked', 'true');
    await expect(profile.joinCalls).toBeHidden();
    await switchIsRead();
    await expect(profile.joinCalls).toBeVisible();
    await expect(profile.joinCalls).toHaveAttribute('aria-checked', 'false');

    await profile.turnJoinCalls();
    await expect(profile.joinCalls).toHaveAttribute('aria-checked', 'true');
    expect(await people.joinsCalls()).toBe(true);
  });
});
