/**
 * The desktop's documents in tabs (F28.1, F28.4, F28.5, F28.8, F97, F110): what opens as a
 * document opens as a tab in the timeline's place, the side panel beside it, the tab line the
 * head's last row while one is open, on the head's tint — the timeline first and never closed, a tab per document at
 * the line's end in the order opened, a document already open showing its tab, each tab's cross
 * and the middle button closing it, *Close all* at its far right, the line scrolling where the
 * tabs do not fit — and hidden once the last one closes. Closing the tab showing shows the one
 * that showed before it; Done closes its tab; Esc closes none; a tab has no maximize, backdrop or
 * cross. An attachment is a tab of its own, its document a link in its head. Each tab keeps its
 * scroll while another shows, the timeline's included. The address follows the tab showing, a
 * tab's change replacing the browser's entry, an item's document's tab at the item's link
 * (F185.4), and a document's address reached cold opens its tab, the bar then holding that link.
 * A draft's first tab is its definition chat. Each project's line, its tab showing and the order
 * the tabs showed in are kept in the browser (F133): after a reload the line is as it was left, a
 * document's reload landing on the timeline at its item, the document's tab one press away, the
 * project's own address shows its timeline beside it, and its row in the list, the
 * narrow width's drawer's too, but not a phone's home's, brings back the tab it was left on, at the tab's address in the entry's place, but
 * the row of the project on screen, which goes to the project's own address (F1.6), in the entry's
 * place too, so that Back leaves the project (P-225). A tab is kept by its path within the project,
 * and one a browser kept by its address still opens, at the project's own (P-261).
 */

import type { Page } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { documentAddress, documentAttachmentAddress, handbookAddress, journalAddress, projectDocumentAddress, PROJECT_DOCUMENT_ICONS } from '../support/page-objects/overlay-page';
import { addressOf, attachmentAddress } from '../support/page-objects/timeline-page';
import { projectAddress, type AttachedFile } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

const WORDS = (count: number) => Array.from({ length: count }, (_, index) => `word${index}`).join(' ');
const TENT = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const PITCH = '```question id=Q1\n```\n';
/** A document long enough to be a card on the timeline, whose Open opens it. */
const card = (title: string) => `---\ntitle: ${title}\n---\n\n${WORDS(160)}\n\n## Which tent?\n\n${TENT}\n## Where do we pitch?\n\n${PITCH}`;
const LONG_TEXT = (title: string) =>
  `---\ntitle: ${title}\n---\n\n${Array.from({ length: 40 }, (_, index) => `Paragraph ${index + 1} of ${title}.`).join('\n\n')}\n`;
const NOTES: AttachedFile = { title: 'Tent notes', filename: 'tent-notes.md', content_type: 'text/markdown', content: '# The tents we looked at\n' };

/** The order the project's tabs last showed in, as the browser keeps its line (F133). */
const seenOf = (page: Page, projectId: string) =>
  page.evaluate((id) => (JSON.parse(localStorage.getItem('pilot')!) as { lines: Record<string, { seen: string[] }> }).lines[id]?.seen, projectId);

test.describe('Documents in tabs', () => {
  test('a document opens as a tab in the timeline’s place, the side panel beside it, under the tab line, the head’s last row: the timeline first, a tab per document in the order opened, one already open showing its tab', async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Tabs'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    const route = await projects.place(id, { kind: 'document', title: 'The route', text: card('The route') });
    await timeline.open(id);
    await expect(docTabs.root).toHaveCount(0);
    const feed = (await timeline.root.boundingBox())!;

    await timeline.item(trip).card.open.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(docTabs.first).toHaveText('Timeline');
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'false');
    expect(await docTabs.keys()).toEqual([`document ${trip}`]);
    await expect(docTabs.document(trip).title).toHaveText('The trip');
    await expect(docTabs.document(trip).root).toHaveAttribute('title', 'The trip');
    await expect(docTabs.document(trip).show).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.title).toHaveText('The trip');
    await expect(overlay.root).toHaveAttribute('role', 'tabpanel');

    // The line stands under the head's rows, and the tab takes what the timeline took under it.
    const head = (await projectHead.root.boundingBox())!;
    const line = (await docTabs.root.boundingBox())!;
    expect(line.y).toBeCloseTo(head.y + head.height, 0);
    // The line stands on the head's tint, the project list's, and the tab showing on the page's colour.
    const tint = await cssColour(page, 'hsl(var(--side))');
    await expect(projectHead.root).toHaveCSS('background-color', tint);
    await expect(docTabs.root).toHaveCSS('background-color', tint);
    await expect(docTabs.document(trip).root).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--background))'));
    const tab = (await overlay.root.boundingBox())!;
    const side = (await panel.root.boundingBox())!;
    expect(tab.x).toBe(feed.x);
    expect(tab.y).toBeCloseTo(line.y + line.height, 0);
    expect(tab.x + tab.width).toBe(side.x);
    expect(tab.y + tab.height).toBe(feed.y + feed.height);
    // The timeline stays drawn under it, taking no focus.
    await expect(timeline.root).toHaveAttribute('inert', '');

    await docTabs.first.click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    await timeline.item(route).card.open.click();
    await expect(overlay.title).toHaveText('The route');
    expect(await docTabs.keys()).toEqual([`document ${trip}`, `document ${route}`]);

    // Opened again, a document already open shows its tab, at the line's end no second one.
    await docTabs.first.click();
    await timeline.item(trip).card.open.click();
    expect(await docTabs.keys()).toEqual([`document ${trip}`, `document ${route}`]);
    await expect(docTabs.document(trip).show).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.title).toHaveText('The trip');

    await docTabs.document(route).show.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, route)));
    await expect(overlay.title).toHaveText('The route');
  });

  test('closing the tab showing shows the one that showed before it, the middle button closes a tab, Close all every one, and the line hides once the last closes', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Close'), members: [me.handle!] });
    const [a, b, c, d, e] = await Promise.all(
      ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo'].map((title) => projects.place(id, { kind: 'document', title, text: card(title) })),
    );
    await timeline.open(id);
    await panel.documentsTab.click();
    // Each opened once the one before it shows: an address gone to while one is read is the one read.
    for (const each of [a, b, c, d, e]) {
      await panel.document(each).root.click();
      await expect(docTabs.document(each).show).toHaveAttribute('aria-selected', 'true');
    }
    // Shown in the order d, b, the line a to e: closing b goes back to d, neither of its neighbours
    // nor the line's last tab.
    await docTabs.document(d).show.click();
    await docTabs.document(b).show.click();
    await docTabs.document(b).close.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, d)));
    await expect(overlay.title).toHaveText('Delta');
    expect(await docTabs.keys()).toEqual([a, c, d, e].map((each) => `document ${each}`));
    // The cross took its tab away under the focus: the tab showing has it.
    await expect(docTabs.document(d).show).toBeFocused();
    // Shown in the order the timeline, c: closing c goes back to the timeline.
    await docTabs.first.click();
    await docTabs.document(c).show.click();
    await docTabs.document(c).close.click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(overlay.root).toHaveCount(0);
    expect(await docTabs.keys()).toEqual([a, d, e].map((each) => `document ${each}`));

    // Closing a tab that is not showing leaves the tab showing as it is.
    await docTabs.document(d).show.click();
    for (const each of [a, e]) await docTabs.document(each).root.click({ button: 'middle' });
    expect(await docTabs.keys()).toEqual([`document ${d}`]);
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, d)));
    await expect(overlay.title).toHaveText('Delta');

    await docTabs.document(d).close.click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.root).toHaveCount(0);

    await timeline.item(a).card.open.click();
    await expect(docTabs.document(a).show).toHaveAttribute('aria-selected', 'true');
    await docTabs.first.click();
    await timeline.item(b).card.open.click();
    await expect(docTabs.document(b).show).toHaveAttribute('aria-selected', 'true');
    await expect(docTabs.closeAll).toHaveAttribute('aria-label', 'Close all documents');
    await docTabs.closeAll.click();
    await expect(docTabs.root).toHaveCount(0);
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
  });

  test('Done closes its tab, showing the one before it; Esc closes none; a tab has no maximize, backdrop or cross of its own', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Done'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    await timeline.open(id);
    await timeline.item(trip).card.open.click();

    await expect(overlay.maximize).toHaveCount(0);
    await expect(overlay.close).toHaveCount(0);
    await expect(overlay.backdrop).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(overlay.root).toBeVisible();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));

    await overlay.blockAt('D1').option('Tunnel').click();
    // One press that writes at a time (F148): the next waits for this one's answer.
    await expect(overlay.blockAt('D1').answered).toBeVisible();
    await overlay.blockAt('Q1').answerField.fill('By the lake');
    await overlay.blockAt('Q1').answerSend.click();
    await overlay.send.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(timeline.item(trip).root).toHaveAttribute('data-state', 'done');
  });

  test('the address follows the tab showing, each change replacing the browser’s entry, so that Back leaves the project, an item’s document’s tab at the item’s link; a document’s address reached cold opens its tab, the bar then holding the link', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Address'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    const route = await projects.place(id, { kind: 'document', title: 'The route', text: card('The route') });
    await page.goto('/profile');
    await timeline.open(id);

    await timeline.item(trip).card.open.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await docTabs.first.click();
    await expect(page).toHaveURL(projectAddress(id));
    await timeline.item(route).card.open.click();
    await docTabs.document(trip).show.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    // A segment of a card opens its document at the block's address, its tab showing.
    await docTabs.first.click();
    await timeline.item(route).segment('D1').click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, route, 'D1')));
    await expect(docTabs.document(route).show).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.title).toHaveText('The route');

    await page.goBack();
    await expect(page).toHaveURL('/profile');

    await page.goto(documentAddress(id, route));
    await expect(docTabs.document(route).show).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.title).toHaveText('The route');
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, route)));
  });

  test('each tab keeps its scroll while another shows, the timeline’s included; one closed and opened again starts at its top', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Scroll'), members: [me.handle!] });
    const items: string[] = [];
    for (const title of ['One', 'Two', 'Three', 'Four', 'Five']) items.push(await projects.place(id, { kind: 'document', title, text: card(title) }));
    const long = await projects.place(id, { kind: 'document', title: 'The long trip', text: LONG_TEXT('The long trip') });
    const other = await projects.place(id, { kind: 'document', title: 'The other trip', text: LONG_TEXT('The other trip') });
    await timeline.open(id);
    const scrollOf = () => timeline.root.evaluate((feed) => feed.scrollTop);
    await timeline.root.evaluate((feed) => feed.scrollTo({ top: 400 }));
    await expect.poll(scrollOf).toBe(400);

    await timeline.item(items[1]).card.open.click();
    await docTabs.first.click();
    expect(await scrollOf()).toBe(400);
    await panel.documentsTab.click();
    await panel.document(long).root.click();
    await expect(overlay.document).toContainText('Paragraph 40 of The long trip.');
    await overlay.body.evaluate((body) => body.scrollTo({ top: 300 }));
    await expect.poll(() => overlay.scrollTop()).toBe(300);
    await panel.document(other).root.click();
    await expect(overlay.document).toContainText('Paragraph 40 of The other trip.');
    await overlay.body.evaluate((body) => body.scrollTo({ top: 120 }));
    await expect.poll(() => overlay.scrollTop()).toBe(120);

    await docTabs.document(long).show.click();
    await expect(overlay.title).toHaveText('The long trip');
    expect(await overlay.scrollTop()).toBe(300);
    await docTabs.document(other).show.click();
    await expect(overlay.title).toHaveText('The other trip');
    expect(await overlay.scrollTop()).toBe(120);
    await docTabs.first.click();
    expect(await scrollOf()).toBe(400);

    await docTabs.document(long).close.click();
    await panel.document(long).root.click();
    await expect(overlay.title).toHaveText('The long trip');
    expect(await overlay.scrollTop()).toBe(0);
  });

  test('a tab read to its end, shown again where its body reaches less far, shows its end, and stays there as its text grows', async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Reach'), members: [me.handle!] });
    const paragraphs = (count: number) => Array.from({ length: count }, (_, index) => `Paragraph ${index + 1} of the handbook.`).join('\n\n');
    await projects.saveProjectDocument(id, 'handbook', `# How we travel\n\n${paragraphs(40)}\n`);
    await projects.endTurn(id);
    await overlay.openProjectDocument(id, 'handbook');
    await expect(overlay.document).toContainText('Paragraph 40 of the handbook.');
    await overlay.body.evaluate((body) => body.scrollTo({ top: body.scrollHeight }));
    await expect.poll(() => overlay.scrollTop()).toBeGreaterThan(0);
    const read = await overlay.scrollTop();
    const end = () => overlay.body.evaluate((body) => body.scrollHeight - body.clientHeight);

    await docTabs.first.click();
    await page.setViewportSize({ width: 1280, height: 720 });
    await docTabs.tab('handbook').show.click();
    await expect(overlay.title).toHaveText('How we travel');
    expect(await end()).toBeLessThan(read);
    expect(await overlay.scrollTop()).toBe(await end());

    const shown = await overlay.scrollTop();
    await projects.saveProjectDocument(id, 'handbook', `# How we travel\n\n${paragraphs(60)}\n`);
    await expect(overlay.document).toContainText('Paragraph 60 of the handbook.');
    await expect(overlay.writing).toBeVisible();
    expect(await overlay.scrollTop()).toBe(shown);
  });

  test('an attachment’s tab keeps its scroll while another shows for longer than what its body reads is kept unread, at its item’s address and at its document’s', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    await page.clock.install();
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Kept'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    const paragraphs = (of: string) => `${Array.from({ length: 80 }, (_, index) => `Paragraph ${index + 1} of the ${of}.`).join('\n\n')}\n`;
    const [map] = await projects.attach(notice, [{ ...NOTES, title: 'Camp map', filename: 'camp-map.md', content: paragraphs('map') }]);
    const [route] = await projects.attach(trip, [{ ...NOTES, title: 'Route notes', filename: 'route-notes.md', content: paragraphs('route') }]);
    await timeline.open(id);
    await timeline.item(notice).attachment(map).click();
    await expect(overlay.attachment.root).toContainText('Paragraph 80 of the map.');
    await overlay.body.evaluate((body) => body.scrollTo({ top: 300 }));
    await expect.poll(() => overlay.scrollTop()).toBe(300);
    // At its document's address, with the document's own tab closed.
    await docTabs.first.click();
    await timeline.item(trip).card.open.click();
    await overlay.attachmentChip(route).click();
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, route));
    await expect(overlay.attachment.root).toContainText('Paragraph 80 of the route.');
    await overlay.body.evaluate((body) => body.scrollTo({ top: 200 }));
    await expect.poll(() => overlay.scrollTop()).toBe(200);
    await docTabs.document(trip).close.click();

    // Past the five minutes a query no one reads is kept for.
    await docTabs.first.click();
    await page.clock.fastForward('06:00');
    await docTabs.attachment(map).show.click();
    await expect(overlay.attachment.root).toContainText('Paragraph 80 of the map.');
    expect(await overlay.scrollTop()).toBe(300);
    await docTabs.attachment(route).show.click();
    await expect(overlay.attachment.root).toContainText('Paragraph 80 of the route.');
    expect(await overlay.scrollTop()).toBe(200);
  });

  test('an attachment is a tab of its own, “Attachment of <item>” in its head, its document a link there that shows the document’s tab', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Attachment'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [notes] = await projects.attach(trip, [NOTES]);
    const [map] = await projects.attach(notice, [{ ...NOTES, title: 'Camp map', filename: 'camp-map.md', content: '# The camp\n' }]);
    await timeline.open(id);

    await timeline.item(trip).card.open.click();
    await overlay.attachmentChip(notes).click();
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, notes));
    expect(await docTabs.keys()).toEqual([`document ${trip}`, `attachment ${notes}`]);
    await expect(docTabs.attachment(notes).title).toHaveText('Tent notes');
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(overlay.sub).toHaveText('Attachment of “The trip”');
    await expect(overlay.back).toHaveCount(0);
    await expect(overlay.documentLink).toHaveAttribute('title', 'Open the document');
    await overlay.documentLink.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(docTabs.document(trip).show).toHaveAttribute('aria-selected', 'true');
    expect(await docTabs.keys()).toEqual([`document ${trip}`, `attachment ${notes}`]);

    // Its chip on the card opens the same tab, at the attachment's address under the item's.
    await docTabs.first.click();
    await timeline.item(trip).attachment(notes).click();
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(id, trip, notes)));
    expect(await docTabs.keys()).toEqual([`document ${trip}`, `attachment ${notes}`]);
    await expect(overlay.documentLink).toBeVisible();

    // An item with no document names it, with no link.
    await docTabs.first.click();
    await timeline.item(notice).attachment(map).click();
    await expect(overlay.sub).toHaveText('Attachment of “The camp”');
    await expect(overlay.documentLink).toHaveCount(0);
  });

  test('the handbook, the journal and the project document each open as a tab of their own from the Documents tab', async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
    panel,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Handbook'), members: [me.handle!] });
    await projects.saveProjectDocument(id, 'handbook', '---\ntitle: How we camp\n---\n\nWe leave no trace.\n');
    await projects.saveProjectDocument(id, 'journal', '---\ntitle: How the runs go\n---\n\nReviews take two rounds.\n');
    await timeline.open(id);

    await panel.documentsTab.click();
    await expect(panel.handbook.title).toHaveText('How we camp');
    await panel.handbook.root.click();
    await expect(page).toHaveURL(handbookAddress(id));
    await expect(docTabs.tab('handbook').title).toHaveText('How we camp');
    await expect(overlay.icon).toHaveClass(PROJECT_DOCUMENT_ICONS.handbook);

    await expect(panel.journal.title).toHaveText('How the runs go');
    await panel.journal.root.click();
    await expect(page).toHaveURL(journalAddress(id));
    await expect(docTabs.tab('journal').title).toHaveText('How the runs go');
    await expect(overlay.icon).toHaveClass(PROJECT_DOCUMENT_ICONS.journal);

    await panel.projectDocument.root.click();
    await expect(page).toHaveURL(projectDocumentAddress(id));
    expect(await docTabs.keys()).toEqual(['handbook', 'journal', 'project-document']);
    await expect(overlay.icon).toHaveClass(PROJECT_DOCUMENT_ICONS.project);
  });

  test('the line scrolls where the tabs do not fit, the tab showing scrolled into it', async ({ people, projects, timeline, docTabs, panel }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Many'), members: [me.handle!] });
    const ids: string[] = [];
    for (let index = 0; index < 6; index++) {
      ids.push(await projects.place(id, { kind: 'document', title: `A document with a long title, number ${index + 1}`, text: card(`Doc ${index}`) }));
    }
    await timeline.open(id);
    await panel.documentsTab.click();
    for (const each of ids) {
      await panel.document(each).root.click();
      await expect(docTabs.document(each).show).toHaveAttribute('aria-selected', 'true');
    }
    const row = docTabs.root.locator('.doc-tabs-row');
    expect(await row.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(true);
    const inRow = async (key: string) => {
      const [tab, line] = await Promise.all([docTabs.tab(key).root.boundingBox(), row.boundingBox()]);
      return tab!.x >= line!.x - 0.5 && tab!.x + tab!.width <= line!.x + line!.width + 0.5;
    };
    expect(await inRow(`document ${ids[5]}`)).toBe(true);
    // Each tab from 200 to 300px, its title cut short.
    for (const key of await docTabs.keys()) {
      const { width } = (await docTabs.tab(key).root.boundingBox())!;
      expect(width).toBeGreaterThanOrEqual(200);
      expect(width).toBeLessThanOrEqual(300);
    }
    expect(await inRow(`document ${ids[0]}`)).toBe(false);
    await panel.document(ids[0]).root.click();
    await expect.poll(() => inRow(`document ${ids[0]}`)).toBe(true);
    // Close all stays at the line's far right, outside the scrolling row.
    const [closeAll, line] = await Promise.all([docTabs.closeAll.boundingBox(), docTabs.root.boundingBox()]);
    expect(closeAll!.x + closeAll!.width).toBeLessThanOrEqual(line!.x + line!.width);
    expect(closeAll!.x).toBeGreaterThanOrEqual((await row.boundingBox())!.x + (await row.boundingBox())!.width);
  });

  test('a draft’s first tab is its definition chat; its material opens as a tab, and Discuss shows the chat again', async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
    definitionChat,
    panel,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const { ids } = await projects.attachToDraft(id, [NOTES]);
    await page.goto(projectAddress(id));
    await panel.documentsTab.click();
    await panel.attachment(ids[0]).root.click();

    await expect(docTabs.first).toHaveText('Chat');
    await expect(docTabs.attachment(ids[0]).title).toHaveText('Tent notes');
    await expect(overlay.sub).toHaveText('Attachment of the draft');
    await expect(definitionChat.root).toHaveAttribute('inert', '');

    await overlay.discuss.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    await expect(page).toHaveURL(projectAddress(id));
    await expect(definitionChat.chips).toBeVisible();
  });
});

test.describe('Each project’s line kept in the browser', () => {
  test('after a reload the line is as it was left and the order the tabs showed in with it, a document’s reload landing on the timeline at its item, its tab one press away; the project’s own address in a fresh page shows its timeline, the line beside it', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Reload'), members: [me.handle!] });
    const [a, b, c] = await Promise.all(
      ['Alpha', 'Bravo', 'Charlie'].map((title) => projects.place(id, { kind: 'document', title, text: card(title) })),
    );
    await timeline.open(id);
    for (const each of [a, b, c]) {
      await timeline.item(each).card.open.click();
      await expect(docTabs.document(each).show).toHaveAttribute('aria-selected', 'true');
      await docTabs.first.click();
    }
    // Shown in the order c, a, b: b's showing.
    await docTabs.document(c).show.click();
    await docTabs.document(a).show.click();
    await docTabs.document(b).show.click();

    const bravo = await projects.linkAt(documentAddress(id, b));
    await expect(page).toHaveURL(bravo);
    await page.reload();
    // The reload lands on the timeline at the item, the timeline put first in the order kept.
    await expect(page).toHaveURL(bravo);
    await expect(timeline.item(b).root).toHaveClass(/\bflash\b/);
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    expect(await docTabs.keys()).toEqual([a, b, c].map((each) => `document ${each}`));
    await expect.poll(() => seenOf(page, id)).toEqual(['timeline', ...[b, a, c].map((each) => `document ${each}`)]);
    await docTabs.document(b).show.click();
    await expect(overlay.title).toHaveText('Bravo');
    await expect(page).toHaveURL(bravo);
    await docTabs.document(b).close.click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(overlay.root).toHaveCount(0);
    await docTabs.document(a).show.click();
    await expect(overlay.title).toHaveText('Alpha');

    await page.goto(projectAddress(id));
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.root).toHaveCount(0);
    expect(await docTabs.keys()).toEqual([a, c].map((each) => `document ${each}`));
    // The timeline showed last: closing a goes back to it, then closing c too.
    await docTabs.document(a).show.click();
    await expect(overlay.title).toHaveText('Alpha');
    await docTabs.document(a).close.click();
    await expect(page).toHaveURL(projectAddress(id));
    await docTabs.document(c).close.click();
    await expect(docTabs.root).toHaveCount(0);
    await page.reload();
    await expect(timeline.item(a).root).toBeVisible();
    await expect(docTabs.root).toHaveCount(0);
  });

  test('reached from its row in the list, a project shows the tab it was left on, its address the tab’s in the entry’s place; each project’s line is its own', async ({
    page,
    people,
    projects,
    projectList,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const [first, second] = [makeUnique('Left on'), makeUnique('Other')];
    const one = await projects.makeWithSession({ name: first, members: [me.handle!] });
    const other = await projects.makeWithSession({ name: second, members: [me.handle!] });
    const [a, b] = await Promise.all(['Alpha', 'Bravo'].map((title) => projects.place(one, { kind: 'document', title, text: card(title) })));
    const c = await projects.place(other, { kind: 'document', title: 'Charlie', text: card('Charlie') });
    await timeline.open(one);
    await timeline.item(a).card.open.click();
    await expect(docTabs.document(a).show).toHaveAttribute('aria-selected', 'true');
    await docTabs.first.click();
    await timeline.item(b).card.open.click();
    await expect(docTabs.document(b).show).toHaveAttribute('aria-selected', 'true');
    await docTabs.document(a).show.click();

    await projectList.tab(second).click();
    await expect(page).toHaveURL(projectAddress(other));
    await expect(docTabs.root).toHaveCount(0);
    await timeline.item(c).card.open.click();
    await expect(docTabs.document(c).show).toHaveAttribute('aria-selected', 'true');

    await projectList.tab(first).click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(one, a)));
    await expect(overlay.title).toHaveText('Alpha');
    expect(await docTabs.keys()).toEqual([a, b].map((each) => `document ${each}`));
    await expect(docTabs.document(a).show).toHaveAttribute('aria-selected', 'true');
    // The project's own address took no entry: Back is the other project, as it was left.
    await page.goBack();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(other, c)));
    await expect(overlay.title).toHaveText('Charlie');
    expect(await docTabs.keys()).toEqual([`document ${c}`]);

    // Left on its timeline, a project's row shows its timeline, its line beside it.
    await docTabs.first.click();
    await projectList.tab(first).click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(one, a)));
    await expect(overlay.title).toHaveText('Alpha');
    await projectList.tab(second).click();
    await expect(page).toHaveURL(projectAddress(other));
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    expect(await docTabs.keys()).toEqual([`document ${c}`]);

    // In a fresh page too, from what the browser keeps.
    await page.reload();
    await projectList.tab(first).click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(one, a)));
    await expect(overlay.title).toHaveText('Alpha');
  });

  test('the row of the project on screen, a document’s tab showing, goes to the project’s own address in the entry’s place, its timeline showing, so that Back leaves the project', async ({
    page,
    people,
    projects,
    projectList,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('On screen');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    const a = await projects.place(id, { kind: 'document', title: 'Alpha', text: card('Alpha') });
    await page.goto('/profile');
    await timeline.open(id);
    await timeline.item(a).card.open.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, a)));
    await expect(overlay.title).toHaveText('Alpha');
    const entries = await page.evaluate(() => history.length);

    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.root).toHaveCount(0);
    await expect(timeline.item(a).root).toBeVisible();
    expect(await page.evaluate(() => history.length)).toBe(entries);
    await page.goBack();
    await expect(page).toHaveURL('/profile');
  });

  test('a line the browser kept by its tabs’ addresses still opens: each tab shows at the project’s own address, and the line is kept by its tabs’ paths from then', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Kept before'), members: [me.handle!] });
    const a = await projects.place(id, { kind: 'document', title: 'Alpha', text: card('Alpha') });
    const b = await projects.place(id, { kind: 'document', title: 'Bravo', text: card('Bravo') });
    await timeline.open(id);
    // The line as a page before this one wrote it, each tab at the address it was opened at.
    await page.evaluate(
      ({ id, tabs }) => {
        const kept = JSON.parse(localStorage.getItem('pilot') ?? '{}') as Record<string, unknown>;
        const line = {
          tabs: tabs.map((each) => ({ key: `document ${each}`, kind: 'document', id: each, href: `/projects/${id}/documents/${each}` })),
          seen: ['timeline', ...tabs.map((each) => `document ${each}`)],
        };
        localStorage.setItem('pilot', JSON.stringify({ ...kept, lines: { [id]: line } }));
      },
      { id, tabs: [a, b] },
    );
    await page.reload();
    await expect(docTabs.tabs).toHaveCount(2);
    expect(await docTabs.keys()).toEqual([a, b].map((each) => `document ${each}`));
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    // Every address the page goes to from here.
    await page.evaluate(() => {
      const went: string[] = [];
      (window as unknown as { went: string[] }).went = went;
      for (const move of ['pushState', 'replaceState'] as const) {
        const own = history[move].bind(history);
        history[move] = (state, unused, url) => {
          if (url != null) went.push(String(url));
          own(state, unused, url);
        };
      }
    });

    await docTabs.document(b).show.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, b)));
    await expect(overlay.title).toHaveText('Bravo');
    await docTabs.document(a).show.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, a)));
    await expect(overlay.title).toHaveText('Alpha');
    const went = await page.evaluate(() => (window as unknown as { went: string[] }).went);
    expect(went.filter((each) => each.includes(id))).toEqual([]);
    const kept = await page.evaluate(
      (id) => (JSON.parse(localStorage.getItem('pilot')!) as { lines: Record<string, { tabs: Record<string, unknown>[] }> }).lines[id].tabs,
      id,
    );
    expect(kept.map((each) => [each.path, each.href])).toEqual([a, b].map((each) => [`documents/${each}`, undefined]));
  });

  test('on a phone, a project’s row opens it on its Timeline tab, whatever tab the desktop left it on', async ({
    page,
    people,
    projects,
    projectList,
    shell,
    timeline,
    docTabs,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const [first, second] = [makeUnique('Desk'), makeUnique('Other')];
    const one = await projects.makeWithSession({ name: first, members: [me.handle!] });
    const other = await projects.makeWithSession({ name: second, members: [me.handle!] });
    const a = await projects.place(one, { kind: 'document', title: 'Alpha', text: card('Alpha') });
    await timeline.open(one);
    await timeline.item(a).card.open.click();
    await expect(docTabs.document(a).show).toHaveAttribute('aria-selected', 'true');
    await projectList.tab(second).click();
    await expect(page).toHaveURL(projectAddress(other));
    await expect(docTabs.root).toHaveCount(0);

    await page.setViewportSize({ width: 390, height: 844 });
    await shell.homeButton.click();
    await expect(shell.home).toBeVisible();
    await projectList.tab(first).click();
    await expect(page).toHaveURL(projectAddress(one));
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
  });
});

test.describe('Each project’s line at the narrow width', () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test('reached from its row in the drawer, a project shows the tab it was left on', async ({
    page,
    people,
    projects,
    projectList,
    shell,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const [first, second] = [makeUnique('Drawer'), makeUnique('Other')];
    const one = await projects.makeWithSession({ name: first, members: [me.handle!] });
    const other = await projects.makeWithSession({ name: second, members: [me.handle!] });
    const a = await projects.place(one, { kind: 'document', title: 'Alpha', text: card('Alpha') });
    await timeline.open(one);
    await timeline.item(a).card.open.click();
    await expect(docTabs.document(a).show).toHaveAttribute('aria-selected', 'true');

    await shell.drawerToggle.click();
    await projectList.tab(second).click();
    await expect(page).toHaveURL(projectAddress(other));
    await expect(docTabs.root).toHaveCount(0);
    await shell.drawerToggle.click();
    await projectList.tab(first).click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(one, a)));
    await expect(overlay.title).toHaveText('Alpha');
    await expect(docTabs.document(a).show).toHaveAttribute('aria-selected', 'true');
  });
});

test.describe('The focus and a tab', () => {
  test('a tab opened from the timeline takes the focus, Tab never reaches the timeline under it, and its cross gives the focus to the tab showing then', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Focus'), members: [me.handle!] });
    const notes = await projects.place(id, { kind: 'document', title: 'Packing notes', text: 'We leave on Friday.\n' });
    await projects.send(notes);
    await timeline.open(id);
    const { lineTitle, open } = timeline.item(notes);

    await lineTitle.focus();
    await page.keyboard.press('Tab');
    await expect(open).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(overlay.root).toBeFocused();
    await expect(overlay.root).toHaveAccessibleName(/Packing notes/);
    let inTab = 0;
    for (let step = 0; step < 16; step++) {
      await page.keyboard.press('Tab');
      expect(await timeline.root.evaluate((root) => root.contains(document.activeElement))).toBe(false);
      if (await overlay.root.evaluate((root) => root.contains(document.activeElement))) inTab++;
    }
    expect(inTab).toBeGreaterThan(0);

    await docTabs.document(notes).close.focus();
    await page.keyboard.press('Enter');
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.root).toHaveCount(0);
    await expect(open).toBeFocused();
  });

  test('a tab shown from the line, or opened from the side panel, leaves the focus where it was; one closed by Done gives it back to what opened it', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Line focus'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    await timeline.open(id);

    await timeline.item(trip).card.open.click();
    await docTabs.first.focus();
    await page.keyboard.press('Enter');
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.first).toBeFocused();
    await docTabs.document(trip).show.focus();
    await page.keyboard.press('Enter');
    await expect(overlay.root).toBeVisible();
    await expect(docTabs.document(trip).show).toBeFocused();
    await docTabs.document(trip).close.click();

    await panel.documentsTab.click();
    const row = panel.document(trip).root;
    await row.focus();
    await page.keyboard.press('Enter');
    await expect(overlay.title).toHaveText('The trip');
    await expect(row).toBeFocused();
    await overlay.blockAt('D1').option('Dome').click();
    // One press that writes at a time (F148): the next waits for this one's answer.
    await expect(overlay.blockAt('D1').answered).toBeVisible();
    await overlay.blockAt('Q1').answerField.fill('By the lake');
    await overlay.blockAt('Q1').answerSend.click();
    await overlay.send.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(row).toBeFocused();
  });
});
