/**
 * The views on a phone, on the real page (F98.4, F98.5): what opens from a tab — a document, an attachment, a
 * draft's material hung on nothing, the project document, the handbook, the journal, a work item's session log —
 * is a view pushed over it, the whole screen over the head and the tabs. How it is drawn, and its
 * arrow back at the left of its head, are src/components/overlay/phone-view.browser.test.tsx's. A view opened from a view lies on top of it,
 * an attachment's link to its document Back to it where it lies under it, by whichever address it was
 * opened at (src/components/overlay/document-link.browser.test.tsx). Done in a document's
 * view closes it; Discuss in a view takes every view off and shows the Chat tab, the quote in its
 * composer, the session log's Discuss included. Back is the browser's: a view is an entry of its
 * own, and Back, the arrow or Esc takes it off and shows what lay under it, the tab it was opened
 * from; a reload keeps the tab and the views, but for an item's document's view, which stands at
 * the item's link and reloaded lands on the Timeline at the item (F185.4); a view's address reached cold lies over the
 * project's Timeline over the home (F98.6), so that Back lands there and then on the home, never on
 * the project before, at the project's id too, which gives way to its own
 * address. The views are kept by their paths within the project, those a browser kept by their
 * addresses read as them (P-261, src/hooks/views-kept.browser.test.ts).
 * A view keeps its scroll while another lies over it,
 * so that Back from an attachment shows its document where it was read; one opened afresh, or
 * reloaded, starts at its top.
 */

import { test, expect } from '../support/fixtures';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { documentAddress, documentAttachmentAddress, handbookAddress, journalAddress, projectDocumentAddress, PROJECT_DOCUMENT_ICONS } from '../support/page-objects/overlay-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import { projectAddress, type AttachedFile } from '../support/projects';

const SUMMARY = 'Where we go, what we take and who drives.';
const WORDS = Array.from({ length: 160 }, (_, index) => `word${index}`).join(' ');
// A document of two asks, long enough to stand on the timeline as a card, which opens it.
const TRIP = `---\nsummary: ${SUMMARY}\n---\n\n${WORDS}\n\n## Book the van\n\n\`\`\`action id=A1\n\`\`\`\n\n## Pack the stove\n\n\`\`\`action id=A2\n\`\`\`\n`;
const NOTES: AttachedFile = {
  title: 'Tent notes',
  filename: 'tent-notes.md',
  content_type: 'text/markdown',
  content: '# The tents we looked at\n\nThe dome is lighter.\n',
};
const LIST: AttachedFile = { title: 'Packing list', filename: 'packing-list.md', content_type: 'text/markdown', content: '# Packing list\n\nThe stove.\n' };

test.describe('Views on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('a document opened from the Documents tab is a view over the head and the tabs, drawn once, and its arrow back shows the tab again as it was, adding no entry', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    overlay,
    panel,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Viewed'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await projectHead.open(id);
    await expect(projectHead.root).toBeVisible();
    const [head, tabs] = [(await projectHead.root.boundingBox())!, (await phoneTabs.root.boundingBox())!];

    await phoneTabs.tab('documents').tap();
    // The tab under the view keeps its place: the same panel, never drawn again.
    await panel.root.evaluate((element) => element.setAttribute('data-kept', ''));
    await panel.document(trip).root.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.title).toHaveText('The trip');
    const view = (await overlay.root.boundingBox())!;
    expect(view).toMatchObject({ x: 0, y: head.y, width: 390 });
    expect(view.y + view.height).toBe(tabs.y + tabs.height);
    // Drawn once: the entry saying it is a view draws it no second time.
    await overlay.root.evaluate((element) => element.setAttribute('data-kept', ''));
    await expect(overlay.back).toBeVisible();
    await expect(overlay.discuss).toBeVisible();
    await expect(overlay.root).toHaveAttribute('data-kept', '');

    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(phoneTabs.tab('documents')).toHaveAttribute('aria-selected', 'true');
    await expect(panel.document(trip).root).toBeVisible();
    await expect(panel.root).toHaveAttribute('data-kept', '');
    await page.goBack();
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(page).toHaveURL(projectAddress(id));
  });

  test('an attachment opened from its document’s view lies on top of it: its arrow, Back and Esc each show the document again, as its document’s link does; Done in the document’s view closes it', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Stacked'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    const [notes] = await projects.attach(trip, [NOTES]);
    await timeline.open(id);

    await timeline.item(trip).card.open.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await overlay.attachmentChip(notes).tap();
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, notes));
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(overlay.sub).toHaveText('Attachment of “The trip”');
    await expect(overlay.back).toHaveCount(1);
    await expect(overlay.discuss).toBeVisible();

    // The document's link is Back to it: forward is the attachment again.
    await overlay.documentLink.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.summary).toHaveText(SUMMARY);
    await page.goForward();
    await expect(overlay.title).toHaveText('Tent notes');
    await overlay.back.tap();
    await expect(overlay.summary).toHaveText(SUMMARY);
    await page.goForward();
    await expect(overlay.title).toHaveText('Tent notes');
    await page.goBack();
    await expect(overlay.summary).toHaveText(SUMMARY);
    await page.goForward();
    await expect(overlay.title).toHaveText('Tent notes');
    await page.keyboard.press('Escape');
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await page.keyboard.press('Escape');
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');

    // Done closes the document's view as Back does: forward is the view again.
    const sent = await projects.place(id, { kind: 'document', title: 'The van', text: TRIP });
    await timeline.item(sent).card.open.tap();
    await overlay.blockAt('A1').done.tap();
    // One press that writes at a time (F148): the next waits for this one's answer.
    await expect(overlay.blockAt('A1').answered).toBeVisible();
    await overlay.blockAt('A2').done.tap();
    await overlay.send.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(timeline.item(sent).root).toHaveAttribute('data-state', 'done');
    await page.goForward();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, sent)));
  });

  test('a view keeps its scroll while another lies over it: Back from an attachment shows its document where it was read; one opened afresh, after a reload too, starts at its top', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Scrolled'), members: [me.handle!] });
    const paragraphs = Array.from({ length: 60 }, (_, index) => `Paragraph ${index + 1} of the trip.`).join('\n\n');
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: `${TRIP}\n${paragraphs}\n` });
    const [notes] = await projects.attach(trip, [NOTES]);
    await timeline.open(id);
    // The chip stands under the summary: a click that scrolls it into view would move the document.
    const toNotes = () => overlay.attachmentChip(notes).dispatchEvent('click');
    const scrolledDown = async () => {
      await expect(overlay.document).toContainText('Paragraph 60 of the trip.');
      await overlay.body.evaluate((body) => body.scrollTo({ top: body.scrollHeight }));
      await expect.poll(() => overlay.scrollTop()).toBeGreaterThan(0);
      return overlay.scrollTop();
    };

    await timeline.item(trip).card.open.tap();
    const read = await scrolledDown();
    await toNotes();
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, notes));
    await expect(overlay.title).toHaveText('Tent notes');
    expect(await overlay.scrollTop()).toBe(0);
    await overlay.back.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.summary).toHaveText(SUMMARY);
    await expect.poll(() => overlay.scrollTop()).toBe(read);
    // Forward is the attachment again, and Back the document where it was read.
    await page.goForward();
    await expect(overlay.title).toHaveText('Tent notes');
    await page.goBack();
    await expect(overlay.summary).toHaveText(SUMMARY);
    await expect.poll(() => overlay.scrollTop()).toBe(read);

    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await timeline.item(trip).card.open.tap();
    await expect(overlay.document).toContainText('Paragraph 60 of the trip.');
    expect(await overlay.scrollTop()).toBe(0);

    await scrolledDown();
    // A document's view reloaded is the Timeline at its item (F185.4).
    await page.reload();
    await expect(overlay.root).toHaveCount(0);
    await timeline.item(trip).card.open.tap();
    await expect(overlay.document).toContainText('Paragraph 60 of the trip.');
    expect(await overlay.scrollTop()).toBe(0);
  });

  test('a view’s address reached cold lies over the Timeline over the home, so that Back lands there and then on the home, never on the project before; its attachment’s document link opens the document’s view, which lies under nothing', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const before = await projects.makeWithSession({ name: makeUnique('Before'), members: [me.handle!] });
    const id = await projects.makeWithSession({ name: makeUnique('Cold'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    const [notes] = await projects.attach(trip, [NOTES]);
    await timeline.open(before);

    await page.goto(documentAttachmentAddress(id, trip, notes));
    await expect(overlay.title).toHaveText('Tent notes');
    await overlay.documentLink.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.summary).toHaveText(SUMMARY);
    await overlay.back.tap();
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, notes));
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.root).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL('/projects');
  });

  test('a view’s address reached cold at the project’s id gives way to the project’s own, still a view over the Timeline over the home, so that Back lands there and then on the home', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const before = await projects.makeWithSession({ name: makeUnique('Before'), members: [me.handle!] });
    const id = await projects.makeWithSession({ name: makeUnique('Cold'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await timeline.open(before);

    await page.goto(`/projects/${id}/documents/${trip}`);
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.summary).toHaveText(SUMMARY);
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.root).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL('/projects');
  });

  test('a document’s view stands at its item’s link, which Back and Forward find it at; a reload of it lands on the Timeline tab at the item, flashed, the home under it', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    overlay,
    panel,
    phoneTabs,
    shell,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Reloaded'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await projectHead.open(id);
    const link = await projects.linkAt(documentAddress(id, trip));

    await phoneTabs.tab('documents').tap();
    await panel.document(trip).root.tap();
    await expect(page).toHaveURL(link);
    await expect(overlay.summary).toHaveText(SUMMARY);
    await page.goBack();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('documents')).toHaveAttribute('aria-selected', 'true');
    await page.goForward();
    await expect(page).toHaveURL(link);
    await expect(overlay.summary).toHaveText(SUMMARY);

    await holdFlashes(page);
    await page.reload();
    await expect(page).toHaveURL(link);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.item(trip).root).toHaveClass(/\bflash\b/);
    await expect(overlay.root).toHaveCount(0);
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
  });

  test('a reload keeps the tab and the views, Back taking them off one by one down to the tab they were opened from', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    overlay,
    panel,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Reload'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    const [notes] = await projects.attach(trip, [NOTES]);
    await projectHead.open(id);

    await phoneTabs.tab('documents').tap();
    await panel.document(trip).root.tap();
    await overlay.attachmentChip(notes).tap();
    await expect(overlay.title).toHaveText('Tent notes');
    await page.reload();
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(page).toHaveURL(documentAttachmentAddress(id, trip, notes));

    await page.goBack();
    await expect(overlay.summary).toHaveText(SUMMARY);
    await page.goBack();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('documents')).toHaveAttribute('aria-selected', 'true');
    await page.goBack();
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await page.goBack();
    await expect(page).toHaveURL('/projects');
  });

  test('Discuss in a view over a view takes every view off and shows the Chat tab, the quote in its composer; Back from it shows the Timeline', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    chat,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Discussed'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    const [notes] = await projects.attach(trip, [NOTES]);
    await timeline.open(id);

    await timeline.item(trip).card.open.tap();
    await overlay.attachmentChip(notes).tap();
    await expect(overlay.title).toHaveText('Tent notes');
    const link = await overlay.discuss.getAttribute('data-link');
    await overlay.discuss.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('chat')).toHaveAttribute('aria-selected', 'true');
    await expect(chat.chips).toHaveAttribute('data-link', link!);
    await expect(chat.chipLabels).toHaveText('Tent notes');
    await expect(page).toHaveURL(projectAddress(id));

    await page.goBack();
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.root).toHaveCount(0);
  });

  test('a work item’s session log is a view over the Timeline, which its arrow back shows again, keeping its Discuss, which shows the Chat tab with the item quoted', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    sessionLog,
    chat,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Logged'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await timeline.open(id);

    await timeline.item(work).work.sessionLog.tap();
    await expect(page).toHaveURL(sessionLogAddress(id, work));
    await expect(sessionLog.title).toHaveText('Session log');
    const { name } = await projects.environment(id, work);
    await expect(sessionLog.environmentIcon).toHaveAccessibleName(name);
    await expect(overlay.back).toBeVisible();
    await expect(overlay.close).toHaveCount(0);

    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await page.goForward();

    await sessionLog.discuss.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('chat')).toHaveAttribute('aria-selected', 'true');
    await expect(chat.chips).toHaveAttribute('data-link', (await projects.item(id, work)).link);
  });

  test('the Documents tab’s project document, handbook and journal rows open as views over it, the arrow back showing the tab', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    overlay,
    panel,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Rows'), members: [me.handle!] });
    await projects.saveProjectDocument(id, 'handbook', '# How we travel\n\nHow the trip is planned.\n');
    await projects.saveProjectDocument(id, 'journal', '# How the runs go\n\nReviews take two rounds.\n');
    await projectHead.open(id);

    await phoneTabs.tab('documents').tap();
    await panel.projectDocument.root.tap();
    await expect(page).toHaveURL(projectDocumentAddress(id));
    await expect(overlay.icon).toHaveClass(PROJECT_DOCUMENT_ICONS.project);
    await overlay.back.tap();
    await expect(phoneTabs.tab('documents')).toHaveAttribute('aria-selected', 'true');

    await panel.handbook.root.tap();
    await expect(page).toHaveURL(handbookAddress(id));
    await expect(overlay.title).toHaveText('How we travel');
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('documents')).toHaveAttribute('aria-selected', 'true');

    await panel.journal.root.tap();
    await expect(page).toHaveURL(journalAddress(id));
    await expect(overlay.title).toHaveText('How the runs go');
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('documents')).toHaveAttribute('aria-selected', 'true');
  });

  test('a draft’s material hung on nothing opens from its Documents tab as a view over it', { tag: '@flow' }, async ({ page, people, projects, projectHead, overlay, panel, phoneTabs }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const {
      ids: [list],
    } = await projects.attachToDraft(id, [LIST]);
    await projectHead.open(id);

    await phoneTabs.tab('documents').tap();
    await panel.attachment(list).root.tap();
    await expect(overlay.title).toHaveText('Packing list');
    await expect(overlay.sub).toHaveText('Attachment of the draft');
    await expect(overlay.back).toBeVisible();
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('documents')).toHaveAttribute('aria-selected', 'true');
    await expect(page).toHaveURL(projectAddress(id));
  });
});
