/**
 * A sign-in that runs out under an open page, against the real Core and the Keycloak it serves in its test
 * mode: the page's own calls, which wait for the renewal and are sent again, with Keycloak away and back
 * too; a refusal, which alone leads to the sign-in page; the live stream; a page in use, which renews ahead
 * of the end; and an attachment, which the service worker asks for again, as a picture, as a download and in
 * a tab of its own, where it waits for Keycloak too. When the page renews, and what a call does with each
 * answer, is src/lib/sign-in.test.ts's.
 */

import { randomUUID } from 'node:crypto';
import type { Page, Request, Response } from '@playwright/test';
import { apiParts, apiPath } from '../support/api-routes';
import { watchConnection } from '../support/connection';
import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { getTestEventBuffer, waitForSseEvent } from '../support/helpers/test-events';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';

const QUESTION = 'Where do we pitch?\n\n```question id=Q1\n```\n';
const PIXEL = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==', 'base64');
const PHOTO = { title: 'Photo', filename: 'photo.png', content_type: 'image/png', content: PIXEL };
const SITE = { title: 'Camp site', filename: 'site.html', content_type: 'text/html', content: '<p>The camp</p>' };

const RENEWAL = apiPath('/api/core/ui/auth/renew');
const SELF = apiPath('/api/core/ui/auth/self');
const APP_PAGES = apiPath('/api/projects/ui/people/self/app-pages');

const pathOf = (request: Request) => new URL(request.url()).pathname;

/** The status of each answer to the page's requests that `picks` takes, in the order they came, and the page loads it made since. */
function watched(page: Page, picks: (request: Request) => boolean) {
  const statuses: number[] = [];
  let loads = 0;
  page.on('response', (response) => {
    if (picks(response.request())) statuses.push(response.status());
  });
  page.on('request', (request) => {
    if (request.isNavigationRequest() && request.frame() === page.mainFrame()) loads += 1;
  });
  return { statuses, loads: () => loads };
}

const isRenewal = (request: Request) => pathOf(request) === RENEWAL;
const answerTo = apiParts('/api/projects/ui/items/*/blocks/*/answer');
const isAnswer = (request: Request) => answerTo(pathOf(request)) !== null;

/** Signs in again on Keycloak's form, which the browser was led to. */
async function fillIn(page: Page, subject: string): Promise<void> {
  await page.getByLabel('Subject').fill(subject);
  await page.getByLabel('Name').fill('Test Person');
  await page.getByRole('button', { name: 'Sign in' }).click();
}

/** The width of the picture that the tab at an attachment's own address shows. */
const pictureIn = (tab: Page) => tab.evaluate(() => document.images[0]?.naturalWidth);

test.describe('A sign-in that ran out under an open page', () => {
  test('is renewed once a call comes too late, which is then sent again with its body: done once, on the same page', { tag: ['@core', '@auth'] }, async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const subject = randomUUID();
    const me = await people.signIn({ subject });
    const id = await projects.make({ name: makeUnique('Late'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION, by_pilot: true });
    await timeline.open(id);
    const { block, said } = timeline.item(question);
    await block.answerField.fill('Lake Como');
    const answers = watched(page, isAnswer);
    const renewals = watched(page, isRenewal);

    await people.signInRanOut({ subject });
    await block.answerSend.click();

    await expect(said).toHaveText('Lake Como');
    expect(await projects.block(id, question)).toMatchObject({ answer: 'Lake Como', by: { handle: me.handle } });
    // Turned down once and done once, by one renewal for it and for whatever else the page asked meanwhile.
    expect(answers.statuses).toEqual([401, 204]);
    expect(renewals.statuses).toEqual([200]);
    expect(answers.loads()).toBe(0);
  });

  test('while Keycloak doesn’t answer has what was pressed wait, the page as on a slow connection, and go on by itself once it is back', { tag: '@auth' }, async ({
    page,
    people,
    projects,
    timeline,
    shell,
    auth,
    toastHelper,
  }) => {
    const subject = randomUUID();
    const me = await people.signIn({ subject });
    const id = await projects.make({ name: makeUnique('Away'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION, by_pilot: true });
    await page.clock.install();
    await timeline.open(id);
    const { block, said } = timeline.item(question);
    await block.answerField.fill('Lake Como');
    const moments = await watchConnection(page);
    const answers = watched(page, isAnswer);
    const renewals = watched(page, isRenewal);

    await expectConsoleError(page, /503/);
    await auth.keycloakAway();
    await people.signInRanOut({ subject });
    await block.answerSend.click();
    await expect.poll(() => renewals.statuses.length).toBeGreaterThan(0);
    // The page's clock jumps past the call's 8 s with no time for a beat of the server's, and two beats
    // without a frame close the stream: the jump starts at a beat.
    getTestEventBuffer(page).clear();
    await waitForSseEvent(page, { streamId: 'connection', phase: 'message', event: 'heartbeat' });
    await page.clock.runFor(8_500);
    await expect(shell.connectionBadge).toHaveText('Connecting…');
    // The stream stands: it is the call that waits.
    expect((await moments()).at(-1)).toMatchObject({ online: true, connected: true });
    expect(answers.statuses).toEqual([401]);
    expect(new Set(renewals.statuses)).toEqual(new Set([503]));

    await auth.keycloakBack();
    await page.clock.runFor(5_000);
    await expect(said).toHaveText('Lake Como');
    await expect(shell.connection).toHaveCount(0);
    expect(answers.statuses).toEqual([401, 204]);
    expect(answers.loads()).toBe(0);
    await toastHelper.expectNoToast();
  });

  test('and that Keycloak refuses to renew leads to its form, and from there back to the same address', { tag: '@auth' }, async ({
    page,
    people,
    projects,
    timeline,
    auth,
    frontendUrl,
  }) => {
    const subject = randomUUID();
    const me = await people.signIn({ subject });
    const id = await projects.make({ name: makeUnique('Over'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION, by_pilot: true });
    await timeline.open(id);
    const { block, said } = timeline.item(question);
    await block.answerField.fill('Lake Como');

    await people.signInRanOut({ subject });
    await auth.endSignIns();
    await block.answerSend.click();
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    expect(new URL(page.url()).origin).not.toBe(frontendUrl);
    expect((await page.context().cookies(frontendUrl)).map((cookie) => cookie.name)).not.toContain('refresh_token');

    await fillIn(page, subject);
    await expect(page).toHaveURL(`${frontendUrl}${projectAddress(id)}`);
    await block.answerField.fill('Lake Garda');
    await block.answerSend.click();
    await expect(said).toHaveText('Lake Garda');
  });

  test('is renewed for the live stream too, which the server refuses with it', { tag: '@live' }, async ({ page, people, shell, deploymentSse }) => {
    const subject = randomUUID();
    await people.signIn({ subject });
    await shell.open('/profile');
    const { requestId } = await deploymentSse.ensureConnected();
    const renewals = watched(page, isRenewal);

    await people.signInRanOut({ subject });
    const refused = waitForSseEvent(page, { streamId: 'connection', phase: 'message', event: 'rejected' });
    await page.evaluate(() => window.__sseForceReconnect!());
    await refused;

    await expect.poll(() => deploymentSse.getStatus()).toMatchObject({ isConnected: true });
    expect((await deploymentSse.getStatus()).requestId).not.toBe(requestId);
    expect(renewals.statuses).toEqual([200]);
  });
});

test.describe('A page in use', () => {
  test('renews its sign-in ahead of the end, so that no call of its comes too late', { tag: '@auth' }, async ({ page, people, auth, shell }) => {
    const subject = randomUUID();
    await people.signIn({ subject });
    // Within the minute before its end, from which on its renewal is due.
    await auth.createSession({ subject, name: 'Test Person', roles: ['editor'], expiresIn: 55 });
    const all = watched(page, () => true);
    const renewals = watched(page, isRenewal);
    await shell.open('/profile');
    await shell.listening();
    expect(renewals.statuses).toEqual([]);

    const renewed = page.waitForResponse((response: Response) => isRenewal(response.request()));
    const beat = page.waitForResponse((response: Response) => pathOf(response.request()) === APP_PAGES);
    await page.mouse.move(100, 100);
    expect((await renewed).status()).toBe(200);
    expect((await beat).status()).toBe(201);
    expect(all.statuses).not.toContain(401);
  });

  test('stays open where the read of who is signed in alone fails', { tag: '@cache' }, async ({ page, people, auth, shell, profile }) => {
    await people.signIn();
    await shell.open('/profile');
    await expectConsoleError(page, /503/);
    await auth.forceError(503);

    // A write has every query read again, that one among them.
    const self = page.waitForResponse((response: Response) => pathOf(response.request()) === SELF);
    await profile.turnAlarms();
    expect((await self).status()).toBe(503);
    await expect(profile.alarms).toHaveAttribute('aria-checked', 'false');
    await expect(shell.topBar).toBeVisible();
    await expect(page.getByTestId('auth.gate.error')).toHaveCount(0);
  });
});

test.describe('An attachment, the first thing pressed on a page left alone for longer than an access token lasts', () => {
  test('shows its picture', { tag: '@platform' }, async ({ people, projects, timeline, overlay, device }) => {
    const subject = randomUUID();
    const me = await people.signIn({ subject });
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [photo] = await projects.attach(notice, [PHOTO]);
    await timeline.open(id);
    await device.controlled();

    await people.signInRanOut({ subject });
    // No pointer moves, so that the page asks for nothing of its own and has no renewal under way.
    await timeline.item(notice).attachment(photo).dispatchEvent('click');
    await expect.poll(() => overlay.attachment.image.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(1);
  });

  test('downloads in the tab that it opens', { tag: '@platform' }, async ({ page, people, projects, overlay, device }) => {
    const subject = randomUUID();
    const me = await people.signIn({ subject });
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [site] = await projects.attach(notice, [SITE]);
    await page.goto(attachmentAddress(id, notice, site));
    await expect(overlay.attachment.fileTitle).toHaveText('Camp site');
    await device.controlled();

    await people.signInRanOut({ subject });
    // The window it opens stays open in a headless browser, and is closed here (timeline/attachments.spec.ts).
    const downloaded = page.waitForEvent('download');
    const opened = page.waitForEvent('popup');
    await overlay.attachment.download.dispatchEvent('click');
    expect((await downloaded).suggestedFilename()).toBe('site.html');
    await (await opened).close();
  });

  test('is still there in a tab of its own that is loaded again later, and once its sign-in is over leads to sign in and back', { tag: '@platform' }, async ({
    page,
    context,
    people,
    projects,
    shell,
    auth,
    device,
    frontendUrl,
  }) => {
    const subject = randomUUID();
    const me = await people.signIn({ subject });
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [photo] = await projects.attach(notice, [PHOTO]);
    const address = `${frontendUrl}/api/projects/ui/attachments/${photo}`;
    await shell.open('/profile');
    await device.controlled();
    const tab = await context.newPage();
    // No page of Pilot's is left that would renew the sign-in for the tab.
    await page.goto('about:blank');

    await people.signInRanOut({ subject });
    await tab.goto(address);
    expect(await pictureIn(tab)).toBe(1);

    await people.signInRanOut({ subject });
    await tab.reload();
    expect(await pictureIn(tab)).toBe(1);

    await people.signInRanOut({ subject });
    await auth.endSignIns();
    await tab.reload();
    await fillIn(tab, subject);
    await expect(tab).toHaveURL(address);
    await expect.poll(() => pictureIn(tab)).toBe(1);
  });

  test('waits in its tab while Keycloak doesn’t answer, and is there by itself once it is back', { tag: '@platform' }, async ({
    page,
    context,
    people,
    projects,
    shell,
    auth,
    device,
    frontendUrl,
  }) => {
    const subject = randomUUID();
    const me = await people.signIn({ subject });
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [photo] = await projects.attach(notice, [PHOTO]);
    const address = `${frontendUrl}/api/projects/ui/attachments/${photo}`;
    await shell.open('/profile');
    await device.controlled();
    const tab = await context.newPage();
    // No page of Pilot's is left, so that every renewal is asked for by the service worker.
    await page.goto('about:blank');
    const renewals: number[] = [];
    context.on('response', (response) => {
      if (isRenewal(response.request())) renewals.push(response.status());
    });

    await auth.keycloakAway();
    await people.signInRanOut({ subject });
    const opened = tab.goto(address);
    await expect.poll(() => renewals.length).toBeGreaterThan(1);
    expect(new Set(renewals)).toEqual(new Set([503]));

    await auth.keycloakBack();
    await opened;
    await expect(tab).toHaveURL(address);
    expect(await pictureIn(tab)).toBe(1);
    expect(renewals.at(-1)).toBe(200);
  });
});
