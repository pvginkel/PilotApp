/**
 * A device's notifications (F94.1 to F94.3, F142; DB 642): the service worker shows each push under
 * its `tag`, alerting, with Pilot's logo and the tower's silhouette as its badge, which a phone's
 * status bar shows and no desktop's Chromium draws, and before it shows closes every notification
 * on the device that is not on the push's list of what may stand and was pushed before that list
 * was read. A page of Pilot closes the same by what may stand as it reads it: when it loads, when
 * it comes back to the foreground and when it hears that what waits on its person changed. Nothing
 * closes for being shown. A notification from before decision 88, under a project's id or `alarms`,
 * carries no `read_at` and goes at the first check. Run in Chromium's full build with the
 * notifications permission granted, where a push shows.
 */

import { randomUUID } from 'crypto';
import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Push } from '../support/device';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

test.use({ channel: 'chromium', permissions: ['notifications'] });

const QUESTION = '```question id=Q1\n```\n';

/** The `tag` every person's alarms were pushed under before decision 88. */
const ALARMS = 'alarms';

/** When a list was read, before and after any a spec's page reads, in the server's form. */
const EARLIER = '2000-01-01T00:00:00.000001+00:00';
const LATER = '2100-01-01T00:00:00.000001+00:00';

function pushUnder(page: Page, tag: string, change: Partial<Push> = {}): Push {
  return { title: 'Tents', body: 'Which tent?', tag, url: new URL(`/projects/${tag}`, page.url()).href, renotify: true, read_at: EARLIER, ...change };
}

/** A push as the server sent it before decision 88: no `read_at` and no list. */
function pushBefore88(page: Page, tag: string): Push {
  return { ...pushUnder(page, tag), read_at: undefined };
}

test.describe("A device's notifications", () => {
  test.describe('the service worker', () => {
    test.beforeEach(async ({ people, shell }) => {
      await people.signIn();
      await shell.open('/profile');
    });

    test('shows a push under its tag, alerting, with Pilot’s logo and the tower’s badge, keeping when its list was read', { tag: ['@core', '@platform'] }, async ({ page, device }) => {
      const push = pushUnder(page, randomUUID());

      await device.deliver(push);

      await expect
        .poll(() => device.notifications())
        .toEqual([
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

    test('the badge a push names is served, 96 px square, the tower’s silhouette in its alpha', { tag: '@platform' }, async ({ page, device }) => {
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

    test('a second push under its tag replaces the first, alerting', { tag: '@platform' }, async ({ page, device }) => {
      const tag = randomUUID();
      await device.deliver(pushUnder(page, tag));

      await device.deliver(pushUnder(page, tag, { body: 'Which stove?', read_at: LATER }));

      await expect
        .poll(() => device.notifications())
        .toEqual([expect.objectContaining({ tag, body: 'Which stove?', renotify: true, silent: false, read_at: LATER })]);
    });

    test('a push with no list closes nothing: one under another tag stands beside the first', { tag: '@platform' }, async ({ page, device }) => {
      const [first, second] = [randomUUID(), randomUUID()];
      await device.deliver(pushUnder(page, first));
      // Read after the first was pushed, so that only the missing list keeps the first standing.
      await device.deliver(pushUnder(page, second, { read_at: LATER }));

      await expect.poll(() => device.tags()).toEqual([first, second].sort());
    });

    test("a push's list closes every notification not on it pushed before the list was read, one from before decision 88 among them", { tag: '@platform' }, async ({ page, device }) => {
      const [listed, unlisted, later, pushed] = [randomUUID(), randomUUID(), randomUUID(), randomUUID()];
      for (const push of [
        pushUnder(page, listed, { read_at: '2026-01-01T10:00:00.250000+00:00' }),
        pushUnder(page, unlisted, { read_at: '2026-01-01T10:00:00.250000+00:00' }),
        pushBefore88(page, ALARMS),
        pushUnder(page, later, { read_at: '2026-01-01T10:00:02.750000+00:00' }),
      ]) {
        await device.deliver(push);
      }
      await expect.poll(() => device.tags()).toEqual([listed, unlisted, ALARMS, later].sort());

      await device.deliver(pushUnder(page, pushed, { read_at: '2026-01-01T10:00:01.500000+00:00', standing: [listed, pushed, 'outage'] }));

      await expect.poll(() => device.tags()).toEqual([listed, later, pushed].sort());
    });
  });

  test.describe('the closing', () => {
    test("a page's load closes what may no longer stand, read before it; a page of the project closes nothing for being shown", { tag: '@platform' }, async ({
      page,
      people,
      projects,
      shell,
      device,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Lake'), members: [me.handle!] });
      const waits = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION });
      const [handled, later] = [randomUUID(), randomUUID()];
      await shell.open('/profile');
      for (const push of [
        pushUnder(page, waits),
        pushUnder(page, handled),
        pushBefore88(page, project),
        pushBefore88(page, ALARMS),
        pushUnder(page, later, { read_at: LATER }),
      ]) {
        await device.deliver(push);
      }
      await expect.poll(() => device.tags()).toEqual([waits, handled, project, ALARMS, later].sort());

      await shell.open(projectAddress(project));

      await expect.poll(() => device.tags()).toEqual([waits, later].sort());
    });

    test('coming back to the foreground closes what may no longer stand', { tag: '@platform' }, async ({ page, people, projects, shell, device }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Lake'), members: [me.handle!] });
      const waits = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION });
      const handled = randomUUID();
      await shell.open(projectAddress(project));
      await device.hide();
      for (const push of [pushUnder(page, waits), pushUnder(page, handled), pushBefore88(page, ALARMS)]) await device.deliver(push);
      await expect.poll(() => device.tags()).toEqual([waits, handled, ALARMS].sort());

      await device.foreground();

      await expect.poll(() => device.tags()).toEqual([waits]);
    });

    test("hearing that what waits on its person changed closes what no longer stands: an answered ask's", { tag: '@live' }, async ({
      page,
      people,
      projects,
      shell,
      deploymentSse,
      device,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Lake'), members: [me.handle!] });
      const answered = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION });
      const open = await projects.place(project, { kind: 'question', title: 'Which month?', text: QUESTION });
      await shell.open('/profile');
      await deploymentSse.ensureConnected();
      for (const tag of [answered, open]) await device.deliver(pushUnder(page, tag));
      await expect.poll(() => device.tags()).toEqual([answered, open].sort());

      await projects.answer(answered, 'Q1', 'Lake Bled');

      await expect.poll(() => device.tags()).toEqual([open]);
    });

    test("a Quota Overrule closes the week's halt's as the conditions change; the outage's stands", { tag: '@live' }, async ({
      page,
      people,
      shell,
      controller,
      deploymentSse,
      device,
      backendUrl,
    }) => {
      await people.signIn();
      await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
      await shell.open('/profile');
      await deploymentSse.ensureConnected();
      for (const tag of ['week_halt', 'outage']) await device.deliver(pushUnder(page, tag, { title: 'Pilot', url: new URL('/', page.url()).href }));
      await expect.poll(() => device.tags()).toEqual(['outage', 'week_halt']);

      const made = await page.request.post(`${backendUrl}/api/projects/ui/quota-overrules`, { data: { kind: 'allowance' } });
      expect(made.status(), await made.text()).toBe(201);

      try {
        await expect.poll(() => device.tags()).toEqual(['outage']);
      } finally {
        // The overrule spent at its target, 5% over the share, so that the worker's next spec can make one.
        await controller.usage({ seven_day: 0.97, five_hour: 0.1 });
      }
    });
  });
});
