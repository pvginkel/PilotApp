/**
 * *In the chat* as the project's chat takes it (F42.3; project-chat.tsx, use-in-chat.ts): the chat
 * goes to the message that gave the answer, in view and flashing, lets go of its end, and is not
 * taken as seen on the way there; in a page that is hidden it goes there as the page is shown. The button that asks for it is in-chat-button.browser.test.tsx's;
 * that it brings the Chat tab on top, and loads the chats before until the one holding the message, is
 * tests/chat/in-chat.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { goToChat } from '@/hooks/use-in-chat';
import { scrolled, textsOf, underMiddle } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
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

describe('In a page hidden and shown again', () => {
  /** Three messages, each over a reply taller than the pane, and what came after them. */
  const three = (...after: Parameters<typeof recordsOf>) =>
    chatOf('stages', recordsOf(sent('Gas for the stove.', 1, 'ada'), LONG, ended(), sent('And the dome.', 2, 'ada'), lineIn(2, LONG), ended({}, 2), sent('And the van.', 3, 'ada'), lineIn(3, LONG), ...after));

  /** Where a page in sight stands, gone to the second message. */
  async function stoodInSight(): Promise<number> {
    const chat = three();
    const { project, screen, body, messages } = await projectChat({ chats: [chat] });
    goToChat(project, { chat: chat.id, seq: 5 });
    await expectGoneTo(messages.nth(1), messages.last());
    // The whole message in the view's middle, the words of it under its person's name.
    expect(Math.abs(underMiddle(body, messages.nth(1)))).toBeLessThan(20);
    const { top } = scrolled(body);
    await screen.unmount();
    return top;
  }

  test('goes to the message as the page is shown, where a page in sight does, the last of two alone and once, and keeps it there', async () => {
    const stood = await stoodInSight();
    const chat = three();
    const { project, body, messages, redraw } = await projectChat({ chats: [chat] });
    await expect.poll(() => scrolled(body).furthest - scrolled(body).top).toBeLessThan(2);

    await hidePage();
    // No mark is given: one made on the way there fails the test.
    for (const seq of [2, 5]) {
      goToChat(project, { chat: chat.id, seq });
      await redraw({ chats: [chat], unread: true });
    }
    await showPage();
    expect(scrolled(body).top).toBe(stood);
    await expect.element(messages.nth(1)).toHaveClass('flash');
    // Looked at once: a flash of the first would be over a moment later.
    expect(messages.first().element().classList.contains('flash')).toBe(false);
    await expectGoneTo(messages.nth(1), messages.first());

    // Its end is let go: what comes there leaves the message where it is.
    await redraw({ chats: [three(lineIn(3, said('And one stage more.')))], unread: true });
    await expect.element(body.getByText('And one stage more.')).toBeInTheDocument();
    expect(scrolled(body).top).toBe(stood);

    await userEvent.wheel(body, { delta: { y: -100_000 } });
    await expect.poll(() => scrolled(body).top).toBe(0);
    await hidePage();
    await showPage();
    expect(scrolled(body).top).toBe(0);
  });

  test('a chat whose records come meanwhile goes to its message too', async () => {
    const stood = await stoodInSight();
    const chat = three();
    const { project, body, messages, redraw } = await projectChat({ chats: [{ ...chat, stream: { ...chat.stream, records: [], lastSeq: 0 } }] });
    await hidePage();
    goToChat(project, { chat: chat.id, seq: 5 });
    await redraw({ chats: [chat], unread: true });
    await showPage();
    expect(scrolled(body).top).toBe(stood);
    await expectGoneTo(messages.nth(1), messages.last());
  });

  test('a chat whose read fails meanwhile is gone to once it is read again', async () => {
    const chat = three();
    const { project, messages, failed, redraw } = await projectChat({ chats: [chat] });
    await hidePage();
    goToChat(project, { chat: chat.id, seq: 2 });
    await redraw({ chats: [chat] });
    await redraw({ chats: 'failed' });
    await showPage();
    await expect.element(failed).toBeVisible();

    await redraw({ chats: [chat] });
    await expectGoneTo(messages.first(), messages.nth(1));
  });
});
