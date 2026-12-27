/**
 * An ask Pilot added that the chat calls off on a person's word (DB 297): the brain's `cancel_ask`
 * closes it as cancelled, live, a folded one out of its fold; the call's line in the chat is its effect,
 * "Cancelled · <title>". Its line, under the cancelled mark with no Undo (F13.1), is
 * src/components/timeline/cancelled-mark.browser.test.tsx's; by whom it is closed, its block unanswered
 * and no job placed after it are the backend suite's (tests/engine/record/test_record_autopilot.py).
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '7d2b9e41-3c6a-4f85-b1e7-9a4c5d8f2e06';
const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });

const TENT = 'Which tent?';
const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const STOVE = 'Buy the gas';
const ACTION = 'Two canisters, before Friday.\n\n```action id=A1\n```\n';

test.describe('An ask the chat called off', () => {
  test('is done as cancelled, live, a folded one out of its fold, the call’s line in the chat its effect; the ask beside it stays open', { tag: '@live' }, async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Called off'), members: [me.handle!] });
    const tent = await projects.place(project, { kind: 'decision', title: TENT, text: DECISION, by_pilot: true });
    const stove = await projects.place(project, { kind: 'action', title: STOVE, text: ACTION, by_pilot: true });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(tent);
    await item.kind.click();
    await expect(item.root).toHaveAttribute('data-folded', 'true');

    const { session } = await chats.start(project, 'Never mind the tent, we sleep in the hut.');
    await controller.play(chats.store, session, [
      text('hut', 'The hut it is.'),
      toolUse('toolu_cancel', 'mcp__pilot__cancel_ask', { item: tent, for: me.handle }),
    ]);
    await chats.cancel(project, tent, me.handle!, { toolUseId: 'toolu_cancel' });

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.lineKind).toHaveAttribute('title', 'Cancelled');
    await expect(chat.root.getByTestId('chat.tool').last()).toHaveText(`Cancelled · ${TENT}`);

    expect((await projects.item(project, tent)).folded).toBe(false);
    await expect(timeline.item(stove).root).toHaveAttribute('data-state', 'open');

    await controller.finish(chats.store, session, 'success', 'Called off.');
    await chats.idle(project);
  });
});
