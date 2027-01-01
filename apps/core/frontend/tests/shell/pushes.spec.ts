/**
 * A push on a device (F94.1 to F94.3, F142; DB 642): the service worker shows each under its `tag`, alerting, with
 * Pilot's logo and the tower's silhouette as its badge, which a phone's status bar shows and no desktop's Chromium
 * draws, and before it shows closes every notification on the device that is not on the push's list of what may stand and
 * was pushed before that list was read. A notification from before decision 88, under a project's id or `alarms`,
 * carries no `read_at` and goes at the first list. Where a tap on one leads is service-worker.spec.ts's. Run in
 * Chromium's full build with the notifications permission granted, where a push shows.
 */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import type { Push } from '../support/device';
import { expect, test } from '../support/fixtures';

test.use({ channel: 'chromium', permissions: ['notifications'] });

/** The `tag` every person's alarms were pushed under before decision 88. */
const ALARMS = 'alarms';

/** When a list was read, in the server's form. */
const EARLIER = '2000-01-01T00:00:00.000001+00:00';
const LATER = '2100-01-01T00:00:00.000001+00:00';

function pushUnder(page: Page, tag: string, change: Partial<Push> = {}): Push {
  return { title: 'Tents', body: 'Which tent?', tag, url: new URL(`/harbour/${tag}`, page.url()).href, renotify: true, read_at: EARLIER, ...change };
}

/** A push as the server sent it before decision 88: no `read_at` and no list. */
function pushBefore88(page: Page, tag: string): Push {
  return { ...pushUnder(page, tag), read_at: undefined };
}

test.beforeEach(async ({ people, shell }) => {
  await people.signIn();
  await shell.open('/profile');
});

test('shows under its tag, alerting, with Pilot’s logo and the tower’s badge, keeping when its list was read', { tag: ['@core', '@platform'] }, async ({ page, device }) => {
  const push = pushUnder(page, randomUUID());

  await device.deliver(push);

  expect(await device.notifications()).toEqual([
    {
      title: push.title,
      body: push.body,
      tag: push.tag,
      renotify: true,
      silent: false,
      icon: new URL('/icon-192.png', page.url()).href,
      badge: new URL('/badge.png', page.url()).href,
      url: push.url,
      read_at: EARLIER,
    },
  ]);
});

test('its badge is served, 96 px square, the tower’s silhouette in its alpha', { tag: '@platform' }, async ({ page, device }) => {
  await device.deliver(pushUnder(page, randomUUID()));
  const [{ badge }] = await device.notifications();

  // The alpha is all a phone draws of it: the cab, the shaft and the foot opaque, nothing beside them.
  const drawn = await page.evaluate(async (url) => {
    const response = await fetch(url);
    const image = await createImageBitmap(await response.blob());
    const canvas = new OffscreenCanvas(image.width, image.height).getContext('2d')!;
    canvas.drawImage(image, 0, 0);
    const alpha = (x: number, y: number) => canvas.getImageData(x, y, 1, 1).data[3];
    return {
      type: response.headers.get('content-type'),
      size: [image.width, image.height],
      tower: [alpha(48, 34), alpha(48, 64), alpha(28, 84)],
      ground: [alpha(2, 2), alpha(93, 2), alpha(20, 64), alpha(76, 64), alpha(2, 93), alpha(93, 93)],
    };
  }, badge);
  expect(drawn).toEqual({ type: 'image/png', size: [96, 96], tower: [255, 255, 255], ground: [0, 0, 0, 0, 0, 0] });
});

test('a second one under its tag replaces the first, alerting', { tag: '@platform' }, async ({ page, device }) => {
  const tag = randomUUID();
  await device.deliver(pushUnder(page, tag));

  await device.deliver(pushUnder(page, tag, { body: 'Which stove?', read_at: LATER }));

  expect(await device.notifications()).toEqual([expect.objectContaining({ tag, body: 'Which stove?', renotify: true, silent: false, read_at: LATER })]);
});

test('with no list it closes nothing: one under another tag stands beside the first', { tag: '@platform' }, async ({ page, device }) => {
  const [first, second] = [randomUUID(), randomUUID()];
  await device.deliver(pushUnder(page, first));
  // Read after the first was pushed, so that only the missing list keeps the first standing.
  await device.deliver(pushUnder(page, second, { read_at: LATER }));

  expect(await device.tags()).toEqual([first, second].sort());
});

test('its list closes every notification not on it that was pushed before the list was read, one from before decision 88 among them', { tag: '@platform' }, async ({ page, device }) => {
  const [listed, unlisted, later, pushed] = [randomUUID(), randomUUID(), randomUUID(), randomUUID()];
  for (const push of [
    pushUnder(page, listed, { read_at: '2026-01-01T10:00:00.250000+00:00' }),
    pushUnder(page, unlisted, { read_at: '2026-01-01T10:00:00.250000+00:00' }),
    pushBefore88(page, ALARMS),
    pushUnder(page, later, { read_at: '2026-01-01T10:00:02.750000+00:00' }),
  ]) {
    await device.deliver(push);
  }
  expect(await device.tags()).toEqual([listed, unlisted, ALARMS, later].sort());

  await device.deliver(pushUnder(page, pushed, { read_at: '2026-01-01T10:00:01.500000+00:00', standing: [listed, pushed, 'outage'] }));

  await expect.poll(() => device.tags()).toEqual([listed, later, pushed].sort());
});
