/**
 * An attachment opened after the sign-in ran out, against the real Core and the Keycloak it serves in its test
 * mode: the service worker, which is the shell's, asks for it again, as a picture, as a download and in a tab of
 * its own, where it waits for Keycloak too.
 */

import { randomUUID } from 'node:crypto';
import type { Page, Request } from '@playwright/test';
import { apiPath } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { attachmentAddress } from '../support/page-objects/timeline-page';

const PIXEL = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==', 'base64');
const PHOTO = { title: 'Photo', filename: 'photo.png', content_type: 'image/png', content: PIXEL };
const SITE = { title: 'Camp site', filename: 'site.html', content_type: 'text/html', content: '<p>The camp</p>' };

const RENEWAL = apiPath('/api/core/ui/auth/renew');

const pathOf = (request: Request) => new URL(request.url()).pathname;

const isRenewal = (request: Request) => pathOf(request) === RENEWAL;

/** Signs in again on Keycloak's form, which the browser was led to. */
async function fillIn(page: Page, subject: string): Promise<void> {
  await page.getByLabel('Subject').fill(subject);
  await page.getByLabel('Name').fill('Test Person');
  await page.getByRole('button', { name: 'Sign in' }).click();
}

/** The width of the picture that the tab at an attachment's own address shows. */
const pictureIn = (tab: Page) => tab.evaluate(() => document.images[0]?.naturalWidth);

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
