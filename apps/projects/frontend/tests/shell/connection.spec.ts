/**
 * The app's page where its connection or its server fails (F149). The stream is the shell's, and so is the tint of one that
 * is gone, or of a request that has been under way for more than 8 s, one of the app's among them but for the analysis
 * dashboard's (src/lib/call-speed.test.ts; tests/dashboard/events.spec.ts). Where the app's server alone is away nothing
 * covers the page: a press fails with its message, and the page reads everything again by itself once the server is back.
 */

import { isRequestTo } from '../support/api-routes';
import { stopClock } from '../support/clock';
import { test, expect } from '../support/fixtures';
import { pressLandsOn } from '../support/connection';
import { topPage } from '../support/framed-page';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { holdAnswers, noServer } from '../support/network';

const NOTICE = 'The site opens in May.\n';
/** What a notice's Read asks. */
const READ = '/api/projects/ui/items/*/read';

test('the app’s server away alone covers nothing: a press fails with its message, and the page reads its data again by itself once the server answers, whatever later than the stream that is', { tag: '@live' }, async ({
  page,
  people,
  projects,
  timeline,
  around,
  outage,
  hearing,
  toastHelper,
}) => {
  const me = await people.signIn();
  const name = makeUnique('Away');
  const id = await projects.makeWithSession({ name, members: [me.handle!] });
  const item = await projects.place(id, { kind: 'notice', title: 'News', text: NOTICE });
  await page.clock.install();
  await timeline.open(id);
  await hearing.live();
  const notice = timeline.item(item);

  await expectConsoleError(page, /ERR_BLOCKED_BY_CLIENT/);
  const back = await noServer(page, '/api/projects/');
  await notice.read.click();
  await toastHelper.expectErrorToast(/fetch/);
  await expect(notice.read).toBeEnabled();
  // The shell covers a page whose stream is down after 3 s, and a request under way after 8.
  await page.clock.runFor(10_000);
  await expect(around.connection).toHaveCount(0);

  // As the server comes up again Core ends every page's stream, which is back before the server can be reached.
  const later = await projects.place(id, { kind: 'notice', title: 'Later', text: NOTICE });
  await outage.drop();
  await hearing.lost();
  const asked = page.waitForEvent('requestfailed', isRequestTo('/api/projects/ui/conditions'));
  await outage.end();
  await asked;
  await expect(around.connection).toHaveCount(0);
  await expect(timeline.item(later).root).toHaveCount(0);

  await back();
  await expect(timeline.item(later).root).toBeVisible();
  await notice.read.click();
  await expect(notice.root).toHaveAttribute('data-state', 'done');
});

test('a request of the app’s that has been under way for more than 8 s is the shell’s to show, Connecting, over its page and the app in it, until it is answered', { tag: '@platform' }, async ({
  page,
  people,
  projects,
  timeline,
  shell,
  around,
}) => {
  const me = await people.signIn();
  const id = await projects.makeWithSession({ name: makeUnique('Slow'), members: [me.handle!] });
  const item = await projects.place(id, { kind: 'notice', title: 'News', text: NOTICE });
  const notice = timeline.item(item);
  await page.clock.install();
  await timeline.open(id);
  // From here on no time passes for the page but what the test gives it.
  await stopClock(page);

  const answered = await holdAnswers(page, READ);
  const asked = page.waitForRequest(isRequestTo(READ.replace('*', item)));
  await notice.read.click();
  await asked;
  await page.clock.runFor(7_500);
  await expect(around.connection).toHaveCount(0);
  await page.clock.runFor(1_000);
  await expect(around.connectionBadge).toHaveText('Connecting…');
  for (const covered of [around.projectsEntry, shell.side]) expect(await pressLandsOn(topPage(page), (await covered.boundingBox())!)).toBe('shell.connection');
  await expect(notice.read).toBeDisabled();

  await answered();
  await expect(around.connection).toHaveCount(0);
  await page.clock.resume();
  await expect(notice.root).toHaveAttribute('data-state', 'done');
});
