/**
 * The desktop's documents in tabs on the real page (F28.1, F28.4, F28.8, F97, F110): what opens as a
 * document opens as a tab in the timeline's place, the timeline under it taking no focus, and each
 * kind of document's tab by its title as the app reads it; a draft's first tab its definition chat.
 * An attachment is a tab of its own (tests/timeline/attachments.spec.ts), one at each of its
 * addresses (src/hooks/use-doc-tabs.browser.test.tsx). The line itself, its order, what closing a tab
 * shows, how it looks and scrolls, and the focus as tabs open, show and close are
 * src/components/projects/doc-tabs.browser.test.tsx's; that Esc closes no tab panel.spec.ts's, and that
 * Done closes its own tests/timeline/overlay.spec.ts's. Each tab keeps its
 * scroll while another shows (src/components/overlay/overlay.browser.test.tsx), the timeline's included. The address follows the tab showing, a
 * tab's change replacing the browser's entry, an item's document's tab at the item's link
 * (F185.4), and a document's address reached cold opens its tab, the bar then holding that link.
 * Each project's line, its tab showing and the order
 * the tabs showed in are kept in the browser (F133): after a reload the line is as it was left, a
 * document's reload landing on the timeline at its item, the document's tab one press away, the
 * project's own address shows its timeline beside it, and its row in the list, but not a phone's
 * home's, brings back the tab it was left on, at the tab's address in the entry's place, but
 * the row of the project on screen, which goes to the project's own address (F1.6), in the entry's
 * place too, so that Back leaves the project (P-225).
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { documentAddress, documentAttachmentAddress, handbookAddress, journalAddress, projectDocumentAddress, PROJECT_DOCUMENT_ICONS } from '../support/page-objects/overlay-page';
import { addressOf } from '../support/page-objects/timeline-page';
import { projectAddress, type AttachedFile } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

const WORDS = (count: number) => Array.from({ length: count }, (_, index) => `word${index}`).join(' ');
const TENT = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const PITCH = '```question id=Q1\n```\n';
/** A document long enough to be a card on the timeline, whose Open opens it. */
const card = (title: string) => `---\ntitle: ${title}\n---\n\n${WORDS(160)}\n\n## Which tent?\n\n${TENT}\n## Where do we pitch?\n\n${PITCH}`;
const NOTES: AttachedFile = { title: 'Tent notes', filename: 'tent-notes.md', content_type: 'text/markdown', content: '# The tents we looked at\n' };

/** The order the project's tabs last showed in, as the browser keeps its line (F133). */
const seenOf = (page: Page, projectId: string) =>
  page.evaluate((id) => (JSON.parse(localStorage.getItem('pilot')!) as { lines: Record<string, { seen: string[] }> }).lines[id]?.seen, projectId);

test.describe('Documents in tabs', () => {
  test('a document opened from its card is a tab in the timeline’s place, at its item’s link, with the focus; the timeline’s tab shows the timeline again at the project’s address, and the tab’s cross gives the focus back to the card', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Tabs'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    const link = await projects.linkAt(documentAddress(id, trip));
    const { open } = timeline.item(trip).card;
    await timeline.open(id);

    await open.click();
    await expect(page).toHaveURL(link);
    await expect(docTabs.document(trip).title).toHaveText('The trip');
    await expect(docTabs.document(trip).show).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.title).toHaveText('The trip');
    await expect(overlay.root).toBeFocused();
    // The timeline stays drawn under it, taking no focus.
    await expect(timeline.root).toHaveAttribute('inert', '');

    await docTabs.first.click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(overlay.root).toHaveCount(0);
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.root).not.toHaveAttribute('inert');

    // Opened again, it is the one tab it was.
    await open.click();
    await expect(page).toHaveURL(link);
    await expect(docTabs.document(trip).show).toHaveAttribute('aria-selected', 'true');
    expect(await docTabs.keys()).toEqual([`document ${trip}`]);
    await docTabs.document(trip).close.click();
    await expect(docTabs.root).toHaveCount(0);
    await expect(open).toBeFocused();
  });

  test('the address follows the tab showing, each change replacing the browser’s entry, so that Back leaves the project, an item’s document’s tab at the item’s link; a document’s address reached cold opens its tab, the bar then holding the link', { tag: '@flow' }, async ({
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

  test('an attachment’s tab keeps its scroll while another shows for longer than what its body reads is kept unread, at its item’s address and at its document’s', { tag: '@cache' }, async ({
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
    // At its document's address, with the document's own tab closed. The timeline, under the tabs, keeps its scroll too.
    await docTabs.first.click();
    await timeline.item(trip).card.open.click();
    const feedTop = () => timeline.root.evaluate((feed) => feed.scrollTop);
    await timeline.root.evaluate((feed) => feed.scrollTo({ top: 40 }));
    await expect.poll(feedTop).toBe(40);
    await overlay.attachmentChip(route).click();
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, route));
    await expect(overlay.attachment.root).toContainText('Paragraph 80 of the route.');
    await overlay.body.evaluate((body) => body.scrollTo({ top: 200 }));
    await expect.poll(() => overlay.scrollTop()).toBe(200);
    await docTabs.document(trip).close.click();

    // Past the five minutes a query no one reads is kept for.
    await docTabs.first.click();
    expect(await feedTop()).toBe(40);
    await page.clock.fastForward('06:00');
    await docTabs.attachment(map).show.click();
    await expect(overlay.attachment.root).toContainText('Paragraph 80 of the map.');
    expect(await overlay.scrollTop()).toBe(300);
    await docTabs.attachment(route).show.click();
    await expect(overlay.attachment.root).toContainText('Paragraph 80 of the route.');
    expect(await overlay.scrollTop()).toBe(200);
  });

  test('the handbook, the journal, the project document, an item’s document and an attachment each open from the Documents tab as a tab of their own, by its title', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
    panel,
    timeline,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Handbook');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    await projects.saveProjectDocument(id, 'handbook', '---\ntitle: How we camp\n---\n\nWe leave no trace.\n');
    await projects.saveProjectDocument(id, 'journal', '---\ntitle: How the runs go\n---\n\nReviews take two rounds.\n');
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    const [notes] = await projects.attach(trip, [NOTES]);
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
    await expect(docTabs.tab('project-document').title).toHaveText(name);
    await expect(overlay.icon).toHaveClass(PROJECT_DOCUMENT_ICONS.project);

    await panel.document(trip).root.click();
    await expect(docTabs.document(trip).show).toHaveAttribute('aria-selected', 'true');
    await panel.attachment(notes).root.click();
    await expect(docTabs.attachment(notes).show).toHaveAttribute('aria-selected', 'true');
    await expect(docTabs.titles).toHaveText(['How we camp', 'How the runs go', name, 'The trip', 'Tent notes']);
    expect(await docTabs.keys()).toEqual(['handbook', 'journal', 'project-document', `document ${trip}`, `attachment ${notes}`]);
  });

  test('a draft’s first tab is its definition chat, which its material’s tab lies over', { tag: '@flow' }, async ({ page, people, projects, docTabs, definitionChat, panel }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const { ids } = await projects.attachToDraft(id, [NOTES]);
    await page.goto(projectAddress(id));
    await panel.documentsTab.click();
    await panel.attachment(ids[0]).root.click();

    await expect(docTabs.first).toHaveText('Chat');
    await expect(docTabs.attachment(ids[0]).title).toHaveText('Tent notes');
    await expect(definitionChat.root).toHaveAttribute('inert', '');
  });
});

test.describe('Each project’s line kept in the browser', () => {
  test('after a reload the line is as it was left and the order the tabs showed in with it, a document’s reload landing on the timeline at its item, its tab one press away; the project’s own address in a fresh page shows its timeline, the line beside it', { tag: '@persist' }, async ({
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
    await holdFlashes(page);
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

  test('reached from its row in the list, a project shows the tab it was left on, its address the tab’s in the entry’s place; each project’s line is its own', { tag: '@flow' }, async ({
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

  test('the row of the project on screen, a document’s tab showing, goes to the project’s own address in the entry’s place, its timeline showing, so that Back leaves the project', { tag: '@flow' }, async ({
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
    const entries = await historyLength(page);

    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(docTabs.first).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.root).toHaveCount(0);
    await expect(timeline.item(a).root).toBeVisible();
    expect(await historyLength(page)).toBe(entries);
    await page.goBack();
    await expect(page).toHaveURL('/profile');
  });

  test('on a phone, a project’s row opens it on its Timeline tab, whatever tab the desktop left it on', { tag: '@flow' }, async ({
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
