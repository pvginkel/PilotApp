/**
 * A member's notifications (F94, F147; DB 226, 313 and 314): an item that waits on the person is
 * pushed to the browser whose page turned them on, as a notification of its own, under the item's id
 * and at its full link (F94.2), alerting, while that page is open. That a page showing the project
 * holds nothing back, and which push sights which item, is
 * backend/tests/services/notification_reconcile_service/'s. The pushes reach the worker's fake push
 * service, which keeps them; the reconcile runs off the request, so a spec waits on what it wrote.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const QUESTION = '```question id=Q1\n```\n';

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
  test('an ask that comes to wait reaches their browser while they are in Pilot', { tag: ['@core', '@platform'] }, async ({ people, projects, shell, profile, browserPush }) => {
    await browserPush.install();
    const me = await people.signIn();
    const name = makeUnique('Lake');
    const projectId = await projects.makeWithSession({ members: [me.handle!], name });
    await profile.open();
    await profile.turnDevice();
    await shell.open('/projects/draft-new');
    await shell.listening();

    const question = await projects.place(projectId, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const link = await projects.linkAt(`${projectAddress(projectId)}/items/${question}`);

    expect(link).toMatch(new RegExp(`^${projectAddress(projectId)}/items/\\d+-which-lake$`));
    await expect.poll(() => browserPush.pushes()).toEqual([pushOf(name, link, question, 'Which lake?')]);
  });
});
