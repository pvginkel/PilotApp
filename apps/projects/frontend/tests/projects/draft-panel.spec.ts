/**
 * A draft's side panel (F46.2, F46.3) beside its definition chat, on the real page. Its Draft tab
 * shows `project.md` as Pilot writes it, live: "Empty" before the first save, then its title, its
 * prose and its asks, Pilot's dots while the turn runs; a link in it to a document Pilot attached
 * opens that in the overlay, and nothing else in it links (F47.3); a read that fails says so (F113).
 * Its asks are answered in place, as the timeline answers an ask of the same kind, and written into
 * `project.md` (F47.4); an ask Pilot changes or deletes is drawn as the draft now stands. The
 * definition chat stands in the timeline's place, so a draft's ask's ties to it land
 * there: Discuss quotes the ask into its composer (F39.1), an ask answered in it shows *In the chat*
 * going to the message (F42.3), and the answer's effect line, as a quote's chip, goes back to the ask
 * in the Draft tab (F41, F39.3). The tab's words by the draft it is given, the panel's tabs, its place
 * beside the page at each width and its Documents tab are the unit tests' beside
 * src/components/panel/.
 */

import { test, expect } from '../support/fixtures';
import { holdFlashes } from '../support/flash';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { BLOCK_MARGIN } from '../support/landing';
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

const SLEEP = '## Where do we sleep?\n\n```decision id=D1\noptions:\n  - Tent\n  - Cabin\n```\n';
const COUNT = '## How many go?\n\n```question id=Q1\n```\n';
const VAN = '## Book the van\n\n```action id=A1\n```\n';
const GEAR = '## Gear\n\n```decision id=D2\noptions:\n  - Dome\n  - Tunnel\n```\n\n```decision id=D3\noptions:\n  - Wool\n  - Down\n```\n';
const draftText = (title: string, ...asks: string[]) => [`# ${title}\n`, 'A week by the lake.\n', ...asks].join('\n');
/** Enough words that the Draft tab scrolls. */
const LAKE = `${Array.from({ length: 30 }, (_, index) => `Day ${index + 1} by the lake.`).join('\n\n')}\n`;

test.describe('The Draft tab', () => {
  test('a link to a document Pilot attached opens it in the overlay, whose Discuss quotes it into the definition chat; nothing else in it links, another link or a ticket id', { tag: '@flow' }, async ({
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

  test('answers its asks in place, each as the timeline answers its kind, written into project.md; an ask Pilot changes or deletes is drawn as the draft now stands', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    panel,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    await projectHead.open(id);
    await deploymentSse.ensureConnected();
    await expect(panel.draft.empty).toBeVisible();

    // The first save shows live, Pilot's dots with it until his turn ends.
    const title = makeUnique('Asks');
    await projects.saveProjectDocument(id, 'draft', draftText(title, SLEEP, COUNT, VAN));
    await expect(panel.draft.title).toHaveText(title);
    await expect(panel.draft.blocks).toHaveCount(3);
    await expect(panel.draft.writing).toBeVisible();
    await projects.endTurn(id);
    await expect(panel.draft.writing).toHaveCount(0);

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

    // The browser's session now lacks the editor role, and the API refuses the tab's next read.
    await expectConsoleError(page, /403/);
    await people.withoutRole();
    await timeline.refocus();
    await expect(panel.draft.failed).toHaveText('The draft did not load.');
    await expect(panel.draft.root).toHaveCount(0);
  });
});

test.describe('A draft’s ask and its definition chat', () => {
  test('Discuss puts the ask’s link into the definition chat’s composer as a chip, the focus in its field; sent, the link drawn as the ask’s name goes back to the ask in the Draft tab, its section’s heading at the top', { tag: '@flow' }, async ({
    page,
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
    await holdFlashes(page);
    await reference.click();
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await expect(sleep.root).toHaveClass(/\bflash\b/);
    await expect(sleep.root).toHaveCSS('animation-name', 'jump');
    await expect.poll(() => panel.topOf(panel.draft.root.getByRole('heading', { name: 'Where do we sleep?' }))).toBe(BLOCK_MARGIN);
  });

  test('answered in the chat, the ask shows In the chat, going to the message that gave it in the definition chat; the answer’s effect line goes back to the ask', { tag: '@flow' }, async ({
    page,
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
    await holdFlashes(page);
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
