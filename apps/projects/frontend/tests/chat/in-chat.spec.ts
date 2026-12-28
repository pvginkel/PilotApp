/**
 * *In the chat* (F42.3) on a block answered in the chat, in its head and in a one-ask item's done
 * line: it opens the side panel on the Chat tab, on top, with nothing quoted, loads the chats before
 * until the one holding the answer, and scrolls to the message that gave it and flashes it; on a phone
 * it shows the Chat tab there. The button as it stands, on a phone its icon alone (F98.3), is
 * src/components/chat/in-chat-button.browser.test.tsx's, and the chat's end let go and not taken as
 * seen project-chat-gone-to.browser.test.tsx's there.
 */

import { test, expect } from '../support/fixtures';
import type { Chats } from '../support/chats';
import type { Controller } from '../support/controller';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '4c8e1a72-9d3b-4f60-a5e2-7b1d6c9f0e34';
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

// A reply taller than the tab's view.
const ROUTE = Array.from({ length: 40 }, (_, index) => `Stage ${index + 1}, by the lake.`).join('\n\n');

/** Pilot's reply to the message in flight, and the end of its turn. */
async function reply(controller: Controller, chats: Chats, session: string, id: string, words: string): Promise<void> {
  await controller.play(chats.store, session, [text(id, words)]);
  await controller.finish(chats.store, session, 'success', words);
}

test.describe('In the chat', () => {
  test.use({ viewport: { width: 1280, height: 600 } });

  test('in an earlier chat loads the chats before until the one holding it, and goes to the message there', { tag: ['@core', '@flow'] }, async ({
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
    const project = await projects.makeWithSession({ name: makeUnique('Earlier'), members: [me.handle!] });
    const tent = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const first = await chats.start(project, 'The dome.');
    await chats.answer(project, `${tent}/D1`, 'Dome', me.handle!, { note: 'The dome.', toolUseId: 'toolu_tent' });
    await reply(controller, chats, first.session, 'tent', 'The dome, then.');
    await chats.idle(project);
    // Finish closes the chat; after Reopen the next message starts another.
    await projects.transition(project, 'finished');
    await projects.transition(project, 'reopened');
    const second = await chats.start(project, 'And the stove?');
    await reply(controller, chats, second.session, 'stove', ROUTE);
    await chats.idle(project);

    await timeline.open(project);
    await expect(chat.messageTexts).toHaveText(['And the stove?']);
    await expect(chat.before).toBeVisible();

    // From the Documents tab: the Chat tab comes on top, nothing quoted in its composer.
    await panel.documentsTab.click();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'false');
    await holdFlashes(page);
    await timeline.item(tent).lineInChat.click();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(chat.chips).toHaveCount(0);
    await expect(chat.messageTexts).toHaveText(['The dome.', 'And the stove?']);
    await expect(chat.closed).toHaveCount(1);
    await expect(chat.before).toHaveCount(0);
    await expect(chat.messageTexts.first()).toHaveClass(/\bflash\b/);
    await expect(chat.messages.first()).toBeInViewport();
    // Held there, not at the chat's end under the reply.
    expect(await chat.body.evaluate((body) => body.scrollHeight - body.scrollTop - body.clientHeight)).toBeGreaterThan(100);
  });
});

test.describe('In the chat on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('comes into a block’s head as the answer is recorded, and shows the Chat tab at the message, the chat’s end not taken as seen', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    phoneTabs,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Phone'), members: [me.handle!] });
    const packing = await projects.place(project, { kind: 'document', title: 'Packing', text: PACKING });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const { session } = await chats.start(project, 'Gas for the stove.');
    await chats.answer(project, `${packing}/D1`, 'Gas', me.handle!, { toolUseId: 'toolu_stove' });
    await reply(controller, chats, session, 'stove', ROUTE);
    await chats.idle(project);
    expect((await chats.list(project)).unread).toBe(true);

    await holdFlashes(page);
    await timeline.item(packing).blockAt('D1').inChat.click();
    await expect(phoneTabs.tab('chat')).toHaveAttribute('aria-selected', 'true');
    await expect(chat.root).toBeInViewport();
    await expect(chat.messageTexts.first()).toHaveClass(/\bflash\b/);
    await expect(chat.messages.first()).toBeInViewport();
    expect((await chats.list(project)).unread).toBe(true);
  });
});
