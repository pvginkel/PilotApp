/**
 * A sign-in that ran out under the app, against the real Core and the Keycloak it serves in its test mode: a call
 * of the app's that comes too late, for which the shell renews the sign-in, or waits for Keycloak; and an attachment,
 * which the service worker, the shell's too, asks for again, as a picture, as a download and in a tab of its own, where
 * it waits for Keycloak too. Which call waits for which renewal is pilot-core-frame's signed-in-calls.test.ts's, and when
 * the shell renews by itself and what it does where it can't is Core's suite's.
 */

import { randomUUID } from 'node:crypto';
import type { Page, Request } from '@playwright/test';
import { apiParts, apiPath } from '../support/api-routes';
import { stopClock } from '../support/clock';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { attachmentAddress } from '../support/page-objects/timeline-page';

const QUESTION = 'Where do we pitch?\n\n```question id=Q1\n```\n';
const PIXEL = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==', 'base64');
const PHOTO = { title: 'Photo', filename: 'photo.png', content_type: 'image/png', content: PIXEL };
const SITE = { title: 'Camp site', filename: 'site.html', content_type: 'text/html', content: '<p>The camp</p>' };

const RENEWAL = apiPath('/api/core/ui/auth/renew');

const pathOf = (request: Request) => new URL(request.url()).pathname;

const isRenewal = (request: Request) => pathOf(request) === RENEWAL;
const answerTo = apiParts('/api/projects/ui/items/*/blocks/*/answer');

/** Signs in again on Keycloak's form, which the browser was led to. */
async function fillIn(page: Page, subject: string): Promise<void> {
  await page.getByLabel('Subject').fill(subject);
  await page.getByLabel('Name').fill('Test Person');
  await page.getByRole('button', { name: 'Sign in' }).click();
}

/** The width of the picture that the tab at an attachment's own address shows. */
const pictureIn = (tab: Page) => tab.evaluate(() => document.images[0]?.naturalWidth);

test('A call of the app’s that comes too late for the sign-in is sent once more with its body once the shell has renewed that: done once, on the same page', { tag: ['@core', '@auth'] }, async ({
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
  const answers: number[] = [];
  const renewals: [by: 'the shell' | 'the app', status: number][] = [];
  let loads = 0;
  page.on('response', (response) => {
    const request = response.request();
    if (answerTo(pathOf(request)) !== null) answers.push(response.status());
    if (isRenewal(request)) renewals.push([request.frame().parentFrame() === null ? 'the shell' : 'the app', response.status()]);
  });
  page.on('request', (request) => {
    if (request.isNavigationRequest()) loads += 1;
  });

  await people.signInRanOut({ subject });
  await block.answerSend.click();

  await expect(said).toHaveText('Lake Como');
  expect(await projects.block(id, question)).toMatchObject({ answer: 'Lake Como', by: { handle: me.handle } });
  // Turned down once and done once.
  expect(answers).toEqual([401, 204]);
  // Another call that was turned down before this renewal can have asked for the next.
  expect([...new Set(renewals.map(String))]).toEqual(['the shell,200']);
  expect(loads).toBe(0);
});

test('A call of the app’s that comes too late while Keycloak doesn’t answer waits, the page as on a slow connection, and is done once by itself when Keycloak is back', { tag: '@auth' }, async ({
  page,
  people,
  projects,
  timeline,
  around,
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
  const answers: number[] = [];
  const renewals: number[] = [];
  let loads = 0;
  page.on('response', (response) => {
    if (answerTo(pathOf(response.request())) !== null) answers.push(response.status());
    if (isRenewal(response.request())) renewals.push(response.status());
  });
  page.on('request', (request) => {
    if (request.isNavigationRequest()) loads += 1;
  });
  await expectConsoleError(page, /503/);
  // From here on no time passes for the page but what the test gives it.
  await stopClock(page);

  await auth.keycloakAway();
  await people.signInRanOut({ subject });
  await block.answerSend.click();
  await expect.poll(() => renewals.length).toBeGreaterThan(0);
  await page.clock.runFor(7_500);
  await expect(around.connection).toHaveCount(0);
  await page.clock.runFor(1_000);
  await expect(around.connectionBadge).toHaveText('Connecting…');
  expect(answers).toEqual([401]);
  expect(new Set(renewals)).toEqual(new Set([503]));

  await auth.keycloakBack();
  await page.clock.resume();
  await expect(said).toHaveText('Lake Como');
  await expect(around.connection).toHaveCount(0);
  expect(await projects.block(id, question)).toMatchObject({ answer: 'Lake Como', by: { handle: me.handle } });
  expect(answers).toEqual([401, 204]);
  expect(loads).toBe(0);
  await toastHelper.expectNoToast();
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
    await shell.open();
    await device.controlled();
    const tab = topPage(await context.newPage());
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
    await shell.open();
    await device.controlled();
    const tab = topPage(await context.newPage());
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
