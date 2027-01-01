/**
 * A dropped connection (F149, the UI pile's M12): while the browser's connection to Pilot's server
 * is down, the whole page lies under the scrim, taking every click,
 * with a badge in its middle: the loader before "Connecting…", or "Retrying…" once an attempt to
 * open the stream has failed. It lifts at once when the connection is back, and the stream's
 * return reads everything again. Down is the live stream gone for more than 3 s after it stood, or
 * the browser offline. One that is slow, a request under way for more than 8 s, but the analysis
 * dashboard's (src/lib/call-speed.test.ts; tests/dashboard/events.spec.ts), is the shell's to
 * show, over its page and the app in it. The stream is opened again for
 * as long as it takes, the waits src/lib/sse-retry.test.ts's, and at once when the browser is back
 * online, and no toast asks for a reload (F112). The tint over an open dialog and an open menu is
 * src/components/shell/connection-tint.browser.test.tsx's. The server's heartbeat, every 5 s, is an
 * event the page times: a stream that has heard nothing for two beats died without saying so, and is
 * opened again, so that a connection that died silently tints at most 13 s after its last frame.
 *
 * The drop and the silence run on both of the stream's paths: the direct EventSource in every run,
 * and the SharedWorker, which production's browsers take, in preview mode only, since the dev
 * server never uses it.
 *
 * The page's waits are not lived through: its clock (`page.clock`) is moved on over them, what the
 * network brings meanwhile still the server's. The SharedWorker's clock is its own and is waited for.
 * That clock runs on while the test does, so a time is measured between moments of the page's own
 * record, never up to when the test came to look.
 */

import { isRequestTo } from '../support/api-routes';
import { stopClock } from '../support/clock';
import { test, expect } from '../support/fixtures';
import { firstMoment, lastHeard, pageNow, pressLandsOn, watchConnection } from '../support/connection';
import { topPage } from '../support/framed-page';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { getTestEventBuffer, waitForSseEvent } from '../support/helpers/test-events';
import { holdAnswers } from '../support/network';

const NOTICE = 'The site opens in May.\n';
/** What a notice's Read asks. */
const READ = '/api/projects/ui/items/*/read';

const PREVIEW_ONLY_REASON = 'Needs PLAYWRIGHT_PREVIEW_MODE=true: the Vite dev server never uses the SharedWorker';

/** The longest the page waits before it opens the stream again (src/lib/sse-retry.ts). */
const BACKOFF = 5_000;

const PATHS = [
  { name: 'direct EventSource', query: '', sharedWorker: false },
  { name: 'SharedWorker', query: '?__sharedWorker', sharedWorker: true },
] as const;

for (const path of PATHS) {
  test.describe(`A dropped connection (${path.name})`, { tag: path.sharedWorker ? ['@preview'] : [] }, () => {
    test.skip(path.sharedWorker && process.env.PLAYWRIGHT_PREVIEW_MODE !== 'true', PREVIEW_ONLY_REASON);

    test('tints the whole page 3 s after the stream went, Retrying once an attempt failed, taking every click; it lifts at once when the stream is back, which reads everything again', { tag: '@live' }, async ({
      page,
      people,
      projects,
      projectList,
      shell,
      outage,
      deploymentSse,
      toastHelper,
    }) => {
      const me = await people.signIn();
      const name = makeUnique('Mine');
      await projects.make({ name, members: [me.handle!] });
      await page.clock.install();
      await shell.open(`/${path.query}`);
      await deploymentSse.ensureConnected();
      const connected = async () => (await deploymentSse.getStatus()).isConnected;
      const moments = await watchConnection(page);
      const start = await pageNow(page);

      await outage.drop();
      await expect.poll(connected).toBe(false);
      await page.clock.runFor(4_000);
      await expect(shell.connectionBadge).toHaveText('Retrying…');
      const recorded = await moments();
      const dropped = firstMoment(recorded, start, (moment) => !moment.connected);
      const tinted = firstMoment(recorded, start, (moment) => moment.badge !== null);
      expect(tinted.at - dropped.at).toBeGreaterThanOrEqual(2_800);
      expect(tinted.at - dropped.at).toBeLessThan(4_500);

      // Every press lands on the tint, the list's included.
      const plus = (await page.getByTestId('projects.new').boundingBox())!;
      for (const box of [plus, (await projectList.tab(name).boundingBox())!]) expect(await pressLandsOn(page, box)).toBe('shell.connection');
      const before = page.url();
      await page.mouse.click(plus.x + plus.width / 2, plus.y + plus.height / 2);
      await toastHelper.expectNoToast();
      expect(page.url()).toBe(before);

      // A project made while the stream is down: the browser does not hear of it.
      const later = makeUnique('Later');
      await projects.make({ name: later, members: [me.handle!] });
      await expect(projectList.tab(later)).toHaveCount(0);

      const back = await pageNow(page);
      await outage.end();
      await page.clock.runFor(BACKOFF);
      await expect(shell.connection).toHaveCount(0, { timeout: 10_000 });
      const after = await moments();
      const returned = firstMoment(after, back, (moment) => moment.connected);
      const lifted = firstMoment(after, back, (moment) => moment.badge === null);
      expect(Math.abs(lifted.at - returned.at)).toBeLessThan(200);
      await expect(projectList.tab(later)).toBeVisible();
    });

    test('a connection that died silently is gone two beats after its last frame, and tints the page at most 13 s after it', { tag: '@live' }, async ({
      page,
      people,
      shell,
      outage,
      deploymentSse,
    }) => {
      await people.signIn();
      await page.clock.install();
      await shell.open(`/${path.query}`);
      await deploymentSse.ensureConnected();
      const moments = await watchConnection(page);

      // The connection dies without saying so, and the attempts to open another fail. The page times
      // the direct stream; the worker times its own.
      await outage.silence();
      const silentAt = await pageNow(page);
      const heard = await lastHeard(page);
      if (!path.sharedWorker) await page.clock.runFor(10_000);
      await expect.poll(async () => (await deploymentSse.getStatus()).isConnected, { timeout: 30_000 }).toBe(false);
      await page.clock.runFor(3_000);
      await expect(shell.connectionBadge).toHaveText('Retrying…');
      const recorded = await moments();
      const gone = firstMoment(recorded, heard, (moment) => !moment.connected);
      const tinted = firstMoment(recorded, heard, (moment) => moment.badge !== null);
      // Its last frame came no earlier than the last the page tells of, and before the silence: two
      // beats after that frame it is gone, and the page is tinted 3 s later.
      expect(gone.at - heard).toBeGreaterThan(8_000);
      expect(gone.at - silentAt).toBeLessThanOrEqual(10_500);
      expect(tinted.at - silentAt).toBeLessThanOrEqual(13_500);

      await outage.end();
      await page.clock.runFor(BACKOFF);
      await expect(shell.connection).toHaveCount(0, { timeout: 10_000 });
    });
  });
}

test.describe('A dropped connection', () => {
  test('tints at once while the browser is offline, and opens the stream at once when it is back online', { tag: '@platform' }, async ({
    page,
    context,
    people,
    shell,
    deploymentSse,
  }) => {
    await people.signIn();
    await page.clock.install();
    await shell.open();
    await deploymentSse.ensureConnected();
    const moments = await watchConnection(page);
    await expectConsoleError(page, /ERR_INTERNET_DISCONNECTED/);

    await context.setOffline(true);
    try {
      await expect(shell.connection).toBeVisible();
      let recorded = await moments();
      const offline = firstMoment(recorded, 0, (moment) => !moment.online);
      const tinted = firstMoment(recorded, offline.at, (moment) => moment.badge !== null);
      // Well before the 3 s a stream that went waits.
      expect(tinted.at - offline.at).toBeLessThan(1_500);

      // Each attempt fails, and it goes on trying: the backoff has waited its longest, 5 s, twice, and waits it again.
      await page.evaluate(() => window.__sseForceReconnect!());
      const waits = [1_000, 2_000, 4_000, 5_000, 5_000];
      while ((await moments()).at(-1)!.opened <= waits.length) await page.clock.runFor(250);
      recorded = await moments();
      /** When the page opened its nth stream. */
      const openedAt = (n: number) => firstMoment(recorded, offline.at, (moment) => moment.opened === n).at;
      for (const [index, wait] of waits.entries()) expect(openedAt(index + 2) - openedAt(index + 1)).toBeGreaterThan(wait - 500);

      await context.setOffline(false);
      await expect(shell.connection).toHaveCount(0);
      recorded = await moments();
      const online = firstMoment(recorded, openedAt(waits.length + 1), (moment) => moment.online);
      const stands = firstMoment(recorded, online.at, (moment) => moment.connected);
      // The stream that stands was opened well before the backoff's next attempt; how soon it stood then is the server's.
      expect(openedAt(stands.opened) - online.at).toBeLessThan(2_500);
    } finally {
      await context.setOffline(false);
    }
  });

  test('a quiet stream stands on its heartbeat, every 5 s, an event the page hears', { tag: '@live' }, async ({ page, people, shell, deploymentSse }) => {
    await people.signIn();
    await page.clock.install();
    await shell.open();
    await deploymentSse.ensureConnected();
    const moments = await watchConnection(page);

    // Two heartbeats, then most of two beats by the page's clock: without the second the stream would
    // be gone by then. The server beats once the stream has been idle a beat, so any other frame puts
    // the next beat back, such as the event a session another spec left starting sends everyone when
    // its start fails: each beat is timed from the frame the page heard before it, on the page's
    // clock, which stamps the events.
    const buffer = getTestEventBuffer(page);
    buffer.clear();
    let before = Date.parse(await page.evaluate(() => new Date().toISOString()));
    for (let beat = 0; beat < 2; beat++) {
      await waitForSseEvent(page, { streamId: 'connection', phase: 'message', event: 'heartbeat', timeoutMs: 20_000 });
    }
    for (const frame of buffer.snapshot(0).events) {
      if (frame.kind !== 'sse' || frame.phase !== 'message') continue;
      const at = Date.parse(frame.timestamp);
      if (frame.streamId === 'connection' && frame.event === 'heartbeat') {
        expect(at - before, 'a beat at most 8 s after the frame before it').toBeLessThan(8_000);
      }
      before = at;
    }
    const heard = await lastHeard(page);
    await page.clock.runFor(9_000);
    // Up to 9 s after the last frame the page's record holds one moment: the stream stood, and no other was opened.
    const stood = (await moments()).filter((moment) => moment.at < heard + 9_000);
    expect(stood).toMatchObject([{ connected: true, opened: 0 }]);
  });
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
