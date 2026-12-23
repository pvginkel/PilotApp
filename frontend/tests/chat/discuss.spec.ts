/**
 * Discuss (F39): on every item head, done line, block of a document, confirmation card, overlay
 * head and session log it shows the side panel's Chat tab and puts the full link of what it stands
 * on at the start of the composer's field, as a chip: the thing's icon and its name, which its cross
 * leaves out; a second Discuss puts a second before it (F39.3, F44.1). A link of this stage's that
 * a person pastes becomes the same chip, the rest of the paste plain text. The sent message carries
 * each chip as the thing's full link, drawn there as the thing's name (F38.3). The chips are kept
 * among the composer's words in the browser until sent (C12). It puts the focus in the composer's
 * field. The head has none (F2.3; tests/projects/panel.spec.ts).
 *
 * The unread dot (F43) stands on the Chat tab while a reply of Pilot's came
 * after the person last saw the chat to its end; the chat shown at its end is marked seen, so a
 * reply watched arriving leaves none, one arriving below where the reader scrolled stands until they
 * scroll to the end, and another device of the person drops its dot at its next read of the list.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { allowClipboard } from '../support/clipboard';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { ChatPage } from '../support/page-objects/chat-page';
import { attachmentAddress, TimelinePage } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '7b2e9c41-3f8d-4a65-b1c0-5d9e2a7f8c36';
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: CONVERSATION,
  });

const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
// Two asks: a document of one ask is that ask's item.
const PACKING =
  'What we take.\n\n## Which stove?\n\n```decision id=D1\noptions:\n  - Gas\n  - Spirit\n```\n\n## How many pegs?\n\n```question id=Q1\n```\n';
// A question under no heading, two decisions under one, and one with a heading of its own.
const GEAR =
  'What we take.\n\n```question id=Q1\n```\n\n## Gear\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n\n```decision id=D2\noptions:\n  - Wool\n  - Down\n```\n\n## Stove\n\n```decision id=D3\noptions:\n  - Gas\n  - Spirit\n```\n';
const CONFIRM = 'The tag is cut.\n\n```decision id=C1\ntype: confirmation\nproposal: Push the release\nbecause: auto-pilot-off\n```\n';
const NOTES = { title: 'Tent notes', filename: 'tent-notes.md', content_type: 'text/markdown', content: '# Tent notes\n\nThe dome is lighter.\n' };

const ROUTE = Array.from({ length: 40 }, (_, index) => `Stage ${index + 1}, by the lake.`).join('\n\n');

test.describe('Discuss', () => {
  test('on an item’s head shows the Chat tab, the item’s link a chip at the field’s start, the focus in it; its cross leaves it out, and the message sent carries the link, drawn as the item’s name', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    panel,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Discuss'), members: [me.handle!] });
    const decision = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const { link } = await projects.item(project, decision);
    await timeline.open(project);
    await panel.documentsTab.click();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'false');

    const item = timeline.item(decision);
    await expect(item.discuss).toHaveAttribute('title', 'Discuss: quote this into the project’s chat');
    // A one-ask item's block is put in through its item's head.
    await expect(item.block.discuss).toHaveCount(0);
    await chat.tab.click();
    await chat.field.fill('Dome or tunnel?');
    await panel.documentsTab.click();
    // Off a phone the head's link icon and Discuss show on the item's hover (F187.2).
    await item.head.hover();
    await item.discuss.click();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(chat.chips).toHaveAttribute('data-link', link);
    await expect(chat.chipLabels).toHaveText('Which tent?');
    await expect(chat.chips.locator('svg')).toHaveCount(2);
    await expect(chat.field).toBeFocused();
    await chat.expectWords(`${link} Dome or tunnel?`);

    await expect(chat.chipRemoves).toHaveAttribute('title', 'Leave it out');
    await chat.chipRemoves.click();
    await expect(chat.chips).toHaveCount(0);
    await expect(chat.field).toBeFocused();
    await chat.expectWords('Dome or tunnel?');

    await item.head.hover();
    await item.discuss.click();
    await expect(chat.chipLabels).toHaveText('Which tent?');
    const opened = await chats.opening(project);
    // On its way, the message stands in the chat, the link drawn as the item's name, the field empty.
    const restore = await slowNetwork(page, 2_000);
    const sent = chat.acted('send');
    await chat.send.click();
    await expect(chat.standInTexts.getByTestId('reference')).toHaveText('Which tent?');
    await expect(chat.chips).toHaveCount(0);
    expect(await page.evaluate(() => Object.keys(JSON.parse(localStorage.getItem('pilot.unsent')!) as object))).toEqual([`chat/${project}`]);
    await sent;
    await restore();
    const session = await opened();
    await chat.expectWords('');
    await expect(chat.field).toBeFocused();
    const reference = chat.messageTexts.getByTestId('reference');
    await expect(reference).toHaveAttribute('data-ref', link);
    await expect(reference).toHaveText('Which tent?');
    await expect(chat.messageTexts).toHaveText(['Which tent? Dome or tunnel?']);
    await expect(chat.quotes).toHaveCount(0);
    const [started] = (await chats.list(project)).chats;
    const send = (await projects.records(started!.id)).records.find((record) => record.kind === 'send')!;
    expect(send).toMatchObject({ message: `${link} Dome or tunnel?` });
    await controller.finish(chats.store, session, 'success', 'The dome.');
  });

  test('on a document’s block, a done line, a confirmation card and a work item puts in each one’s link, a second Discuss’s chip before the first, a block’s under its item’s', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Everywhere'), members: [me.handle!] });
    const packing = await projects.place(project, { kind: 'document', title: 'Packing', text: PACKING });
    const notice = await projects.place(project, { kind: 'notice', title: 'Storm tonight', text: 'Tie the tent down.\n' });
    const confirmation = await projects.place(project, { kind: 'confirmation', title: 'Ship 1.2?', text: CONFIRM });
    const work = await projects.startWork(project, { title: 'Survey the stylesheets', brief: 'Survey them.', cwd: '/work/Example' });
    const linkOf = async (item: string) => (await projects.item(project, item)).link;
    await timeline.open(project);
    await timeline.item(notice).read.click();
    await expect(timeline.item(notice).line).toBeVisible();

    const block = timeline.item(packing).blockAt('D1');
    await expect(block.discuss).toHaveAttribute('title', 'Discuss: quote this block into the project’s chat');
    await block.head.hover();
    await block.discuss.click();
    await expect(chat.chips).toHaveAttribute('data-link', `${await linkOf(packing)}/blocks/D1-which-stove`);
    await expect(chat.chipLabels).toHaveText('Which stove?');

    await timeline.item(notice).line.hover();
    await timeline.item(notice).lineDiscuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', await linkOf(notice));
    await expect(chat.chipLabels).toHaveText(['Storm tonight', 'Which stove?']);

    await timeline.item(confirmation).head.hover();
    await timeline.item(confirmation).discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', await linkOf(confirmation));
    await expect(chat.chipLabels.first()).toHaveText('Ship 1.2?');

    await timeline.item(work).head.hover();
    await timeline.item(work).discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', await linkOf(work));
    await expect(chat.chipLabels).toHaveText(['Survey the stylesheets', 'Ship 1.2?', 'Storm tonight', 'Which stove?']);
    await expect(chat.field).toBeFocused();
  });

  test('names a block by its section’s heading, else its document’s title and its id, in the chip and the message sent', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Named'), members: [me.handle!] });
    const packing = await projects.place(project, { kind: 'document', title: 'Packing', text: GEAR });
    await timeline.open(project);
    const item = timeline.item(packing);

    for (const block of ['Q1', 'D1', 'D2', 'D3']) {
      await item.blockAt(block).head.hover();
      await item.blockAt(block).discuss.click();
    }
    await expect(chat.chipLabels).toHaveText(['Stove', 'Packing · D2', 'Packing · D1', 'Packing · Q1']);

    await chat.field.fill('');
    await item.blockAt('D1').head.hover();
    await item.blockAt('D1').discuss.click();
    await chat.field.pressSequentially('Which one is this?');
    const opened = await chats.opening(project);
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    const session = await opened();
    await expect(chat.messageTexts.getByTestId('reference')).toHaveText('Packing · D1');
    await controller.finish(chats.store, session, 'success', 'The tent.');
  });

  test('keeps its chips among the composer’s words in the browser: a reload finds them where they stood, a chip left out stays out, and a sent message leaves none', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Reload'), members: [me.handle!] });
    const decision = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const { link } = await projects.item(project, decision);
    await timeline.open(project);
    await timeline.item(decision).head.hover();
    await timeline.item(decision).discuss.click();
    await chat.field.pressSequentially('Dome or tunnel?');
    await chat.expectWords(`${link} Dome or tunnel?`);

    await page.reload();
    await chat.expectWords(`${link} Dome or tunnel?`);
    await expect(chat.chips).toHaveAttribute('data-link', link);
    await expect(chat.chipLabels).toHaveText('Which tent?');

    await chat.chipRemoves.click();
    await expect(chat.chips).toHaveCount(0);
    await page.reload();
    await chat.expectWords('Dome or tunnel?');
    await expect(chat.chips).toHaveCount(0);

    await timeline.item(decision).head.hover();
    await timeline.item(decision).discuss.click();
    await expect(chat.chipLabels).toHaveText('Which tent?');
    const opened = await chats.opening(project);
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    const session = await opened();
    await page.reload();
    await expect(chat.messageTexts.getByTestId('reference')).toHaveText('Which tent?');
    await chat.expectWords('');
    await expect(chat.chips).toHaveCount(0);
    await controller.finish(chats.store, session, 'success', 'The dome.');
  });

  test('turns a paste’s links of this stage’s things into chips at the caret, the rest plain text: a link naming nothing and another site’s stay words, and no formatting comes with it; sent, the words carry the links', async ({
    page,
    context,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Pasted'), members: [me.handle!] });
    const decision = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const { link } = await projects.item(project, decision);
    const nothing = link.replace(/\/(items|inbox)\/.*$/, '/items/9999');
    await allowClipboard(context);
    await timeline.open(project);

    const plain = `Is ${link}, or ${nothing}, settled? See https://example.com/tents.`;
    await page.evaluate(
      ([text, html]) =>
        navigator.clipboard.write([
          new ClipboardItem({ 'text/plain': new Blob([text], { type: 'text/plain' }), 'text/html': new Blob([html], { type: 'text/html' }) }),
        ]),
      [plain, `<b>Is</b> <a href="${link}">it</a> settled?`],
    );
    await chat.field.pressSequentially('Pilot: ');
    await chat.field.press('ControlOrMeta+V');
    await expect(chat.chips).toHaveCount(1);
    await expect(chat.chips).toHaveAttribute('data-link', link);
    await expect(chat.chipLabels).toHaveText('Which tent?');
    await expect(chat.field.locator('b, a')).toHaveCount(0);
    await chat.expectWords(`Pilot: ${plain}`);
    await chat.field.pressSequentially(' Thanks.');
    await chat.expectWords(`Pilot: ${plain} Thanks.`);

    const opened = await chats.opening(project);
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    const session = await opened();
    // The link naming nothing is drawn as written.
    await expect(chat.messageTexts.locator('[data-testid="reference"][data-named="true"]')).toHaveText('Which tent?');
    const [started] = (await chats.list(project)).chats;
    const send = (await projects.records(started!.id)).records.find((record) => record.kind === 'send')!;
    expect(send).toMatchObject({ message: `Pilot: ${plain} Thanks.` });
    await controller.finish(chats.store, session, 'success', 'It is.');
  });

  test('sets a chip apart from the words as Send writes them, none after `(` nor before what ends its link, one before a word typed against it; a pasted link to what is gone stays words', async ({
    page,
    context,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({
      name: makeUnique('Spaced'),
      members: [me.handle!],
      tasks: [
        { id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] },
        { id: 't2', title: 'Cook', status: 'pending', notes: [] },
      ],
    });
    await projects.savePlan(project, { tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }], notes: [] });
    const decision = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const { link } = await projects.item(project, decision);
    const gone = link.replace(/\/(items|inbox)\/.*$/, '/plan/t2');
    await allowClipboard(context);
    await timeline.open(project);
    const paste = async (text: string) => {
      await page.evaluate((text) => navigator.clipboard.writeText(text), text);
      await page.keyboard.press('ControlOrMeta+V');
    };

    await chat.field.pressSequentially('See (');
    await paste(link);
    await page.keyboard.type(') now and ');
    await paste(link);
    await page.keyboard.type('too, not ');
    await paste(gone);
    await expect(chat.chips).toHaveCount(2);
    const words = `See (${link}) now and ${link} too, not ${gone}`;
    await chat.expectWords(words);

    const opened = await chats.opening(project);
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    const session = await opened();
    const [started] = (await chats.list(project)).chats;
    const send = (await projects.records(started!.id)).records.find((record) => record.kind === 'send')!;
    expect(send).toMatchObject({ message: words });
    await controller.finish(chats.store, session, 'success', 'Noted.');
  });

  test('on an overlay’s head puts in what it shows: a document’s item, the handbook, the journal, the project document and an attachment; the session log’s popover has none', async ({
    people,
    projects,
    timeline,
    overlay,
    docTabs,
    sessionLog,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Overlays'), members: [me.handle!] });
    const packing = await projects.place(project, { kind: 'document', title: 'Packing', text: PACKING });
    await projects.saveProjectDocument(project, 'handbook', '# Camping handbook\n\nHow the trip is planned.\n');
    await projects.saveProjectDocument(project, 'journal', '# How the runs go\n\nReviews take two rounds.\n');
    await projects.saveProjectDocument(project, 'draft', '# The trip plan\n\nWhere we go.\n');
    await projects.endTurn(project);
    const [notes] = await projects.attach(packing, [NOTES]);
    const { batch } = (await projects.item(project, packing)).attachments[0]!;
    const work = await projects.startWork(project, { title: 'Survey the stylesheets', brief: 'Survey them.', cwd: '/work/Example' });
    const { link } = await projects.item(project, packing);
    const projectLink = link.replace(/(items|inbox)\/.*$/, '');

    await overlay.open(project, packing);
    await overlay.discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', link);
    await expect(chat.chipLabels.first()).toHaveText('Packing');

    await overlay.attachmentChip(notes!).click();
    await expect(overlay.attachment.prose).toContainText('The dome is lighter.');
    await overlay.discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', `${projectLink}attachments/${batch}/tent-notes.md`);
    await expect(chat.chipLabels.first()).toHaveText('Tent notes');

    await overlay.openProjectDocument(project, 'handbook');
    await overlay.discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', `${projectLink}handbook`);
    await expect(chat.chipLabels.first()).toHaveText('Camping handbook');

    await overlay.openProjectDocument(project, 'journal');
    await overlay.discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', `${projectLink}journal`);
    await expect(chat.chipLabels.first()).toHaveText('How the runs go');

    await overlay.openProjectDocument(project, 'draft');
    await overlay.discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', `${projectLink}project`);
    await expect(chat.chipLabels.first()).toHaveText('The trip plan');

    // An attachment at its address under its item's.
    await docTabs.first.click();
    await timeline.item(packing).attachment(notes!).click();
    await overlay.discuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', `${projectLink}attachments/${batch}/tent-notes.md`);
    await expect(chat.chips).toHaveCount(6);

    // Off a phone the session log is a popover with no Discuss (F69.1; the phone's view has it, D127).
    await sessionLog.open(project, work);
    await expect(sessionLog.item).toHaveText('Survey the stylesheets');
    await expect(sessionLog.discuss).toHaveCount(0);
  });

  test('sends a file by its link, drawn as its name in the message: an attachment and the journal', async ({
    page,
    people,
    projects,
    controller,
    overlay,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Path'), members: [me.handle!] });
    const notice = await projects.place(project, { kind: 'notice', title: 'Sketches', text: 'The sketches are attached.\n' });
    const [notes] = await projects.attach(notice, [NOTES]);
    await projects.saveProjectDocument(project, 'journal', '# How the runs go\n\nReviews take two rounds.\n');
    await projects.endTurn(project);
    const { batch } = (await projects.item(project, notice)).attachments[0]!;
    const projectLink = (await projects.item(project, notice)).link.replace(/(items|inbox)\/.*$/, '');
    await page.goto(attachmentAddress(project, notice, notes!));
    await overlay.discuss.click();
    await overlay.openProjectDocument(project, 'journal');
    await overlay.discuss.click();
    await chat.field.pressSequentially('Are these current?');
    const opened = await chats.opening(project);
    await chat.send.click();
    const session = await opened();
    const references = chat.messageTexts.getByTestId('reference');
    await expect(references).toHaveText(['How the runs go', 'Tent notes']);
    const [started] = (await chats.list(project)).chats;
    const send = (await projects.records(started!.id)).records.find((record) => record.kind === 'send')!;
    expect(send).toMatchObject({ message: `${projectLink}journal ${projectLink}attachments/${batch}/tent-notes.md Are these current?` });
    await controller.finish(chats.store, session, 'success', 'They are.');
  });
});

test.describe('Discuss at the narrow width', () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test('in an overlay shows the Chat tab beside it, the overlay still open and nothing over either, the focus in the field', async ({
    people,
    projects,
    overlay,
    panel,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Narrow'), members: [me.handle!] });
    const packing = await projects.place(project, { kind: 'document', title: 'Packing', text: PACKING });
    await overlay.open(project, packing);
    await panel.documentsTab.click();

    await overlay.discuss.click();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.root).not.toHaveAttribute('inert');
    await expect(chat.chipLabels).toHaveText('Packing');
    await expect(chat.field).toBeFocused();
    await expect(overlay.root).toBeVisible();
    const [sheet, side] = await Promise.all([overlay.root.boundingBox(), panel.root.boundingBox()]);
    expect(sheet!.x + sheet!.width).toBeCloseTo(side!.x, 0);
  });
});

// A name whose first 40 characters are as wide as the chip's label takes.
const WIDE = 'WHICH WIDE MOUNTAIN TENT WE WANT FOR THE WHOLE WEEK BY THE LAKE';
const PHONE = { width: 390, height: 844 };

/**
 * Discuss's chip and a pasted link's for the item `id`, then that the composer's field holds both
 * within its width, never scrolling sideways, each label ellipsized (F44.1).
 */
async function expectChipsHeld(page: Page, chat: ChatPage, link: string, press: () => Promise<void>) {
  await press();
  await expect(chat.chips).toHaveCount(1);
  await page.evaluate((text) => navigator.clipboard.writeText(text), link);
  await page.keyboard.press('ControlOrMeta+V');
  await expect(chat.chips).toHaveCount(2);
  await expect(chat.chipLabels).toHaveText([`${WIDE.slice(0, 40)}…`, `${WIDE.slice(0, 40)}…`]);
  const [scrolled, shown] = await chat.field.evaluate((field) => [field.scrollWidth, field.clientWidth]);
  expect(scrolled).toBeLessThanOrEqual(shown);
  for (const label of await chat.chipLabels.all()) {
    await expect(label).toHaveCSS('text-overflow', 'ellipsis');
    const [whole, drawn] = await label.evaluate((each) => [each.scrollWidth, each.clientWidth]);
    expect(whole).toBeGreaterThan(drawn);
  }
}

test.describe('A chip in the composer', () => {
  test('never gives the field a horizontal scrollbar at the side panel’s least width, Discuss’s and a pasted link’s of the longest name the cut allows, its label ellipsized', async ({
    page,
    context,
    people,
    projects,
    timeline,
    panel,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Chip'), members: [me.handle!] });
    const decision = await projects.place(project, { kind: 'decision', title: WIDE, text: DECISION });
    const { link } = await projects.item(project, decision);
    await allowClipboard(context);
    await page.setViewportSize({ width: 1200, height: 800 });
    await timeline.open(project);
    await panel.drag(300);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '320');

    const item = timeline.item(decision);
    await expectChipsHeld(page, chat, link, async () => {
      await item.head.hover();
      await item.discuss.click();
    });
  });
});

test.describe('A chip in the composer on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('never gives the field a horizontal scrollbar, Discuss’s and a pasted link’s of the longest name the cut allows, its label ellipsized', async ({
    page,
    context,
    people,
    projects,
    timeline,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Chip'), members: [me.handle!] });
    const decision = await projects.place(project, { kind: 'decision', title: WIDE, text: DECISION });
    const { link } = await projects.item(project, decision);
    await allowClipboard(context);
    await timeline.open(project);

    const item = timeline.item(decision);
    await expectChipsHeld(page, chat, link, () => item.discuss.tap());
  });
});

test.describe('The unread dot', () => {
  test('stands on the Chat tab once a reply came while the chat was not in view; the chat seen to its end takes it away, and another device drops it at its next read', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    panel,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Unread'), members: [me.handle!] });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    await panel.documentsTab.click();
    await expect(chat.tabDot).toHaveCount(0);

    const { session } = await chats.start(project, 'Which tent?');
    await controller.play(chats.store, session, [text('dome', 'The dome.')]);
    await controller.finish(chats.store, session, 'success', 'The dome.');
    await expect(chat.tabDot).toBeVisible();
    await expect(chat.tabDot).toHaveAccessibleName('Unread reply');
    expect((await chats.list(project)).unread).toBe(true);

    // The person's other device, its panel on the Documents tab as this one's.
    const other = await page.context().newPage();
    const otherChat = new ChatPage(other);
    await other.goto(projectAddress(project));
    await expect(otherChat.tabDot).toBeVisible();

    const marked = chat.acted('read');
    await chat.tab.click();
    await marked;
    await expect(chat.texts).toHaveText(['The dome.']);
    await expect(chat.tabDot).toHaveCount(0);
    expect((await chats.list(project)).unread).toBe(false);
    await panel.documentsTab.click();
    await expect(chat.tabDot).toHaveCount(0);

    await new TimelinePage(other).refocus();
    await expect(otherChat.tabDot).toHaveCount(0);
    await other.close();
  });

  test('leaves none after a reply watched arriving at the chat’s end', async ({
    people,
    projects,
    controller,
    timeline,
    panel,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Watched'), members: [me.handle!] });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');

    const { session } = await chats.start(project, 'Which stove?');
    const marked = chat.acted('read');
    await controller.play(chats.store, session, [text('gas', 'The gas one.')]);
    await controller.finish(chats.store, session, 'success', 'The gas one.');
    await marked;
    await expect(chat.texts).toHaveText(['The gas one.']);
    expect((await chats.list(project)).unread).toBe(false);
    await panel.documentsTab.click();
    await expect(chat.tabDot).toHaveCount(0);
  });

  test('stands on the Chat tab while a reply came below where the reader scrolled, and goes once they scroll to the chat’s end', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Scrolled'), members: [me.handle!] });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const { session } = await chats.start(project, 'Plan the route.');
    const seen = chat.acted('read');
    await controller.play(chats.store, session, [text('route', ROUTE)]);
    await controller.finish(chats.store, session, 'success', 'The route.');
    await seen;

    const up = chat.sticky(false);
    await chat.body.hover();
    await page.mouse.wheel(0, -600);
    await up;
    await chats.send(project, 'And the tent?');
    await chats.working(session);
    await controller.play(chats.store, session, [text('tent', 'The dome.')]);
    await controller.finish(chats.store, session, 'success', 'The dome.');
    await expect(chat.tabDot).toBeVisible();

    const marked = chat.acted('read');
    await page.mouse.wheel(0, 100_000);
    await marked;
    await expect(chat.tabDot).toHaveCount(0);
    expect((await chats.list(project)).unread).toBe(false);
  });
});
