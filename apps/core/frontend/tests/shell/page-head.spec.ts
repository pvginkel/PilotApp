/**
 * What the page's head names, as it is served: the manifest with its icons, the favicon and the colours of a browser's
 * own bar; and what the page asks for once it is open. Its title and its viewport are src/index-html.test.ts's, and that
 * bar under a theme that the person picked src/lib/look.browser.test.tsx's.
 */

import type { APIRequestContext } from '@playwright/test';
import { barColour, computed, servedThemeColours } from '../support/browser-bar';
import { expect, test } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { withoutSharedWorker } from '../support/shared-worker';
import { fog, pilotsFor } from '../support/weather';

const DESK = { width: 1280, height: 720 };
const PHONE = { width: 390, height: 844 };
/** The top bar's blue, #568ed2, as the browser computes it. */
const TOP_BAR_COLOUR = 'rgb(86, 142, 210)';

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

test('the browser’s bar has its colours before any script runs: the tabs’ tint of each scheme on a phone, the top bar’s off it', { tag: '@platform' }, async ({ page, people, shell }) => {
  await people.signIn();
  await shell.open('/profile');
  const served = await servedThemeColours(page);
  expect(served).toHaveLength(3);
  for (const [window, colour] of [
    [PHONE, 'hsl(var(--side))'],
    [DESK, TOP_BAR_COLOUR],
  ] as const) {
    await page.setViewportSize(window);
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      expect(await barColour(page, served), `${window.width} wide, ${scheme}`).toBe(await computed(page, colour));
    }
  }
});

test('the page asks Core’s screen’s API and no other, also for an app’s channels, but for its own version, what it shows of today’s app and the address of a condition’s button', { tag: '@platform' }, async ({ page, context, people, shell, apps, profile, toastHelper }) => {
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
  const ofCore = ['auth/self', 'badges', 'conditions', 'people/self', 'sse/channels', 'sse/stream'].map((path) => `/api/core/ui/${path}`);
  // The usage ring's, and whether the stage sends notifications.
  const ofProjects = ['usage', 'web-push'].map((path) => `/api/projects/ui/${path}`);
  // And which version of it the page server has, a file of its own page.
  const atFirst = [...ofCore, ...ofProjects, '/version.json'];
  await expect.poll(() => [...asked].sort()).toEqual(atFirst);

  await apps.haveWeather(fog({ button: pilotsFor(3) }));
  await shell.goldBadges.click();
  await shell.goldButton.click();
  await toastHelper.waitForToast();
  // The toast asks whether it may show an error's detail.
  // And on the profile page, whether the person joins what is started for them.
  await shell.user.click();
  await shell.profile.click();
  await expect(profile.root).toBeVisible();
  const later = ['/api/core/ui/ui-setup', '/api/harbour/ui/pilots/3', '/api/projects/ui/people/self/join-calls'];
  await expect.poll(() => [...asked].sort()).toEqual([...atFirst, ...later].sort());
});
