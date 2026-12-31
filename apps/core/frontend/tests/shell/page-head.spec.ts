/**
 * What the page's head names, as it is served: the manifest with its icons and the favicon; and what the page asks
 * for once it is open. Its title and its viewport are src/index-html.test.ts's, and the colours of a browser's own
 * bar src/lib/look.browser.test.tsx's.
 */

import type { APIRequestContext } from '@playwright/test';
import { expect, test } from '../support/fixtures';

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

test('the page asks Core’s screen’s API and no other, and registers no service worker', { tag: '@platform' }, async ({ page, people, shell }) => {
  const asked = new Set<string>();
  page.on('request', (request) => asked.add(new URL(request.url()).pathname));
  await people.signIn();
  await shell.open();
  await page.waitForLoadState('networkidle');
  expect([...asked].filter((path) => path.startsWith('/api/')).sort()).toEqual(['/api/core/ui/auth/self', '/api/core/ui/people/self']);
  expect(await page.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).length)).toBe(0);
});
