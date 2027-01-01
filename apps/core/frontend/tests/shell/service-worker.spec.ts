/**
 * The page's service worker (F95), `/sw.js`, which caches nothing: what it answers and what it leaves to the browser,
 * the sign-in that it renews for what no page's code asks for, and where a tap on a notification leads (F94.2). A browser
 * lets a worker focus a page only on a real tap, which no test can make, so which page it takes and that the page goes
 * there by itself are each called in the worker. What it does with a push is pushes.spec.ts's.
 */

import { randomUUID } from 'node:crypto';
import type { BrowserContext, Page, Worker } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';
import { fillIn } from '../support/keycloak-form';

const UNREACHABLE = 'Pilot is unreachable. Try again when you are back on the network.';

/** A picture of the harbour's internal API. */
const CHART = '/api/harbour/ui/chart';

/** A page of the harbour's that stands outside the shell. */
const RADAR = '/radar/';

/** A window as the worker has it. */
interface Client {
  frameType: string;
  url: string;
}

/** The worker's own scope, with what it does at a tap (src/workers/service-worker.js). */
interface Scope {
  clients: { matchAll: (of: { type: 'window' }) => Promise<Client[]> };
  shellsPage: () => Promise<Client | undefined>;
  lead: (page: Client, url: string, wait?: number) => Promise<void>;
}

/** The pages that the browser lists, in its order, each by whether it is a tab's and its path. */
const listed = (worker: Worker) =>
  worker.evaluate(async () => {
    const { clients } = globalThis as unknown as Scope;
    return (await clients.matchAll({ type: 'window' })).map(({ frameType, url }) => `${frameType} ${new URL(url).pathname}`);
  });

/** The path of the page that a tap brings to the front; none where it opens another. */
const taken = (worker: Worker) =>
  worker.evaluate(async () => {
    const page = await (globalThis as unknown as Scope).shellsPage();
    return page && new URL(page.url).pathname;
  });

/** Has that page led to `href`, which has `wait` milliseconds to say that it is there. */
const led = (worker: Worker, href: string, wait: number) =>
  worker.evaluate(
    async ({ href, wait }) => {
      const { shellsPage, lead } = globalThis as unknown as Scope;
      await lead((await shellsPage())!, new URL(href, location.origin).href, wait);
    },
    { href, wait },
  );

/** How often the page is loaded from here on. */
function loadsOf(page: Page): () => number {
  let loads = 0;
  page.on('request', (request) => {
    if (request.isNavigationRequest() && request.frame() === page.mainFrame()) loads += 1;
  });
  return () => loads;
}

/** Takes the network down; a request the page has in flight then fails in its console. */
async function goOffline(page: Page, context: BrowserContext): Promise<void> {
  await expectConsoleError(page, /net::ERR_INTERNET_DISCONNECTED/);
  await context.setOffline(true);
}

test.describe('What is asked for', () => {
  test.beforeEach(async ({ people, shell, device }) => {
    await people.signIn();
    await shell.open('/profile');
    await device.controlled();
  });

  test('it has the whole of Pilot’s address from the root, and caches nothing', { tag: ['@core', '@platform'] }, async ({ page, shell }) => {
    const registrations = await page.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).map(({ active, scope }) => ({ script: active!.scriptURL, scope })));
    expect(registrations).toEqual([{ script: new URL('/sw.js', page.url()).href, scope: new URL('/', page.url()).href }]);

    expect((await page.reload())!.fromServiceWorker()).toBe(true);
    await shell.open('/harbour/ships/photo.png');
    expect(await page.evaluate(() => caches.keys())).toEqual([]);
  });

  test('it answers a navigation with one line while the network is down', { tag: '@platform' }, async ({ context, page, shell }) => {
    await goOffline(page, context);
    await page.reload();
    await expect(page).toHaveTitle('Pilot');
    await expect(page.locator('body')).toHaveText(UNREACHABLE);

    await context.setOffline(false);
    await shell.open('/profile');
    await expect(shell.topBar).toBeVisible();
  });

  test('it never answers for an API, an app’s page, in its frame too, or a page outside the shell, which each have the browser’s own error', { tag: '@platform' }, async ({ context, page, shell }) => {
    const framed = page.waitForResponse((response) => new URL(response.url()).pathname === '/ui/harbour/');
    await shell.open('/harbour');
    expect((await framed).fromServiceWorker()).toBe(false);
    for (const path of ['/api/core/ui/people/self', RADAR]) expect((await page.goto(path))!.fromServiceWorker(), path).toBe(false);

    await goOffline(page, context);
    for (const path of ['/api/core/ui/people/self', '/ui/harbour/', RADAR]) {
      await expect(page.goto(path), path).rejects.toThrow('net::ERR_INTERNET_DISCONNECTED');
    }
  });
});

test('It renews a sign-in that ran out for a picture of an app’s API and for a tab of its own, and once that is over leads the tab to sign in and back', { tag: '@platform' }, async ({
  page,
  people,
  auth,
  shell,
  device,
}) => {
  const subject = randomUUID();
  await people.signIn({ subject });
  await shell.open('/profile');
  await device.controlled();
  // No page of the shell's is left that would renew it.
  await page.goto(RADAR);

  await people.signInRanOut({ subject });
  const width = await page.evaluate(async (address) => {
    const picture = Object.assign(new Image(), { src: address });
    await picture.decode();
    return picture.naturalWidth;
  }, CHART);
  expect(width).toBe(1);

  await people.signInRanOut({ subject });
  expect((await page.goto(CHART))!.status()).toBe(200);

  await people.signInRanOut({ subject });
  await auth.endSignIns();
  await page.goto(`${CHART}?of=the+bay`);
  await fillIn(page, { subject });
  await expect(page).toHaveURL(`${CHART}?of=the+bay`);
  expect(await page.evaluate(() => document.images[0].naturalWidth)).toBe(1);
});

test.describe('At a tap on a notification', () => {
  test('it takes the page of the shell’s that was used last, and never an app’s page in its frame or a page outside the shell, though the browser lists those first', { tag: '@platform' }, async ({
    page,
    context,
    people,
    shell,
    apps,
    device,
  }) => {
    await people.signIn();
    await shell.open('/harbour');
    await apps.harbour.words.focus();
    const worker = await device.worker();
    await expect.poll(() => listed(worker)).toEqual(['nested /ui/harbour/', 'top-level /harbour']);
    expect(await taken(worker)).toBe('/harbour');

    // A frame at an address that is the shell's, as its own page's is for a moment after a plain link of an app's.
    await page.evaluate(async () => {
      const frame = Object.assign(document.createElement('iframe'), { src: '/logo.png' });
      const loaded = new Promise((resolve) => frame.addEventListener('load', resolve, { once: true }));
      document.body.append(frame);
      await loaded;
      frame.contentWindow!.focus();
    });
    await expect.poll(async () => (await listed(worker))[0]).toBe('nested /logo.png');
    expect(await taken(worker)).toBe('/harbour');

    const other = await context.newPage();
    await other.goto('/profile');
    await expect.poll(() => taken(worker)).toBe('/profile');

    await other.goto(RADAR);
    await expect.poll(async () => (await listed(worker))[0]).toBe(`top-level ${RADAR}`);
    expect(await taken(worker)).toBe('/harbour');

    await page.goto(RADAR);
    await expect.poll(() => listed(worker)).toEqual([`top-level ${RADAR}`, `top-level ${RADAR}`]);
    expect(await taken(worker)).toBeUndefined();
  });

  test('the page goes to the address by itself, with nothing loaded again, each app as it was left and Back to where the person was', { tag: ['@core', '@platform'] }, async ({
    page,
    people,
    shell,
    apps,
    device,
  }) => {
    await people.signIn();
    await shell.open('/harbour/ships/7');
    await apps.areAt('harbour', '/harbour/ships/7');
    await apps.harbour.words.fill('Rain at noon');
    const worker = await device.worker();
    const loads = loadsOf(page);
    const entries = () => page.evaluate(() => history.length);
    const before = await entries();

    // At the address where the page is, the app hears of it again and the history has nothing more.
    await expect(apps.harbour.came).toHaveText(/^opened at/);
    await led(worker, '/harbour/ships/7', 60_000);
    await expect(apps.harbour.came).toHaveText(/^moved at/);
    await apps.areAt('harbour', '/harbour/ships/7');
    expect(await entries()).toBe(before);

    await led(worker, '/lighthouse/lamp?by=night#log/{a}', 60_000);
    await apps.areAt('lighthouse', '/lighthouse/lamp?by=night#log/{a}');
    await expect(apps.lighthouse.came).toHaveText(/^moved at/);
    expect(await entries()).toBe(before + 1);
    await page.goBack();
    await apps.areAt('harbour', '/harbour/ships/7');
    await expect(apps.harbour.words).toHaveValue('Rain at noon');
    expect(loads()).toBe(0);
  });

  test('a page that doesn’t answer, as the one line of a network that was down, is loaded at the address', { tag: '@platform' }, async ({ page, context, people, shell, apps, device }) => {
    await people.signIn();
    await shell.open('/harbour');
    const worker = await device.worker();
    await goOffline(page, context);
    await page.reload();
    await expect(page.locator('body')).toHaveText(UNREACHABLE);
    await context.setOffline(false);

    await led(worker, '/harbour/ships/7', 0);
    await apps.areAt('harbour', '/harbour/ships/7');
    await expect(shell.topBar).toBeVisible();
  });
});
