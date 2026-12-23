/**
 * A draft's side panel (F46.2, F46.3): always open beside the definition chat on a wide window,
 * with no cross and nothing in the head toggling it, its tabs Draft and Documents, on which tab
 * the draft's own in the browser (F1.6, F133); until set, on Draft.
 * The Draft tab shows `project.md` as Pilot writes it, live: "Empty" before the first save, then its
 * title, its prose and its asks, Pilot's dots while the turn runs and what Create project does once
 * it ended; a link in it to a document Pilot attached opens that in the overlay, and nothing else
 * in it links (F47.3); a read that fails says so, and a later read draws the draft (F113). Its asks
 * are answered in place, as the timeline answers an ask of the same kind, and written into
 * `project.md` (F47.4); an ask Pilot changes or deletes is drawn as the draft now stands. The
 * definition chat stands in the timeline's place, so a draft's ask's ties to it land
 * there: Discuss quotes the ask into its composer (F39.1), an ask answered in it shows *In the chat*
 * going to the message (F42.3), and the answer's effect line, as a quote's chip, goes back to the ask
 * in the Draft tab (F41, F39.3). The Documents tab lists what Pilot attached so far, hung on nothing
 * (F36.6), each opening in the overlay. At the narrow width the panel stands beside the definition
 * chat as on a wide window, and Discuss on an ask leaves it open.
 */

import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique, waitForUiState } from '../support/helpers';
import { BLOCK_MARGIN } from '../support/landing';
import { isOnTop } from '../support/page-objects/panel-page';
import { projectAddress } from '../support/projects';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '2b6e9d41-7c3a-4f18-9e5d-3a8c1f6b0d27';
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: CONVERSATION,
  });

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const stamp = (at: string) =>
  new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: ZONE }).format(new Date(at));

const SLEEP = '## Where do we sleep?\n\n```decision id=D1\noptions:\n  - Tent\n  - Cabin\n```\n';
const COUNT = '## How many go?\n\n```question id=Q1\n```\n';
const VAN = '## Book the van\n\n```action id=A1\n```\n';
const GEAR = '## Gear\n\n```decision id=D2\noptions:\n  - Dome\n  - Tunnel\n```\n\n```decision id=D3\noptions:\n  - Wool\n  - Down\n```\n';
const draftText = (title: string, ...asks: string[]) => [`# ${title}\n`, 'A week by the lake.\n', ...asks].join('\n');
/** Enough words that the Draft tab scrolls. */
const LAKE = `${Array.from({ length: 30 }, (_, index) => `Day ${index + 1} by the lake.`).join('\n\n')}\n`;

const EMPTY = 'Empty. Pilot writes the project here as you talk, and nothing is set up until you press Create project.';
const FOOT = 'Change anything in the chat. Create project hands it to Pilot, which sets it up and starts the plan.';


test.describe('A draft’s panel', () => {
  test('stands open beside the definition chat on a wide window, on its Draft tab, with no cross and nothing in the head toggling it; its tab is the draft’s own, kept in the browser', async ({
    page,
    people,
    projects,
    projectHead,
    panel,
    definitionChat,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const { id: other } = await projects.makeDraft({ members: [me.handle!] });
    await projectHead.open(id);

    await expect(panel.tabs).toHaveText(['Draft', 'Documents']);
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.root).toHaveAttribute('aria-label', 'The draft and its documents');
    await expect(panel.head.getByRole('button')).toHaveCount(0);
    expect(await projectHead.controls()).toEqual(['project.menu.button']);
    // Beside the chat, not over it.
    const [chatBox, panelBox] = await Promise.all([definitionChat.root.boundingBox(), panel.root.boundingBox()]);
    expect(chatBox!.x + chatBox!.width).toBeLessThanOrEqual(panelBox!.x + 0.5);

    await panel.documentsTab.click();
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    // It opens on its find field, 14px under the tab bar, its Attachments heading 14px under that.
    const [body, field, heading] = await Promise.all(
      [panel.body, panel.find.locator('..'), panel.headings.first()].map(async (locator) => (await locator.boundingBox())!),
    );
    expect(field.y - body.y).toBeCloseTo(14, 0);
    expect(heading.y - (field.y + field.height)).toBeCloseTo(14, 0);
    await panel.draftTab.click();
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await panel.documentsTab.click();

    await page.reload();
    await waitForUiState(page, 'project.head', 'ready');
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    await projectHead.open(other);
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await projectHead.open(id);
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
  });
});

test.describe('The Draft tab', () => {
  test('reads Empty before the first save; a save shows live, its title, prose and asks, Pilot’s dots while its turn runs, then what Create project does', async ({
    people,
    projects,
    projectHead,
    panel,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const read = panel.readDraft();
    await projectHead.open(id);
    await read;
    await deploymentSse.ensureConnected();
    await expect(panel.draft.empty).toHaveText(EMPTY);
    await expect(panel.draft.root).toHaveCount(0);

    const title = makeUnique('Summer trip');
    await projects.saveProjectDocument(id, 'draft', draftText(title, SLEEP, COUNT));
    await expect(panel.draft.title).toHaveText(title);
    await expect(panel.draft.prose).toHaveText(['A week by the lake.', 'Where do we sleep?', 'How many go?']);
    await expect(panel.draft.blocks).toHaveCount(2);
    await expect(panel.draftBlock('D1').options).toHaveText(['Tent', 'Cabin']);
    await expect(panel.draft.writing).toBeVisible();
    await expect(panel.draft.foot).toHaveCount(0);
    await expect(panel.draft.empty).toHaveCount(0);

    await projects.endTurn(id);
    await expect(panel.draft.writing).toHaveCount(0);
    await expect(panel.draft.foot).toHaveText(FOOT);
  });

  test('says “The draft did not load” in the draft’s place where its read fails, and draws the draft once a later read lands', async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    panel,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const title = makeUnique('Failed');
    await projects.saveProjectDocument(id, 'draft', draftText(title));
    const read = panel.readDraft();
    await projectHead.open(id);
    await read;
    await expect(panel.draft.title).toHaveText(title);

    // The browser's session now lacks the editor role, and the API refuses the tab's read again.
    await expectConsoleError(page, /403/);
    await people.withoutRole();
    await timeline.refocus();
    await expect(panel.draft.failed).toHaveText('The draft did not load.');
    await expect(panel.draft.root).toHaveCount(0);
    await expect(panel.draft.empty).toHaveCount(0);

    await people.firstSignIn();
    await timeline.refocus();
    await expect(panel.draft.failed).toHaveCount(0);
    await expect(panel.draft.title).toHaveText(title);
  });

  test('a link to a document Pilot attached opens it in the overlay, whose Discuss quotes it into the definition chat; nothing else in it links, another link or a ticket id', async ({
    page,
    backendUrl,
    people,
    projects,
    projectHead,
    links,
    panel,
    overlay,
    definitionChat,
  }) => {
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const {
      batch,
      ids: [handover],
    } = await projects.attachToDraft(id, [{ title: 'Handover', filename: 'handover.md', content_type: 'text/markdown', content: '# Handover\n\nThe lake.\n' }]);
    const words = `See [the handover](attachments/${batch}/handover.md), [the site](https://example.com/site) and RB-12.\n`;
    await projects.saveProjectDocument(id, 'draft', `# The trip\n\n${words}`);
    await projects.endTurn(id);
    await projectHead.open(id);

    await expect(panel.draft.prose).toHaveText('See the handover, the site and RB-12.');
    await expect(panel.draft.root.getByRole('link')).toHaveText(['the handover']);
    await expect(panel.draft.links).toHaveText(['the handover']);

    await panel.draft.links.click();
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(id)}/attachments/${handover}`));
    await expect(overlay.title).toHaveText('Handover');
    await expect(overlay.sub).toHaveText('Attachment of the draft');
    await expect(overlay.attachment.prose).toContainText('The lake.');

    // The definition chat lies under the attachment's tab: Discuss shows the chat's.
    await overlay.discuss.click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(overlay.root).toHaveCount(0);
    await expect(definitionChat.chips).toHaveAttribute('data-link', new RegExp(`/attachments/${batch}/handover\\.md$`));
    await expect(definitionChat.field).toBeFocused();
  });

  test('answers its asks in place, each as the timeline answers its kind, written into project.md; an ask Pilot changes or deletes is drawn as the draft now stands', { tag: '@core' }, async ({
    people,
    projects,
    projectHead,
    panel,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const title = makeUnique('Asks');
    await projects.saveProjectDocument(id, 'draft', draftText(title, SLEEP, COUNT, VAN));
    await projects.endTurn(id);
    await projectHead.open(id);
    await deploymentSse.ensureConnected();
    await expect(panel.draft.blocks).toHaveCount(3);

    // Pilot reworks the draft: Where to sleep gets a third option, How many is gone.
    await projects.saveProjectDocument(
      id,
      'draft',
      draftText(title, '## Where do we sleep?\n\n```decision id=D1\noptions:\n  - Tent\n  - Cabin\n  - Hut\n```\n', VAN),
    );
    await projects.endTurn(id);
    await expect(panel.draftBlock('D1').options).toHaveText(['Tent', 'Cabin', 'Hut']);
    await expect(panel.draftBlock('Q1').root).toHaveCount(0);
    await expect(panel.draft.blocks).toHaveCount(2);

    const sleep = panel.draftBlock('D1');
    await expect(sleep.kind).toHaveText('Decision');
    await expect(sleep.other).toBeVisible();
    let answered = panel.answered('answer');
    await sleep.option('Cabin').click();
    await answered;
    await expect(sleep.option('Cabin')).toHaveAttribute('data-chosen', 'true');
    await expect(sleep.answered).toBeVisible();
    // Answered in the draft, it is the person's until Create: it takes another answer.
    await expect(sleep.option('Tent')).toBeEnabled();
    answered = panel.answered('answer');
    await sleep.option('Tent').click();
    await answered;
    await expect(sleep.option('Tent')).toHaveAttribute('data-chosen', 'true');

    const van = panel.draftBlock('A1');
    await van.paste.fill('Booked for the 3rd');
    answered = panel.answered('done');
    await van.done.click();
    await answered;

    const blocks = (await projects.draft(id)).body.flatMap((part) => (part.type === 'block' ? [part.block] : []));
    expect(blocks.find((block) => block.id === 'D1')).toMatchObject({ answer: 'Tent', via: 'app', by: { kind: 'person', handle: me.handle } });
    expect(blocks.find((block) => block.id === 'A1')).toMatchObject({ note: 'Booked for the 3rd', by: { kind: 'person', handle: me.handle } });
    expect(blocks.find((block) => block.id === 'A1')!.done).not.toBeNull();
  });
});

test.describe('A draft’s ask and its definition chat', () => {
  test('Discuss puts the ask’s link into the definition chat’s composer as a chip, the focus in its field; sent, the link drawn as the ask’s name goes back to the ask in the Draft tab, its section’s heading at the top', async ({
    people,
    projects,
    projectHead,
    panel,
    definitionChat,
    chats,
  }) => {
    const me = await people.signIn();
    const { id, folder } = await projects.makeDraft({ members: [me.handle!] });
    const title = makeUnique('Discussed');
    await projects.saveProjectDocument(id, 'draft', draftText(title, LAKE, SLEEP, GEAR, LAKE));
    await projects.endTurn(id);
    await projectHead.open(id);

    // An ask with no section of its own is named by the draft's title and its id; a second Discuss
    // puts its chip before the first, and a chip's cross leaves it out.
    for (const ask of ['D2', 'D3']) {
      await panel.draftBlock(ask).head.hover();
      await panel.draftBlock(ask).discuss.click();
    }
    await expect(definitionChat.chipLabels).toHaveText([`${title} · D3`, `${title} · D2`]);
    await definitionChat.chipRemoves.first().click();
    await definitionChat.chipRemoves.first().click();
    await expect(definitionChat.chips).toHaveCount(0);
    await expect(definitionChat.field).toBeFocused();

    const sleep = panel.draftBlock('D1');
    await expect(sleep.discuss).toHaveAttribute('title', 'Discuss: quote this block into the project’s chat');
    await sleep.head.hover();
    await sleep.discuss.click();
    await expect(definitionChat.chips).toHaveAttribute('data-link', /\/project\/blocks\/D1-where-do-we-sleep$/);
    await expect(definitionChat.chipLabels).toHaveText('Where do we sleep?');
    await expect(definitionChat.field).toBeFocused();
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');

    const opened = await chats.opening(id, folder);
    await definitionChat.field.pressSequentially('A tent, surely?');
    const link = await definitionChat.chips.getAttribute('data-link');
    const sent = definitionChat.acted('send');
    await definitionChat.send.click();
    await sent;
    await opened();
    const reference = definitionChat.messageTexts.getByTestId('reference');
    await expect(reference).toHaveAttribute('data-ref', link!);
    await expect(reference).toHaveText('Where do we sleep?');
    await expect(definitionChat.chips).toHaveCount(0);

    await panel.documentsTab.click();
    await reference.click();
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await expect(sleep.root).toHaveClass(/\bflash\b/);
    await expect(sleep.root).toHaveCSS('animation-name', 'jump');
    await expect.poll(() => panel.topOf(panel.draft.root.getByRole('heading', { name: 'Where do we sleep?' }))).toBe(BLOCK_MARGIN);
  });

  test('answered in the chat, the ask shows In the chat, going to the message that gave it in the definition chat; the answer’s effect line goes back to the ask', async ({
    people,
    projects,
    projectHead,
    controller,
    panel,
    definitionChat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const { id, folder } = await projects.makeDraft({ members: [me.handle!] });
    const title = makeUnique('In the chat');
    await projects.saveProjectDocument(id, 'draft', draftText(title, SLEEP));
    await projects.endTurn(id);
    await projectHead.open(id);
    await deploymentSse.ensureConnected();

    const opened = await chats.opening(id, folder);
    await chats.send(id, 'The tent.');
    const session = await opened();
    await controller.play(chats.store, session, [text('tent', 'The tent it is.')]);
    // The chat's answer needs its turn in flight on the server, not only in the fake: the reply shows first.
    await expect(definitionChat.texts).toHaveText(['The tent it is.']);
    await chats.answer(id, 'project.md/D1', 'Tent', me.handle!, { note: 'The tent.', toolUseId: 'toolu_tent' });
    await controller.finish(chats.store, session, 'success', 'The tent it is.');
    await chats.idle(id);

    const sleep = panel.draftBlock('D1');
    await expect(sleep.inChat).toHaveText('In the chat');
    await expect(sleep.option('Tent')).toHaveAttribute('data-chosen', 'true');
    await sleep.inChat.click();
    await expect(definitionChat.messageTexts.first()).toHaveClass(/\bflash\b/);
    await expect(definitionChat.messageTexts.first()).toHaveCSS('animation-name', 'jump');
    await expect(definitionChat.messages.first()).toBeInViewport();

    await panel.documentsTab.click();
    await definitionChat.replies.getByText(`Answered · D1 · ${title}`).click();
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await expect(sleep.root).toHaveClass(/\bflash\b/);
    await expect(sleep.root).toHaveCSS('animation-name', 'jump');
  });
});

test.describe('A draft’s Documents tab', () => {
  test('lists what Pilot attached so far, newest first, the files of one call under one row, each opening in the overlay; “None yet” before any', async ({
    page,
    people,
    projects,
    projectHead,
    panel,
    overlay,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const { id: bare } = await projects.makeDraft({ members: [me.handle!] });
    const {
      ids: [card],
    } = await projects.attachToDraft(id, [{ title: 'The card', filename: 'card.txt', content_type: 'text/plain', content: 'RB-12\n' }]);
    const { batch, ids: pair } = await projects.attachToDraft(id, [
      { title: 'Handover', filename: 'handover.md', content_type: 'text/markdown', content: '# Handover\n' },
      { title: 'Map', filename: 'map.txt', content_type: 'text/plain', content: 'North.\n' },
    ]);

    await projectHead.open(bare);
    await panel.documentsTab.click();
    await expect(panel.noAttachments).toHaveText('None yet. Pilot attaches here what you point it at in the chat: a card, a handover, a design.');
    await expect(panel.count).toHaveCount(0);

    await projectHead.open(id);
    await panel.documentsTab.click();
    await expect(panel.headings).toHaveText(['Attachments']);
    await expect(panel.projectDocument.root).toHaveCount(0);
    await expect(panel.noDocuments).toHaveCount(0);
    await expect(panel.count).toHaveText('3');
    await expect(panel.attachments.getByTestId('panel.row.title')).toHaveText(['Handover', 'Map', 'The card']);
    const timeline = await projects.timeline(id);
    const copiedAt = timeline.unhung_attachments.find((each) => each.id === card)!.copied_at;
    await expect(panel.attachment(card).sub).toHaveText(stamp(copiedAt));
    await expect(panel.batches).toHaveCount(1);
    const together = panel.batch(batch);
    const pairAt = timeline.unhung_attachments.find((each) => each.id === pair[0])!.copied_at;
    await expect(together.head.sub).toHaveText(stamp(pairAt));
    await expect(together.files.getByTestId('panel.row.sub')).toHaveText(['handover.md', 'map.txt']);

    await panel.attachment(card).root.click();
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(id)}/attachments/${card}`));
    await expect(overlay.title).toHaveText('The card');
    await expect(overlay.sub).toHaveText('Attachment of the draft');
    await expect(overlay.attachment.text).toHaveText('RB-12');
  });
});

test.describe('A draft’s panel at the narrow width', () => {
  test.use({ viewport: { width: 1000, height: 700 } });

  test('stands open from the start beside the definition chat, on its Draft tab; Discuss on an ask leaves it open, the quote in the composer', async ({
    people,
    projects,
    projectHead,
    panel,
    definitionChat,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const title = makeUnique('Narrow');
    await projects.saveProjectDocument(id, 'draft', draftText(title, SLEEP));
    await projects.endTurn(id);
    await projectHead.open(id);
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    const [side, chat] = await Promise.all([panel.root.boundingBox(), definitionChat.root.boundingBox()]);
    expect(side!.x + side!.width).toBeCloseTo(1000, 0);
    expect(chat!.x + chat!.width).toBeLessThanOrEqual(side!.x + 1);
    expect(await isOnTop(panel.draft.root)).toBe(true);

    await panel.draftBlock('D1').head.hover();
    await panel.draftBlock('D1').discuss.click();
    await expect(panel.root).toBeVisible();
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await expect(definitionChat.chips).toHaveAttribute('data-link', /\/project\/blocks\/D1(-|$)/);
    await expect(definitionChat.field).toBeFocused();
  });
});
