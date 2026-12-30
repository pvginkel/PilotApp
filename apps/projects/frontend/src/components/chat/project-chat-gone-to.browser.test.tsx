/**
 * *In the chat* as the project's chat takes it (F42.3; project-chat.tsx, use-in-chat.ts): the chat
 * goes to the message that gave the answer, in view and flashing, lets go of its end, and is not
 * taken as seen on the way there. The button that asks for it is in-chat-button.browser.test.tsx's;
 * that it brings the Chat tab on top, and loads the chats before until the one holding the message, is
 * tests/chat/in-chat.spec.ts's.
 */

import { expect, test } from 'vitest';
import type { Locator } from 'vitest/browser';
import { goToChat } from '@/hooks/use-in-chat';
import { scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { ended, lineIn, recordsOf, said, sent } from '@/testing/chat-lines';
import { chatOf, projectChat } from '@/testing/project-chat';

/** A reply taller than the pane. */
const LONG = said(Array.from({ length: 40 }, (_, index) => `Stage ${index + 1}, by the lake.`).join('\n\n'));

async function expectGoneTo(message: Locator, other: Locator) {
  await expect.element(message).toHaveClass('flash');
  expect(getComputedStyle(message.element()).animationName).toBe('jump');
  await expect.element(message).toBeInViewport();
  await expect.element(other).not.toBeInViewport();
}

test('goes to the message that gave the answer, in view and flashing, and from there to another’s, the chat’s end let go and the reply unread at it not marked seen', async () => {
  const tent = chatOf('tent', recordsOf(sent('Gas for the stove.', 1, 'ada'), LONG, ended(), sent('And the dome.', 2, 'ada'), lineIn(2, LONG), ended({}, 2)));
  // The press shows the tab: the place is there before the chat is.
  const { project, screen } = await projectChat({ chats: [tent] });
  await screen.unmount();
  goToChat(project, { chat: tent.id, seq: 2 });

  // No mark is given: one made fails the test. The chat's records come once it shows.
  const { body, messages, redraw } = await projectChat({ chats: [{ ...tent, stream: { ...tent.stream, records: [], lastSeq: 0 } }], unread: true });
  await redraw({ chats: [tent] });
  expect(textsOf(messages)).toEqual(['Gas for the stove.', 'And the dome.']);
  await expectGoneTo(messages.first(), messages.last());
  goToChat(project, { chat: tent.id, seq: 5 });
  await expectGoneTo(messages.last(), messages.first());
  expect(scrolled(body).furthest - scrolled(body).top).toBeGreaterThan(100);
});
