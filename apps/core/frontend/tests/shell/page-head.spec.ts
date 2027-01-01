/**
 * What the page's head names, as it is served: the manifest with its icons and the favicon; and what the page asks
 * for once it is open. Its title and its viewport are src/index-html.test.ts's, and the colours of a browser's own
 * bar src/lib/look.browser.test.tsx's.
 */

import type { APIRequestContext } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { withoutSharedWorker } from '../support/shared-worker';
import { fog, pilotsFor } from '../support/weather';

/** The value of an attribute of the page's first tag that has `beginning`, as the server sends it. */
async function named(request: APIRequestContext, beginning: string, attribute: string): Promise<string> {
  const html = await (await request.get('/')).text();
  const [tag] = html.slice(html.indexOf(beginning)).split('>');
  return new RegExp(`${attribute}="([^"]*)"`).exec(tag)![1];
}

/** A PNG's width and height as a manifest's `sizes` writes them, from its IHDR chunk. */
const pngSize = (png: Buffer): string => `${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`;

test('the manifest is Pilot’s, with its icons and no colour for the browser’s bar, and Chrome reads it without an error', { tag: '@platform' }, async ({ page, request, people, shell }) => {
  const manifestUrl = await named(request, '<link rel="manifest"', 'href');
  const manifest = await (await request.get(manifestUrl)).json();
  expect(manifest).toMatchObject({ name: 'Pilot', short_name: 'Pilot', display: 'standalone' });
  expect(manifest).not.toHaveProperty('theme_color');
  for (const icon of manifest.icons) {
    const image = await request.get(`/${icon.src}`);
    expect(image.headers()['content-type']).toBe('image/png');
    expect(pngSize(await image.body())).toBe(icon.sizes);
  }
  expect(manifest.icons.map((icon: { sizes: string; purpose?: string }) => [icon.sizes, icon.purpose])).toEqual([
    ['192x192', undefined],
    ['512x512', undefined],
    ['512x512', 'maskable'],
  ]);

  await people.signIn();
  await shell.open();
  const browser = await page.context().newCDPSession(page);
  const { url, errors } = await browser.send('Page.getAppManifest');
  expect(url).toBe(new URL(manifestUrl, page.url()).href);
  expect(errors).toEqual([]);
  const root = new URL('/', page.url()).href;
  expect([manifest.start_url, manifest.scope].map((address) => new URL(address, url).href)).toEqual([root, root]);
});

test('the favicon is Pilot’s mark', { tag: '@platform' }, async ({ request }) => {
  const image = await request.get(await named(request, '<link rel="icon"', 'href'));
  expect(image.headers()['content-type']).toBe('image/png');
  expect(pngSize(await image.body())).toBe('384x384');
});

test('the page asks Core’s screen’s API and no other, also for an app’s channels, but for its own version and the address of a condition’s button, and registers no service worker', { tag: '@platform' }, async ({ page, context, people, shell, apps, toastHelper }) => {
  // Its stream is its own then, and no worker's, whose requests nobody sees here.
  await withoutSharedWorker(context);
  const asked = new Set<string>();
  page.on('request', (request) => {
    // The app's page has calls of its own.
    if (request.frame() === page.mainFrame() && ['fetch', 'xhr', 'eventsource'].includes(request.resourceType())) asked.add(new URL(request.url()).pathname);
  });
  const quay = makeUnique('quay');
  await people.signIn();
  await shell.open();
  await apps.harbour.follow(quay);
  await expect(apps.harbour.log(quay)).toHaveText(/^0 lines, 0 heard/);
  // And which version of it the page server has, a file of its own page.
  const ofCore = [...['auth/self', 'badges', 'conditions', 'people/self', 'sse/channels', 'sse/stream'].map((path) => `/api/core/ui/${path}`), '/version.json'];
  await expect.poll(() => [...asked].sort()).toEqual(ofCore);

  await apps.haveWeather(fog({ button: pilotsFor(3) }));
  await shell.goldBadges.click();
  await shell.goldButton.click();
  await toastHelper.waitForToast();
  // The toast asks whether it may show an error's detail.
  expect([...asked].sort()).toEqual([...ofCore, '/api/core/ui/ui-setup', '/api/harbour/ui/pilots/3'].sort());
  expect(await page.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).length)).toBe(0);
});
