/**
 * A device's notifications (F94.1 to F94.3, F142; DB 642): the service worker shows each push under
 * its `tag`, alerting, with Pilot's logo and the tower's silhouette as its badge, which a phone's
 * status bar shows and no desktop's Chromium draws, and before it shows closes every notification
 * on the device that is not on the push's list of what may stand and was pushed before that list
 * was read. A page of Pilot closes the same by what may stand as it reads it: when it loads, when
 * it comes back to the foreground or from behind the shell's own page, and when it hears that what
 * waits on its person changed. Nothing closes for being shown. A notification from before decision 88,
 * under a project's id or `alarms`, carries no `read_at` and goes at the first check. Run in Chromium's
 * full build with the notifications permission granted, where a push shows.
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
      await shell.open('/projects/draft-new');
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

    test('the app shown again after the shell’s own page closes what may no longer stand', { tag: '@platform' }, async ({
      page,
      people,
      projects,
      shell,
      around,
      profile,
      device,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Lake'), members: [me.handle!] });
      const waits = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION });
      const handled = randomUUID();
      await shell.open(projectAddress(project));
      await around.user.click();
      await around.profileItem.click();
      await expect(profile.root).toBeVisible();
      for (const push of [pushUnder(page, waits), pushUnder(page, handled)]) await device.deliver(push);
      await expect.poll(() => device.tags()).toEqual([waits, handled].sort());

      await page.goBack();

      await expect.poll(() => device.tags()).toEqual([waits]);
    });

    test("hearing that what waits on its person changed closes what no longer stands: an answered ask's", { tag: '@live' }, async ({
      page,
      people,
      projects,
      shell,
      hearing,
      device,
    }) => {
      const me = await people.signIn();
      const project = await projects.makeWithSession({ name: makeUnique('Lake'), members: [me.handle!] });
      const answered = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION });
      const open = await projects.place(project, { kind: 'question', title: 'Which month?', text: QUESTION });
      await shell.open('/projects/draft-new');
      await hearing.settled();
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
      hearing,
      device,
      backendUrl,
    }) => {
      await people.signIn();
      await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
      await shell.open('/projects/draft-new');
      await hearing.settled();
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
