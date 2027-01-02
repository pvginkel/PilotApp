/**
 * The page's one stream of Core's events, with the real Core and the harbour that sends (the tests' tiny app): each
 * event goes to who asked for its channel, in a frame that is hidden too, and after the stream broke, fell silent or
 * was refused it is there again with every channel, and the frames read again. What a person sees meanwhile is
 * connection.spec.ts's. What a tab is told is src/lib/stream/tabs.test.ts's, and which channels go by the address and
 * which by a call src/lib/stream/channels.test.ts's.
 *
 * It runs on both of the stream's ways, by the worker that a browser's tabs share, which a production build alone has,
 * and in the page itself, as where a browser has no such worker. How long the page waits before it tries again is
 * measured in the page alone, since the worker has a clock of its own, which no test can stop; and the worker's address
 * and the tabs that share it are the worker's alone.
 */

import { randomUUID } from 'node:crypto';
import type { APIRequestContext, BrowserContext, Page } from '@playwright/test';
import { stopClock } from '../support/clock';
import { expect, test } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { ensureTestEventBridge } from '../support/helpers/test-events';
import { FramesPage } from '../support/page-objects/frames-page';
import { ShellPage } from '../support/page-objects/shell-page';
import { HAS_SHARED_WORKER, NEEDS_SHARED_WORKER, sharedWorkers, withoutSharedWorker } from '../support/shared-worker';

const STANDS = 'the stream stands';
const BROKEN = 'no stream';

/** How often Core has done something since it started, by one of its counters as its metrics name it. */
async function counted(request: APIRequestContext, backendUrl: string, counter: string): Promise<number> {
  const metrics = await (await request.get(`${backendUrl}/metrics`)).text();
  const line = metrics.split('\n').find((line) => line.startsWith(`${counter} `));
  return Number(line?.slice(counter.length) ?? 0);
}

/** How many events of channels it has handed to a stream. */
const handedOn = (request: APIRequestContext, backendUrl: string) => counted(request, backendUrl, 'sse_events_sent_total{service="channel",status="success"}');

/** How many changes of a stream's channels it has refused: by a 409 as of one that it doesn't have, by a 401 without a sign-in. */
const refusedChanges = (request: APIRequestContext, backendUrl: string, status: 401 | 409) =>
  counted(request, backendUrl, `http_request_total{endpoint="api.ui.sse.change_channels",method="POST",status="${status}"}`);

/** How many streams the page itself has opened from here on, and how many of them have failed, as it has met that. */
async function watchAttempts(page: Page): Promise<() => Promise<{ made: number; failed: number }>> {
  const attempts = await page.evaluateHandle(() => {
    const counts = { made: 0, failed: 0 };
    window.EventSource = class extends window.EventSource {
      constructor(address: string | URL, options?: EventSourceInit) {
        super(address, options);
        counts.made += 1;
        this.addEventListener('error', () => (counts.failed += 1));
      }
    };
    return counts;
  });
  return () => attempts.jsonValue();
}

/** Another tab of the browser's. */
async function anotherTab(context: BrowserContext, siteUrl: string) {
  const page = await context.newPage();
  await ensureTestEventBridge(page);
  return { page, shell: new ShellPage(page), apps: new FramesPage(page, siteUrl) };
}

for (const way of ['the worker', 'the page'] as const) {
  const byWorker = way === 'the worker';

  test.describe(`The stream in ${way}`, { tag: byWorker ? ['@preview'] : [] }, () => {
    test.skip(byWorker && !HAS_SHARED_WORKER, NEEDS_SHARED_WORKER);

    test.beforeEach(async ({ context }) => {
      if (!byWorker) await withoutSharedWorker(context);
    });

    test('brings each frame the events of what it asked for, one that is hidden too, and nobody any other', { tag: '@live' }, async ({ page, people, shell, apps, backendUrl }) => {
      const [quay, pier, dock] = ['quay', 'pier', 'dock'].map((name) => makeUnique(name));
      await apps.write(quay);
      await people.signIn();
      await shell.open('/harbour');
      await expect(apps.harbour.stream).toHaveText(STANDS);
      expect(await sharedWorkers(page)).toHaveLength(byWorker ? 1 : 0);

      // Two parts of the one frame, and one of another.
      await apps.harbour.follow(quay);
      await apps.harbour.follow(quay);
      await expect(apps.harbour.log(quay)).toHaveText([/^1 lines, 0 heard/, /^1 lines, 0 heard/]);
      await apps.entry('Lighthouse').click();
      await apps.lighthouse.follow(pier);
      await expect(apps.lighthouse.log(pier)).toHaveText(/^0 lines, 0 heard/);
      await expect(apps.harbour.shown).toHaveText('hidden');

      const before = await handedOn(page.request, backendUrl);
      await apps.write(quay);
      await apps.write(dock);
      await apps.write(pier);
      await expect(apps.lighthouse.log(pier)).toHaveText(/^1 lines, 1 heard/);
      await expect(apps.harbour.log(quay)).toHaveText([/^2 lines, 1 heard/, /^2 lines, 1 heard/]);
      // Of the dock nobody asked for anything.
      expect(await handedOn(page.request, backendUrl)).toBe(before + 2);

      // A channel is there for as long as a part wants it.
      await apps.harbour.log(quay).first().getByText('Stop').evaluate((stop: HTMLElement) => stop.click());
      await apps.write(quay);
      await expect(apps.harbour.log(quay)).toHaveText([/^3 lines, 2 heard/]);
      await apps.harbour.log(quay).getByText('Stop').evaluate((stop: HTMLElement) => stop.click());
      await expect(apps.harbour.log(quay)).toHaveCount(0);
      await expect
        .poll(async () => {
          const before = await handedOn(page.request, backendUrl);
          await apps.write(quay);
          return (await handedOn(page.request, backendUrl)) - before;
        })
        .toBe(0);
    });

    test('has nothing left of what a frame’s page wanted that was loaded again', { tag: '@live' }, async ({ page, people, shell, apps, backendUrl }) => {
      const [quay, pier] = ['quay', 'pier'].map((name) => makeUnique(name));
      await people.signIn();
      await shell.open('/harbour');
      await apps.harbour.follow(quay);
      await expect(apps.harbour.log(quay)).toHaveText(/^0 lines, 0 heard/);

      await apps.harbour.inside.locator(':root').evaluate(() => location.reload());
      await expect(apps.harbour.log(quay)).toHaveCount(0);
      await apps.harbour.follow(pier);
      await expect(apps.harbour.log(pier)).toHaveText(/^0 lines, 0 heard/);
      const before = await handedOn(page.request, backendUrl);
      await apps.write(quay);
      await apps.write(pier);
      await expect(apps.harbour.log(pier)).toHaveText(/^1 lines, 1 heard/);
      expect(await handedOn(page.request, backendUrl)).toBe(before + 1);
    });

    test('is back after it broke, with every channel, more than an address takes too, and the frames read again', { tag: ['@core', '@live'] }, async ({ page, people, shell, apps, outage }) => {
      const [quay, berths] = ['quay', 'a-berth-of-a-long-name'].map((name) => makeUnique(name));
      const addresses: string[] = [];
      page.on('request', (request) => {
        if (request.url().includes('/sse/stream')) addresses.push(request.url());
      });
      await people.signIn();
      await shell.open('/harbour');
      await apps.harbour.follow(quay);
      await apps.harbour.follow(berths, { many: true });
      await expect(apps.harbour.many(berths)).toHaveText('400 ready, heard nothing');
      await apps.entry('Lighthouse').click();
      await expect(apps.lighthouse.stream).toHaveText(STANDS);

      await outage.drop();
      await expect(apps.harbour.stream).toHaveText(BROKEN);
      await expect(apps.lighthouse.stream).toHaveText(BROKEN);
      await apps.write(quay);
      await outage.end();
      await expect(apps.lighthouse.stream).toHaveText(STANDS);
      await expect(apps.harbour.stream).toHaveText(STANDS);
      // Nobody told it of the line, which it read.
      await expect(apps.harbour.log(quay)).toHaveText(/^1 lines, 0 heard/);

      await apps.write(`${berths}-at-berth-0`);
      await apps.write(`${berths}-at-berth-399`);
      await apps.write(quay);
      await expect(apps.harbour.many(berths)).toHaveText('400 ready, heard 0 to 1, 399 to 1');
      await expect(apps.harbour.log(quay)).toHaveText(/^2 lines, 1 heard/);
      if (!byWorker) {
        expect(addresses.at(-1)!.length).toBeGreaterThan(7000);
        expect(Math.max(...addresses.map((address) => address.length))).toBeLessThan(8000);
      }
    });

    test('is opened anew where Core has it no longer as a channel is added', { tag: '@live' }, async ({ page, people, shell, apps, outage, backendUrl }) => {
      const quay = makeUnique('quay');
      await people.signIn();
      await shell.open('/harbour');
      await expect(apps.harbour.stream).toHaveText(STANDS);

      // It ends at Core and says nothing of it.
      const before = await refusedChanges(page.request, backendUrl, 409);
      await outage.silence();
      await apps.roll();
      await apps.harbour.follow(quay);
      await expect(apps.harbour.stream).toHaveText(BROKEN);
      // The first answer said so, and not the silence, before which the page would have asked again.
      expect(await refusedChanges(page.request, backendUrl, 409)).toBe(before + 1);
      await expect(apps.harbour.log(quay)).toHaveText(/^not read yet/);

      await outage.end();
      await expect(apps.harbour.log(quay)).toHaveText(/^0 lines, 0 heard/);
      await apps.write(quay);
      await expect(apps.harbour.log(quay)).toHaveText(/^1 lines, 1 heard/);
      await expect(page.getByTestId('shell.connection')).toHaveCount(0);
    });

    test('that Core refused is opened again once the sign-in is renewed', { tag: '@auth' }, async ({ page, people, shell, apps, outage }) => {
      const quay = makeUnique('quay');
      const subject = randomUUID();
      await people.signIn({ subject });
      await shell.open('/harbour');
      await apps.harbour.follow(quay);
      await expect(apps.harbour.log(quay)).toHaveText(/^0 lines, 0 heard/);

      await outage.drop();
      await people.signInRanOut({ subject });
      await outage.end();
      const renewed = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/core/ui/auth/renew');
      expect((await renewed).status()).toBe(200);
      await expect(apps.harbour.stream).toHaveText(STANDS);
      await apps.write(quay);
      await expect(apps.harbour.log(quay)).toHaveText(/^1 lines, 1 heard/);
    });

    test('that Core refuses while it stands, as a channel is dropped, is opened again once the sign-in is renewed', { tag: '@auth' }, async ({ page, people, shell, apps, backendUrl }) => {
      const [quay, pier] = ['quay', 'pier'].map((name) => makeUnique(name));
      const subject = randomUUID();
      await people.signIn({ subject });
      await shell.open('/harbour');
      await shell.hasReadWhatStands();
      for (const name of [quay, pier]) {
        await apps.harbour.follow(name);
        await expect(apps.harbour.log(name)).toHaveText(/^0 lines, 0 heard/);
      }

      const before = await refusedChanges(page.request, backendUrl, 401);
      await people.signInRanOut({ subject });
      const renewed = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/core/ui/auth/renew');
      await apps.harbour.log(pier).getByText('Stop').click();
      expect((await renewed).status()).toBe(200);
      expect(await refusedChanges(page.request, backendUrl, 401)).toBe(before + 1);
      await expect(apps.harbour.stream).toHaveText(STANDS);
      await apps.write(quay);
      await expect(apps.harbour.log(quay)).toHaveText(/^1 lines, 1 heard/);
      await expect(page.getByTestId('shell.connection')).toHaveCount(0);
    });

    test('that Core refuses once the sign-in is over leads to the form', { tag: '@auth' }, async ({ page, people, auth, shell, apps, outage }) => {
      const subject = randomUUID();
      await people.signIn({ subject });
      await shell.open('/harbour');
      await expect(apps.harbour.stream).toHaveText(STANDS);

      await outage.drop();
      await people.signInRanOut({ subject });
      await auth.endSignIns();
      await outage.end();
      await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    });
  });
}

test('A stream that can’t be had is tried again after 1 s, 2 s, 4 s and from then on 5 s', { tag: '@live' }, async ({ page, context, people, shell, apps, outage }) => {
  // The worker's waits go by a clock of its own.
  await withoutSharedWorker(context);
  await page.clock.install();
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.stream).toHaveText(STANDS);
  const attempts = await watchAttempts(page);
  await stopClock(page);
  await outage.drop();
  await expect(apps.harbour.stream).toHaveText(BROKEN);

  for (const [before, wait] of [1_000, 2_000, 4_000, 5_000, 5_000].entries()) {
    await page.clock.runFor(wait - 1);
    expect(await attempts()).toEqual({ made: before, failed: before });
    await page.clock.runFor(1);
    await expect.poll(attempts).toEqual({ made: before + 1, failed: before + 1 });
  }
});

test('The worker’s address names its code, so that a tab never shares one with a tab of another build', { tag: ['@preview', '@build'] }, async ({ page, people, shell, apps }) => {
  test.skip(!HAS_SHARED_WORKER, NEEDS_SHARED_WORKER);
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.stream).toHaveText(STANDS);
  const [address] = await sharedWorkers(page);
  // The build's hash of the file, of which what it takes from elsewhere is a part.
  expect(new URL(address).pathname).toMatch(/^\/assets\/stream-worker-[\w-]{8}\.js$/);
});

test.describe('Two tabs of a browser', () => {
  test.skip(!HAS_SHARED_WORKER, NEEDS_SHARED_WORKER);

  test('share one stream, on which each gets its own events, and a channel goes with the last tab that wants it', { tag: ['@preview', '@live'] }, async ({ page, context, people, shell, apps, backendUrl, _serviceManager }) => {
    const [quay, pier, both] = ['quay', 'pier', 'both'].map((name) => makeUnique(name));
    await people.signIn();
    await shell.open('/harbour');
    await apps.harbour.follow(quay);
    await apps.harbour.follow(both);
    const other = await anotherTab(context, _serviceManager.app.tinySiteUrl);
    await other.shell.open('/harbour');
    await other.apps.harbour.follow(pier);
    await other.apps.harbour.follow(both);
    for (const [tab, name] of [
      [apps, quay],
      [apps, both],
      [other.apps, pier],
      [other.apps, both],
    ] as const) {
      await expect(tab.harbour.log(name)).toHaveText(/^0 lines, 0 heard/);
    }
    expect(await sharedWorkers(page)).toHaveLength(1);

    let before = await handedOn(page.request, backendUrl);
    for (const name of [quay, pier, both]) await apps.write(name);
    await expect(apps.harbour.log(both)).toHaveText(/^1 lines, 1 heard/);
    await expect(other.apps.harbour.log(both)).toHaveText(/^1 lines, 1 heard/);
    await expect(apps.harbour.log(quay)).toHaveText(/^1 lines, 1 heard/);
    await expect(other.apps.harbour.log(pier)).toHaveText(/^1 lines, 1 heard/);
    expect(await handedOn(page.request, backendUrl)).toBe(before + 3);

    // It says no word as it goes.
    await other.page.close();
    await expect
      .poll(async () => {
        before = await handedOn(page.request, backendUrl);
        await apps.write(pier);
        await apps.write(both);
        return (await handedOn(page.request, backendUrl)) - before;
      })
      .toBe(1);
  });
});
