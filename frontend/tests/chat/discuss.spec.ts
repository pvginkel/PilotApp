/**
 * Discuss (F39): on an item's head, a done line, a block of a document, a confirmation card and the head
 * of an opened document, the project's own among them, it shows the side panel's Chat tab and puts the
 * full link of what it stands on at the start of the composer's field, as a chip: the
 * thing's icon and its name, which its cross leaves out; a second Discuss puts a second before it
 * (F39.3, F44.1). A link of this stage's that a person pastes becomes the same chip, the rest of the
 * paste plain text. The sent message carries each chip as the thing's full link, drawn there as the
 * thing's name (F38.3). The chips are kept among the composer's words in the browser until sent (C12).
 * It puts the focus in the composer's field. The head has none (F2.3; tests/projects/panel.spec.ts). How the field draws a chip and takes
 * a paste, how its links stand apart from the words and that a chip stays within its width are
 * src/components/chat/chat-field.browser.test.tsx's, what each link is named the server's
 * (backend/tests/services/test_permalink_service.py), and that an attachment's head has Discuss and the
 * session log's popover none overlay-head.browser.test.tsx's and session-log-place.browser.test.tsx's in
 * src/components/overlay/.
 *
 * The unread dot (F43) stands on the Chat tab while a reply of Pilot's came
 * after the person last saw the chat to its end; the chat shown at its end is marked seen, and
 * another device of the person drops its dot at its next read of the list. A reply watched arriving,
 * and one below where the reader scrolled, are src/hooks/use-seen.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { allowClipboard } from '../support/clipboard';
import { makeUnique } from '../support/helpers';
import { ChatPage } from '../support/page-objects/chat-page';
import { TimelinePage } from '../support/page-objects/timeline-page';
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
const CONFIRM = 'The tag is cut.\n\n```decision id=C1\ntype: confirmation\nproposal: Push the release\nbecause: auto-pilot-off\n```\n';

test.describe('Discuss', () => {
  test('on an item’s head shows the Chat tab, the item’s link a chip at the field’s start, the focus in it; its cross leaves it out; a link pasted after the words is a chip too, a reload keeps them all, and the message sent carries the links, drawn as the item’s name', { tag: '@wire' }, async ({
    page,
    context,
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
    const nothing = link.replace(/\/(items|inbox)\/.*$/, '/items/9999');
    await allowClipboard(context);
    await timeline.open(project);

    const item = timeline.item(decision);
    await expect(item.discuss).toHaveAttribute('title', 'Discuss: quote this into the project’s chat');
    // A one-ask item's block is put in through its item's head.
    await expect(item.block.discuss).toHaveCount(0);
    await chat.field.fill('Dome or tunnel?');
    await panel.documentsTab.click();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'false');
    // Off a phone the head's link icon and Discuss show on the item's hover (F187.2).
    await item.head.hover();
    await item.discuss.click();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(chat.chips).toHaveAttribute('data-link', link);
    await expect(chat.chipLabels).toHaveText('Which tent?');
    await expect(chat.field).toBeFocused();
    await chat.expectWords('Which tent? Dome or tunnel?');

    await chat.chipRemoves.click();
    await expect(chat.chips).toHaveCount(0);
    await expect(chat.field).toBeFocused();
    await chat.expectWords('Dome or tunnel?');

    await item.head.hover();
    await item.discuss.click();
    await expect(chat.chipLabels).toHaveText('Which tent?');
    // The browser's own paste, its formatting left behind: the link that names nothing stays words.
    const pasted = ` Is ${link}, or ${nothing}, settled? See https://example.com/tents.`;
    await page.evaluate(
      ([text, html]) =>
        navigator.clipboard.write([
          new ClipboardItem({ 'text/plain': new Blob([text], { type: 'text/plain' }), 'text/html': new Blob([html], { type: 'text/html' }) }),
        ]),
      [pasted, `<b>Is</b> <a href="${link}">it</a> settled?`],
    );
    await chat.field.press('ControlOrMeta+V');
    await expect(chat.chipLabels).toHaveText(['Which tent?', 'Which tent?']);
    await chat.field.pressSequentially(' Thanks.');
    const shown = `Which tent? Dome or tunnel? Is Which tent?, or ${nothing}, settled? See https://example.com/tents. Thanks.`;
    await chat.expectWords(shown);

    await page.reload();
    await expect(chat.chipLabels).toHaveText(['Which tent?', 'Which tent?']);
    await chat.expectWords(shown);

    const opened = await chats.opening(project);
    const sent = chat.acted('send');
    await chat.send.click();
    await sent;
    const session = await opened();
    await chat.expectWords('');
    const references = chat.messageTexts.locator('[data-testid="reference"][data-named="true"]');
    await expect(references).toHaveText(['Which tent?', 'Which tent?']);
    await expect(references.first()).toHaveAttribute('data-ref', link);
    const [started] = (await chats.list(project)).chats;
    const send = (await projects.records(started!.id)).records.find((record) => record.kind === 'send')!;
    expect(send).toMatchObject({ message: `${link} Dome or tunnel?${pasted} Thanks.` });
    await controller.finish(chats.store, session, 'success', 'The dome.');
  });

  test('on a document’s block, a done line, a confirmation card and a work item puts in each one’s link, a second Discuss’s chip before the first, a block’s under its item’s', { tag: ['@core', '@flow'] }, async ({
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

  test('on the head of each of the project’s own documents puts in what it shows, by its name: the handbook, the journal and the project document', { tag: '@wire' }, async ({
    people,
    projects,
    timeline,
    panel,
    overlay,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Overlays'), members: [me.handle!] });
    const notice = await projects.place(project, { kind: 'notice', title: 'Storm tonight', text: 'Tie the tent down.\n' });
    await projects.saveProjectDocument(project, 'handbook', '# Camping handbook\n\nHow the trip is planned.\n');
    await projects.saveProjectDocument(project, 'journal', '# How the runs go\n\nReviews take two rounds.\n');
    await projects.saveProjectDocument(project, 'draft', '# The trip plan\n\nWhere we go.\n');
    await projects.endTurn(project);
    const projectLink = (await projects.item(project, notice)).link.replace(/(items|inbox)\/.*$/, '');
    await timeline.open(project);

    for (const [row, path, name] of [
      [panel.handbook, 'handbook', 'Camping handbook'],
      [panel.journal, 'journal', 'How the runs go'],
      [panel.projectDocument, 'project', 'The trip plan'],
    ] as const) {
      await panel.documentsTab.click();
      await row.root.click();
      await expect(overlay.title).toHaveText(name);
      await overlay.discuss.click();
      await expect(chat.chips.first()).toHaveAttribute('data-link', `${projectLink}${path}`);
      await expect(chat.chipLabels.first()).toHaveText(name);
    }
    await expect(chat.chipLabels).toHaveText(['The trip plan', 'How the runs go', 'Camping handbook']);
  });
});

test.describe('Discuss at the narrow width', () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test('in an overlay shows the Chat tab beside it, the overlay still open and nothing over either, the focus in the field', { tag: '@flow' }, async ({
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

test.describe('The unread dot', () => {
  test('stands on the Chat tab once a reply came while the chat was not in view; the chat seen to its end takes it away, and another device drops it at its next read', { tag: '@live' }, async ({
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
});
