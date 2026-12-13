/**
 * A member's notifications (F94, F147; `database.md` assertions 226, 313 and 314): each item that
 * waits on the person is pushed to their browser as a notification of its own, under the item's
 * id and at its full link (F94.2), alerting, whether or not a page of theirs is open, the project's page
 * included. A push their browser took writes the item's sighting, and a page writes none. The
 * pushes reach the worker's fake push service, which keeps them; the reconcile runs off the
 * request, so a spec waits on what it wrote.
 */

import type { Page, Response } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import { projectAddress } from '../support/projects';
import type { FormTestEvent } from '@/lib/test/test-events';

const QUESTION = '```question id=Q1\n```\n';
const PAGES = '/api/people/self/app-pages';

/** The page's next first beat, answered. */
function firstBeat(page: Page): Promise<Response> {
  return page.waitForResponse((response) => response.request().method() === 'POST' && new URL(response.request().url()).pathname === PAGES);
}

/** The push of the item, at `link`, its full link's path, as the browser decrypts it: what may stand on the person's devices names it. */
function pushOf(name: string, link: string, itemId: string, body: string) {
  return {
    title: name,
    body,
    tag: itemId,
    url: new URL(link, process.env.FRONTEND_URL).href,
    renotify: true,
    read_at: expect.any(String),
    standing: expect.arrayContaining([itemId, 'outage']),
    urgency: 'high',
    ttl: 86400,
  };
}

test.describe("A member's notifications", () => {
  test('an ask that comes to wait reaches their browser while they are in Pilot', async ({ people, projects, shell, profile, browserPush }) => {
    await browserPush.install();
    const me = await people.signIn();
    const name = makeUnique('Lake');
    const projectId = await projects.makeWithSession({ members: [me.handle!], name });
    await shell.open('/profile');
    await shell.listening();
    await profile.turnDevice();

    const question = await projects.place(projectId, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const link = await projects.linkAt(`${projectAddress(projectId)}/items/${question}`);

    expect(link).toMatch(new RegExp(`^${projectAddress(projectId)}/items/\\d+-which-lake$`));
    await expect.poll(() => browserPush.pushes()).toEqual([pushOf(name, link, question, 'Which lake?')]);
  });

  test('a page showing the project holds nothing back and sights nothing: each ask is a push of its own', async ({ page, people, projects, projectList, shell, browserPush }) => {
    await browserPush.install();
    const me = await people.signIn();
    const name = makeUnique('Camp');
    const projectId = await projects.makeWithSession({ members: [me.handle!], name });
    await projectList.open(projectId);
    await shell.listening();
    const first = firstBeat(page);
    const turnedOn = waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'shell.notifications-offer' && event.phase === 'success');

    // The tap is the person's input, on which the page beats with the project it shows.
    await shell.offerOn.click();

    expect((await first).request().postDataJSON()).toEqual({ project_id: projectId });
    await turnedOn;
    const tent = await projects.place(projectId, { kind: 'question', title: 'Which tent?', text: QUESTION });
    const site = await projects.place(projectId, { kind: 'question', title: 'Which site?', text: QUESTION });

    const [tentLink, siteLink] = [await projects.linkAt(`${projectAddress(projectId)}/items/${tent}`), await projects.linkAt(`${projectAddress(projectId)}/items/${site}`)];

    await expect
      .poll(() => browserPush.pushes())
      .toEqual([pushOf(name, tentLink, tent, 'Which tent?'), pushOf(name, siteLink, site, 'Which site?')]);
    await expect.poll(() => projects.sightings(projectId, me.handle!)).toEqual([tent, site].sort());
  });
});
