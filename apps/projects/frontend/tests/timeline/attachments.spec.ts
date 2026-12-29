/**
 * Attachments, reader's material (F17.5, F36), through the app: each opens from the timeline or
 * from its document's body as a tab of its own (F28.5), the document it hangs on a link in its head,
 * and closes to where it was opened; its Markdown and its images are read from its stream, and
 * anything that is no text or image downloads from it. The chips on every item that carries one are
 * src/components/timeline/attachments-everywhere.browser.test.tsx's, a done line's indicator (F13.6)
 * and a long title on a phone attachments.browser.test.tsx's beside it; which view a type has is
 * src/components/overlay/attachment-view.test.ts's, and what is read as text, an SVG among it, and
 * the head attachment-text.browser.test.tsx's and attachment-sheet.browser.test.tsx's there.
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { documentAddress, documentAttachmentAddress } from '../support/page-objects/overlay-page';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import { projectAddress, type AttachedFile } from '../support/projects';

const WORDS = (count: number) => Array.from({ length: count }, (_, index) => `word${index}`).join(' ');
const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const TENT = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const PITCH = '```question id=Q1\n```\n';
const SUMMARY = 'Where we go, what we take and who drives.';
const LONG = `---\nsummary: ${SUMMARY}\n---\n\n${WORDS(160)}\n\n## Which tent?\n\n${TENT}\n## Where do we pitch?\n\n${PITCH}`;

const NOTES: AttachedFile = {
  title: 'Tent notes',
  filename: 'tent-notes.md',
  content_type: 'text/markdown',
  content: '# The tents we looked at\n\nThe dome is lighter.\n',
};
const file = (title: string): AttachedFile => ({
  title,
  filename: `${title.toLowerCase().replaceAll(' ', '-')}.md`,
  content_type: 'text/markdown',
  content: `# ${title}\n`,
});
const PIXEL = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==', 'base64');
// An HTML page is shown as no text: it downloads, 2048 bytes of it.
const PAGE = `<p>${'x'.repeat(2041)}</p>`;

test.describe('Attachments', () => {
  test('open from the timeline in a tab of their own, a Markdown file’s text read from its stream; closing returns to the project', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const [notes] = await projects.attach(decision, [NOTES]);
    await timeline.open(id);

    await timeline.item(decision).attachment(notes).click();
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(id, decision, notes)));
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(overlay.attachment.prose).toContainText('The dome is lighter.');
    // The timeline under it stays the item's, open.
    await expect(timeline.item(decision).block.root).toBeAttached();

    await docTabs.attachment(notes).close.click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(overlay.root).toHaveCount(0);
    await expect(timeline.item(decision).block.root).toBeVisible();
  });

  test('open from a document’s tab as a tab of their own, the chips between the lead and the text, the document a link in its head that shows its tab; Esc closes neither', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: LONG });
    const [notes, map] = await projects.attach(trip, [NOTES, file('Route map')]);
    await overlay.open(id, trip);

    await expect(overlay.attachments).toHaveText(['Tent notes', 'Route map']);
    const order = await overlay.body
      .locator('.column')
      .evaluate((column) => Array.from(column.children).map((child) => child.getAttribute('data-testid') ?? child.className));
    expect(order.slice(0, 3)).toEqual(['overlay.summary', 'timeline.attachments', 'overlay.document']);

    await overlay.attachmentChip(map).click();
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, map));
    await expect(overlay.title).toHaveText('Route map');
    await expect(overlay.sub).toHaveText('Attachment of “The trip”');
    await expect(overlay.attachment.prose.locator('h1')).toHaveText('Route map');
    await expect(overlay.back).toHaveCount(0);
    await expect(overlay.foot).toHaveCount(0);
    expect(await docTabs.keys()).toEqual([`document ${trip}`, `attachment ${map}`]);

    // A link that goes somewhere underlines under the mouse.
    await overlay.documentLink.hover();
    expect(await overlay.documentLink.evaluate((element) => getComputedStyle(element).textDecorationLine)).toBe('underline');
    await overlay.documentLink.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.title).toHaveText('The trip');
    await expect(overlay.summary).toHaveText(SUMMARY);
    await expect(overlay.documentLink).toHaveCount(0);

    await overlay.attachmentChip(notes).click();
    await expect(overlay.title).toHaveText('Tent notes');
    expect(await docTabs.keys()).toEqual([`document ${trip}`, `attachment ${map}`, `attachment ${notes}`]);
    await page.keyboard.press('Escape');
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, notes));
    await expect(overlay.title).toHaveText('Tent notes');
  });

  test('show an image inline from its stream', { tag: '@wire' }, async ({ page, people, projects, overlay }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [pixel] = await projects.attach(notice, [{ title: 'Photo', filename: 'photo.png', content_type: 'image/png', content: PIXEL }]);

    await page.goto(attachmentAddress(id, notice, pixel));
    await expect(overlay.attachment.root).toHaveAttribute('data-view', 'image');
    await expect(overlay.attachment.image).toHaveAttribute('src', `/api/projects/ui/attachments/${pixel}`);
    await expect(overlay.attachment.image).toHaveAttribute('alt', 'Photo');
    await expect.poll(() => overlay.attachment.image.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(1);
  });

  test('show anything else as its title, its file’s name and size, and Download, which downloads it from its stream', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [site] = await projects.attach(notice, [{ title: 'Camp site', filename: 'site.html', content_type: 'text/html', content: PAGE }]);

    await page.goto(attachmentAddress(id, notice, site));
    await expect(overlay.attachment.root).toHaveAttribute('data-view', 'file');
    await expect(overlay.attachment.fileTitle).toHaveText('Camp site');
    await expect(overlay.attachment.size).toHaveText('site.html · 2 KB');
    await expect(overlay.attachment.prose).toHaveCount(0);

    // The download is the opener's, from the window it opens, which a headless browser leaves open:
    // closed here, since the test's end waits five seconds for it.
    const downloaded = page.waitForEvent('download');
    const opened = page.waitForEvent('popup');
    await overlay.attachment.download.click();
    const download = await downloaded;
    expect(download.suggestedFilename()).toBe('site.html');
    expect(download.url()).toMatch(new RegExp(`/api/projects/ui/attachments/${site}$`));
    await (await opened).close();
  });

  test('that an address names under another item opens at its own link, its id deciding; one a document’s address names and no item has reads “The document did not load”', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Attached'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: LONG });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [notes] = await projects.attach(trip, [NOTES]);

    await page.goto(attachmentAddress(id, notice, notes));
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(id, trip, notes)));
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(overlay.sub).toHaveText('Attachment of “The trip”');

    const missing = randomUUID();
    await page.goto(documentAttachmentAddress(id, trip, missing));
    await expect(overlay.failed).toHaveText('The document did not load.');
    await expect(docTabs.attachment(missing).title).toHaveText('Attachment');
    await expect(overlay.documentLink).toHaveCount(0);
  });
});
