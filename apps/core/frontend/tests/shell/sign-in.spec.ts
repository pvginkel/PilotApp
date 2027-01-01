/**
 * The page's sign-in for as long as it is open, against the real Core and the Keycloak that it serves in its test
 * mode: renewed in time under a page that nobody touches, and at once as a page wakes whose sign-in ran out while
 * it slept; Keycloak away and back; and a refusal, which alone leads to the form. When the page renews, and what
 * a call does with each answer, is src/lib/sign-in.test.ts's, and when it looks src/lib/awake.browser.test.ts's.
 */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { fillIn } from '../support/keycloak-form';
import { startSecondCore } from '../support/second-core';

const SELF = '/api/core/ui/auth/self';
const RENEWAL = '/api/core/ui/auth/renew';
const HANDLE = '/api/core/ui/people/self/handle';
const MINUTE = 60_000;

/** The status of each answer of an API's that the page gets from here on, by its path, and how often the page is loaded. */
function watched(page: Page) {
  const answers: { path: string; status: number }[] = [];
  let loads = 0;
  page.on('response', (response) => {
    const { pathname } = new URL(response.url());
    // An app's frame loads its own page meanwhile.
    if (pathname.startsWith('/api/')) answers.push({ path: pathname, status: response.status() });
  });
  page.on('request', (request) => {
    if (request.isNavigationRequest() && request.frame() === page.mainFrame()) loads += 1;
  });
  return {
    to: (path: string) => answers.filter((answer) => answer.path === path).map(({ status }) => status),
    statuses: () => answers.map(({ status }) => status),
    loads: () => loads,
  };
}

/** Stops the page's installed clock, which from there on goes as the test says; the date at which it stands. */
async function stopTheClock(page: Page): Promise<number> {
  const date = (await page.evaluate(() => new Date().getTime())) + 1000;
  await page.clock.pauseAt(date);
  return date;
}

/** The page's device sleeps for so many milliseconds: no timer of the page's runs, and the date goes on. */
async function sleep(page: Page, milliseconds: number): Promise<void> {
  await page.clock.setSystemTime((await stopTheClock(page)) + milliseconds);
}

/** It wakes, by the browser's word that the page is in sight, which a headless one never gives by itself. Its timers stand still yet. */
const wake = (page: Page) => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));

test.describe('The page renews its sign-in', () => {
  test('in time, again and again, while nobody touches it', { tag: ['@core', '@auth'] }, async ({ page, people, shell }) => {
    await page.clock.install();
    await people.signIn();
    await shell.open();
    await stopTheClock(page);
    const seen = watched(page);

    // Five minutes is how long it lasts, and one of them is left as the page asks.
    await page.clock.runFor(3.5 * MINUTE);
    expect(seen.to(RENEWAL)).toEqual([]);
    for (const renewals of [[200], [200, 200], [200, 200, 200]]) {
      await page.clock.runFor(0.5 * MINUTE);
      await expect.poll(() => seen.to(RENEWAL)).toEqual(renewals);
      await page.clock.runFor(3.5 * MINUTE);
      expect(seen.to(RENEWAL)).toEqual(renewals);
    }
    expect(seen.statuses()).not.toContain(401);
    expect(seen.loads()).toBe(0);
  });

  test('at once as it is opened, where little of it is left', { tag: '@auth' }, async ({ page, people, auth, shell }) => {
    const subject = randomUUID();
    await people.signIn({ subject });
    await auth.createSession({ subject, name: 'Test Person', roles: ['editor'], expiresIn: 55 });
    const renewed = page.waitForResponse((response) => new URL(response.url()).pathname === RENEWAL);
    await shell.open();
    expect((await renewed).status()).toBe(200);
  });

  test('at once as it wakes, where that ran out while it slept', { tag: '@auth' }, async ({ page, people, shell }) => {
    const subject = randomUUID();
    await page.clock.install();
    await people.signIn({ subject });
    await shell.open();
    await shell.hasReadWhatStands();

    await sleep(page, 8 * 60 * MINUTE);
    await people.signInRanOut({ subject });
    const seen = watched(page);
    await wake(page);
    await expect.poll(() => seen.statuses()).toEqual([200]);
    expect(seen.to(RENEWAL)).toEqual([200]);
    await expect(shell.topBar).toBeVisible();
    expect(seen.loads()).toBe(0);
  });
});

test.describe('While Keycloak doesn’t answer', () => {
  test('a page that is opened waits, and opens by itself once it is back', { tag: '@auth' }, async ({ page, people, auth, shell }) => {
    const subject = randomUUID();
    await people.signIn({ subject });
    await people.signInRanOut({ subject });
    await auth.keycloakAway();
    await expectConsoleError(page, /503/);
    const seen = watched(page);
    await page.goto('/harbour?at=camp#tent-2');
    await expect.poll(() => seen.to(RENEWAL).length).toBeGreaterThan(1);
    await expect(shell.blank).toBeAttached();
    expect(new Set(seen.to(RENEWAL))).toEqual(new Set([503]));

    await auth.keycloakBack();
    await expect(shell.topBar).toBeVisible();
    await expect(page).toHaveURL('/harbour?at=camp#tent-2');
    expect(seen.loads()).toBe(1);
  });

  test('a page waits too for a Core that started meanwhile and can check no sign-in yet', { tag: '@auth' }, async ({ page, people, auth, shell, handleStep, backendUrl }) => {
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await auth.keycloakAway();
    const second = await startSecondCore(backendUrl);
    try {
      await expectConsoleError(page, /503/);
      const seen = watched(page);
      await page.goto(second.frontendUrl);
      await expect.poll(() => seen.to(SELF).length).toBeGreaterThan(1);
      await expect(shell.blank).toBeAttached();
      expect(new Set(seen.to(SELF))).toEqual(new Set([503]));

      await auth.keycloakBack();
      await expect(handleStep.field).toHaveValue('ada');
      // Of a sign-in that nobody could check nothing was wrong.
      expect(seen.to(RENEWAL)).toEqual([]);
      expect(seen.loads()).toBe(1);
    } finally {
      // Before the page's stream breaks.
      await page.goto('about:blank');
      await second.dispose();
    }
  });

  test('what was pressed on an open page waits, and is done once by itself', { tag: '@auth' }, async ({ page, people, auth, shell, handleStep, toastHelper }) => {
    const subject = randomUUID();
    await people.firstSignIn({ subject });
    await shell.open();
    await expectConsoleError(page, /503/);
    await auth.keycloakAway();
    await people.signInRanOut({ subject });
    const seen = watched(page);

    const handle = makeUnique('p', 8);
    await handleStep.field.fill(handle);
    await handleStep.choose.click();
    await expect.poll(() => seen.to(RENEWAL).length).toBeGreaterThan(1);
    await expect(handleStep.choose).toBeDisabled();
    expect(seen.to(HANDLE)).toEqual([401]);

    await auth.keycloakBack();
    await expect(handleStep.root).toHaveCount(0);
    expect(seen.to(HANDLE)).toEqual([401, 201]);
    expect((await people.self()).handle).toBe(handle);
    expect(seen.loads()).toBe(0);
    await toastHelper.expectNoToast();
  });
});

test.describe('A sign-in that Keycloak refuses to renew', () => {
  test('leads an open page to the form as it wakes, and from there back to its address', { tag: '@auth' }, async ({ page, people, auth, shell, frontendUrl }) => {
    const subject = randomUUID();
    await page.clock.install();
    await people.signIn({ subject });
    await shell.open('/harbour?at=camp#tent-2');
    await shell.hasReadWhatStands();
    await sleep(page, 24 * 60 * MINUTE);
    await people.signInRanOut({ subject });
    await auth.endSignIns();

    await wake(page);
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    expect(await page.context().cookies(frontendUrl)).toEqual([]);

    await page.clock.resume();
    await fillIn(page, { subject });
    await expect(shell.topBar).toBeVisible();
    expect(page.url()).toBe(`${frontendUrl}/harbour?at=camp#tent-2`);
  });
});

test('A page stays open where the read of who is signed in alone fails', { tag: '@cache' }, async ({ page, people, auth, shell, handleStep }) => {
  await people.firstSignIn();
  await shell.open();
  await expectConsoleError(page, /503/);
  await auth.forceError(503);

  // A write has every query read again, that one among them.
  const self = page.waitForResponse((response) => new URL(response.url()).pathname === SELF);
  await handleStep.field.fill(makeUnique('p', 8));
  await handleStep.choose.click();
  expect((await self).status()).toBe(503);
  await expect(handleStep.root).toHaveCount(0);
  await expect(shell.topBar).toBeVisible();
  await expect(shell.error).toHaveCount(0);
});
