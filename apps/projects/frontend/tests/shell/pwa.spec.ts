/**
 * The PWA shell (F95), its title src/index-html.test.ts's: the manifest the page head names and its icons, with no
 * colour for the browser's bar, the page head's own (layout.spec.ts); and the service worker that
 * caches nothing, answers a navigation the network does not with one line, and never answers a
 * request under /api/, or under /code/, the environments' editors (F194.7).
 */

import type { BrowserContext, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';

const UNREACHABLE = 'Pilot is unreachable. Try again when you are back on the network.';

/** Resolves once the service worker controls the page. */
async function controlled(page: Page): Promise<void> {
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
    if (!navigator.serviceWorker.controller) {
      await new Promise((resolve) =>
        navigator.serviceWorker.addEventListener('controllerchange', resolve, { once: true }),
      );
    }
  });
}

/** Takes the network down; a request the page has in flight then fails in its console. */
async function goOffline(page: Page, context: BrowserContext): Promise<void> {
  await expectConsoleError(page, /net::ERR_INTERNET_DISCONNECTED/);
  await context.setOffline(true);
}

/** A PNG's width and height as a manifest's `sizes` writes them, from its IHDR chunk. */
function pngSize(png: Buffer): string {
  return `${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`;
}

test.describe('The PWA shell', () => {
  test.beforeEach(async ({ people, shell }) => {
    await people.signIn();
    await shell.open('/profile');
  });

  test('serves the manifest the page head names, with its icons and no colour for the browser’s bar', { tag: '@platform' }, async ({ page }) => {
    const href = await page.locator('link[rel="manifest"]').getAttribute('href');
    const manifestUrl = new URL(href!, page.url());
    const response = await page.request.get(manifestUrl.href);
    expect(response.ok()).toBe(true);
    const manifest = await response.json();

    expect(manifest).toMatchObject({ name: 'Pilot', short_name: 'Pilot', display: 'standalone' });
    expect(manifest).not.toHaveProperty('theme_color');
    const root = new URL('/', page.url()).href;
    expect(new URL(manifest.start_url, manifestUrl).href).toBe(root);
    expect(new URL(manifest.scope, manifestUrl).href).toBe(root);
    expect(manifest.icons.map((icon: { sizes: string; purpose?: string }) => [icon.sizes, icon.purpose])).toEqual([
      ['192x192', undefined],
      ['512x512', undefined],
      ['512x512', 'maskable'],
    ]);
    for (const icon of manifest.icons) {
      const image = await page.request.get(new URL(icon.src, manifestUrl).href);
      expect(image.headers()['content-type']).toBe('image/png');
      expect(pngSize(await image.body())).toBe(icon.sizes);
    }
  });

  test('serves the favicon the page head names', { tag: '@platform' }, async ({ page }) => {
    const href = await page.locator('link[rel="icon"]').getAttribute('href');
    const image = await page.request.get(new URL(href!, page.url()).href);
    expect(image.headers()['content-type']).toBe('image/png');
    expect(pngSize(await image.body())).toBe('384x384');
  });

  // Chrome's own installability check is not witnessed: headless Chromium's
  // Page.getInstallabilityErrors answers no error for a page that names no manifest at all.
  test('names a manifest Chrome reads without an error', { tag: '@platform' }, async ({ page }) => {
    const cdp = await page.context().newCDPSession(page);
    const { url, errors } = await cdp.send('Page.getAppManifest');
    expect(url).toBe(new URL('/manifest.json', page.url()).href);
    expect(errors).toEqual([]);
  });

  test('controls the whole app from the root and caches nothing', { tag: '@platform' }, async ({ page, shell }) => {
    await controlled(page);
    const registration = await page.evaluate(async () => {
      const ready = await navigator.serviceWorker.ready;
      return { script: ready.active!.scriptURL, scope: ready.scope };
    });
    expect(registration).toEqual({
      script: new URL('/sw.js', page.url()).href,
      scope: new URL('/', page.url()).href,
    });

    const response = await page.reload();
    expect(response!.fromServiceWorker()).toBe(true);
    await shell.open('/profile');
    expect(await page.evaluate(() => caches.keys())).toEqual([]);
  });

  test('answers a navigation with one line while the network is down', { tag: '@platform' }, async ({ context, page, shell }) => {
    await controlled(page);

    await goOffline(page, context);
    await page.reload();
    await expect(page).toHaveTitle('Pilot');
    await expect(page.locator('body')).toHaveText(UNREACHABLE);

    await context.setOffline(false);
    await shell.open('/profile');
    await expect(shell.topBar).toBeVisible();
  });

  test('never answers a request under /api/', { tag: '@platform' }, async ({ context, page }) => {
    await controlled(page);

    expect((await page.goto('/profile'))!.fromServiceWorker()).toBe(true);
    expect((await page.goto('/api/projects/ui/people/self'))!.fromServiceWorker()).toBe(false);

    await goOffline(page, context);
    await expect(page.goto('/api/projects/ui/people/self')).rejects.toThrow('net::ERR_INTERNET_DISCONNECTED');
  });

  test('never answers a request under /code/, an editor’s page load or its frame’s', { tag: '@platform' }, async ({ context, editors, page }) => {
    await controlled(page);
    const { path } = await editors.running();

    const framed = page.waitForResponse((response) => new URL(response.url()).pathname === path);
    await page.evaluate((src) => document.body.append(Object.assign(document.createElement('iframe'), { src })), path);
    expect((await framed).fromServiceWorker()).toBe(false);
    expect((await page.goto(path))!.fromServiceWorker()).toBe(false);

    await goOffline(page, context);
    await expect(page.goto(path)).rejects.toThrow('net::ERR_INTERNET_DISCONNECTED');
  });
});
