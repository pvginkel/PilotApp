/**
 * What a person sees of a connection that dropped or went slow (F149), with the real Core and the tests' apps in their
 * frames: the whole page lies under the tint, an app's frame too, which takes every press and lifts at once when the
 * connection is back. After how long it comes and what it says is src/components/shell/connection-tint.browser.test.tsx's,
 * and what the stream does meanwhile stream.spec.ts's.
 *
 * The page's waits are not lived through: its clock is moved on over them, in its frames too. The worker that a browser's
 * tabs share has a clock of its own, which is waited for.
 */

import { randomUUID } from 'node:crypto';
import type { Locator, Page } from '@playwright/test';
import { stopClock } from '../support/clock';
import { expect, test } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { HAS_SHARED_WORKER, NEEDS_SHARED_WORKER, withoutSharedWorker } from '../support/shared-worker';

const STANDS = 'the stream stands';
const BROKEN = 'no stream';

/** The test id of what a press on the middle of each lands on. */
async function pressesLandOn(page: Page, ...places: Locator[]): Promise<(string | null | undefined)[]> {
  const boxes = await Promise.all(places.map(async (place) => (await place.boundingBox())!));
  return page.evaluate(
    (boxes) => boxes.map(({ x, y, width, height }) => document.elementFromPoint(x + width / 2, y + height / 2)?.closest('[data-testid]')?.getAttribute('data-testid')),
    boxes,
  );
}

test('a stream that is gone tints the whole page, an app’s frame too, and takes every press until it is back', { tag: ['@core', '@live'] }, async ({ page, context, people, shell, apps, outage, toastHelper }) => {
  const quay = makeUnique('quay');
  await withoutSharedWorker(context);
  await page.clock.install();
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.follow(quay);
  await expect(apps.harbour.log(quay)).toHaveText(/^0 lines, 0 heard/);

  await outage.drop();
  await expect(apps.harbour.stream).toHaveText(BROKEN);
  await page.clock.runFor(4000);
  await expect(shell.connectionBadge).toHaveText('Retrying…');
  expect(await pressesLandOn(page, shell.user, apps.entry('Ships'), apps.harbour.words)).toEqual(['shell.connection', 'shell.connection', 'shell.connection']);
  const { x, y } = (await shell.user.boundingBox())!;
  await page.mouse.click(x + 5, y + 5);
  await expect(shell.theme).toHaveCount(0);
  await toastHelper.expectNoToast();

  await apps.write(quay);
  await outage.end();
  await page.clock.runFor(5000);
  await expect(shell.connection).toHaveCount(0);
  await expect(apps.harbour.log(quay)).toHaveText(/^1 lines, 0 heard/);
  await shell.user.click();
  await expect(shell.theme).toBeVisible();
});

for (const way of ['the worker', 'the page'] as const) {
  const byWorker = way === 'the worker';

  test.describe(`A stream in ${way}`, { tag: byWorker ? ['@preview'] : [] }, () => {
    test.skip(byWorker && !HAS_SHARED_WORKER, NEEDS_SHARED_WORKER);

    test('that died without a word is gone two heartbeats after its last one, and is opened again', { tag: '@live' }, async ({ page, context, people, shell, apps, outage }) => {
      if (!byWorker) await withoutSharedWorker(context);
      await page.clock.install();
      await people.signIn();
      await shell.open('/harbour');
      await expect(apps.harbour.stream).toHaveText(STANDS);

      await outage.silence();
      const began = performance.now();
      if (!byWorker) {
        await page.clock.runFor(4000);
        await expect(apps.harbour.stream).toHaveText(STANDS);
        await page.clock.runFor(6000);
      }
      // One is every 5 s, and the last came at most that long before the silence.
      await expect(apps.harbour.stream).toHaveText(BROKEN, { timeout: 30_000 });
      if (byWorker) expect(performance.now() - began).toBeGreaterThan(4000);
      await page.clock.runFor(3000);
      await expect(shell.connectionBadge).toHaveText('Retrying…');

      await outage.end();
      await page.clock.runFor(5000);
      await expect(apps.harbour.stream).toHaveText(STANDS, { timeout: 15_000 });
      await expect(shell.connection).toHaveCount(0);
    });
  });
}

test('a quiet stream stands on its heartbeats', { tag: '@live' }, async ({ page, context, people, shell, apps }) => {
  await withoutSharedWorker(context);
  await page.clock.install();
  const session = await context.newCDPSession(page);
  const heartbeat = new Promise<void>((resolve) => {
    session.on('Network.eventSourceMessageReceived', ({ eventName }) => {
      if (eventName === 'heartbeat') resolve();
    });
  });
  await session.send('Network.enable');
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.stream).toHaveText(STANDS);
  let others = 0;
  page.on('request', (request) => {
    if (request.url().includes('/sse/stream')) others += 1;
  });

  // Without it the stream would be gone within the time that the page's clock is moved on over.
  await heartbeat;
  await page.clock.runFor(9000);
  await expect(apps.harbour.stream).toHaveText(STANDS);
  expect(others).toBe(0);
});

test('offline the page is tinted at once, and online again it opens a stream that was gone at once', { tag: '@platform' }, async ({ page, context, people, shell, apps, outage }) => {
  await withoutSharedWorker(context);
  await page.clock.install();
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.stream).toHaveText(STANDS);
  await expectConsoleError(page, /ERR_INTERNET_DISCONNECTED/);
  // From here on no wait of the page's is over but by the test.
  await stopClock(page);
  await outage.drop();
  await expect(apps.harbour.stream).toHaveText(BROKEN);
  await outage.end();
  await expect(shell.connection).toHaveCount(0);

  try {
    await context.setOffline(true);
    await expect(shell.connectionBadge).toHaveText('Connecting…');
    await expect(apps.harbour.stream).toHaveText(BROKEN);
    await context.setOffline(false);
    await expect(apps.harbour.stream).toHaveText(STANDS);
    await expect(shell.connection).toHaveCount(0);
  } finally {
    await context.setOffline(false);
  }
});

test('a call of the page’s own that waits for more than 8 seconds tints it, and its answer lifts that', { tag: '@wire' }, async ({ page, people, auth, shell, handleStep }) => {
  const subject = randomUUID();
  await page.clock.install();
  await people.firstSignIn({ subject });
  await shell.open();
  await expectConsoleError(page, /503/);
  await auth.keycloakAway();
  await people.signInRanOut({ subject });
  await handleStep.field.fill(makeUnique('p', 8));
  await handleStep.choose.click();
  await expect(handleStep.choose).toBeDisabled();
  await page.clock.runFor(7000);
  await expect(shell.connection).toHaveCount(0);
  await page.clock.runFor(1500);
  await expect(shell.connectionBadge).toHaveText('Connecting…');

  await auth.keycloakBack();
  await page.clock.runFor(5000);
  await expect(shell.connection).toHaveCount(0);
  await expect(handleStep.root).toHaveCount(0);
});

test('a renewal ahead of the end that gets no answer tints nothing, since no call waits for it', { tag: '@auth' }, async ({ page, people, auth, shell, apps }) => {
  const quay = makeUnique('quay');
  const subject = randomUUID();
  await page.clock.install();
  await people.signIn({ subject });
  // So little of the sign-in is left that the page asks as it opens.
  await auth.createSession({ subject, name: 'Test Person', roles: ['editor'], expiresIn: 55 });
  await auth.keycloakAway({ silent: true });
  const asked = page.waitForRequest((request) => new URL(request.url()).pathname === '/api/core/ui/auth/renew');
  await shell.open('/harbour');
  await expectConsoleError(page, /503/);
  await asked;
  await apps.harbour.follow(quay);
  await expect(apps.harbour.log(quay)).toHaveText(/^0 lines, 0 heard/);
  await shell.hasReadWhatStands();

  await stopClock(page);
  // Heard at this moment, the stream stands for longer than the clock is moved on over.
  await apps.write(quay);
  await expect(apps.harbour.log(quay)).toHaveText(/^1 lines, 1 heard/);
  await page.clock.runFor(8500);
  // Looked at once, since a tint would go again as Core gives up on Keycloak.
  expect(await shell.connection.count()).toBe(0);
});

test('one of the app’s that shows does so too, for as long as it shows and its page is there', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  const quay = makeUnique('quay');
  await page.clock.install();
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.stream).toHaveText(STANDS);
  await apps.entry('Lighthouse').click();
  await expect(apps.lighthouse.stream).toHaveText(STANDS);
  // The lighthouse waits for an answer of the harbour's, which its own page needs none of.
  await apps.answers('harbour', 'late');
  const read = page.waitForRequest((request) => request.url().endsWith(quay));
  await apps.lighthouse.follow(quay);
  await read;
  await page.clock.runFor(8500);
  await expect(shell.connectionBadge).toHaveText('Connecting…');

  // The tint takes a person's own press.
  await page.evaluate(() => document.querySelector<HTMLElement>('[data-testid="shell.entries"] a[title="Harbour"]')!.click());
  await expect(apps.harbour.name).toBeVisible();
  await expect(shell.connection).toHaveCount(0);
  await page.goBack();
  await expect(shell.connectionBadge).toHaveText('Connecting…');

  await apps.answers('harbour', 'well');
  await expect(shell.connection).toHaveCount(0);
  await expect(apps.lighthouse.log(quay)).toHaveText(/^0 lines, 0 heard/);

  await apps.lighthouse.button('Ask what nobody answers').click();
  await page.clock.runFor(8500);
  await expect(shell.connectionBadge).toHaveText('Connecting…');
  await apps.lighthouse.inside.locator(':root').evaluate(() => location.reload());
  await expect(shell.connection).toHaveCount(0);
  await expect(apps.lighthouse.stream).toHaveText(STANDS);
  await expect(apps.lighthouse.log(quay)).toHaveCount(0);
});
