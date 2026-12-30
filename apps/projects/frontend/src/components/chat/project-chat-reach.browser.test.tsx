/**
 * How far back a project's chat shows (F130.1): its latest chat, "Load previous" bringing the one
 * before above what is in view, which stays where it is (C10); what it showed kept in the page by the
 * project, so that it shows again once the reader is back (C9), while its list is read too, unless
 * the project changed meanwhile, where none shows before the read says whether a chat opened (C11).
 * The journey over the tabs and the projects, and that a reload starts from the latest, are
 * tests/chat/chat-tab/closed-chats.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { ended, recordsOf, said, sent, server } from '@/testing/chat-lines';
import { chatOf, projectChat } from '@/testing/project-chat';

const CLOSED = server({ type: 'closed', cause: 'finished' }, null);
/** Thirty lines, taller than the pane. */
const long = (name: string) => Array.from({ length: 30 }, (_, index) => `${index + 1}. ${name} ${index + 1}, by the lake.`).join('\n');

const route = (words = 'By the lake.') => chatOf('route', recordsOf(sent('Plan the route.', 1, 'ada'), said(words), ended(), CLOSED));
const tent = (words = 'The dome.') => chatOf('tent', recordsOf(sent('And the tent?', 1, 'ada'), said(words), ended()));

test('“Load previous” brings the chat before above what is in view, over the line where it closed, and leaves the view where it is as that chat’s records land; it goes with the first chat', async () => {
  const latest = tent(long('Pitch'));
  const before = route(long('Stage'));
  // The chat before as the page first asks for its records: none has come.
  const chat = await projectChat({ chats: [{ ...before, stream: { ...before.stream, records: [], lastSeq: 0 } }, latest] });
  const { messages, body } = chat;
  const scrollTop = () => body.element().scrollTop;
  const under = (index: number) => boxOf(messages.nth(index)).top - boxOf(body).top;
  expect(textsOf(messages)).toEqual(['And the tent?']);
  await expect.element(chat.closed).not.toBeInTheDocument();
  await expect.element(chat.before).toHaveTextContent('Load previous');
  // It opens at its end: the reader scrolls up to the button.
  await expect.poll(scrollTop).toBeGreaterThan(100);
  await userEvent.wheel(body, { delta: { y: -100_000 } });
  await expect.poll(scrollTop).toBe(0);
  const at = under(0);

  await chat.before.click();
  await chat.redraw({ chats: [before, latest] });
  await expect.poll(() => textsOf(messages)).toEqual(['Plan the route.', 'And the tent?']);
  await expect.element(chat.closed).toHaveTextContent('Chat closed · 11:00');
  await expect.element(chat.before).not.toBeInTheDocument();
  await expect.poll(() => Math.abs(under(1) - at)).toBeLessThanOrEqual(1);
  expect(under(0)).toBeLessThan(0);
  const [above, line, below] = [messages.nth(0), chat.closed, messages.nth(1)].map((each) => boxOf(each).top);
  expect(above).toBeLessThan(line!);
  expect(line).toBeLessThan(below!);
});

describe('Left with the chat before loaded and opened again, it', () => {
  /** The chat left on both its chats, the one before loaded. */
  async function left() {
    const chat = await projectChat({ chats: [route(), tent()] });
    await chat.before.click();
    await expect.poll(() => textsOf(chat.messages)).toEqual(['Plan the route.', 'And the tent?']);
    await chat.screen.unmount();
  }

  const expectBoth = async (chat: Awaited<ReturnType<typeof projectChat>>) => {
    await expect.poll(() => textsOf(chat.messages)).toEqual(['Plan the route.', 'And the tent?']);
    await expect.element(chat.closed).toHaveLength(1);
    await expect.element(chat.before).not.toBeInTheDocument();
  };

  test('shows both again', async () => {
    await left();
    await expectBoth(await projectChat({ chats: [route(), tent()] }));
  });

  test('shows both while its list is read, where the project did not change meanwhile', async () => {
    await left();
    const chat = await projectChat({ chats: [route(), tent()], reading: true });
    expect(textsOf(chat.messages)).toEqual(['Plan the route.', 'And the tent?']);
    await chat.redraw({ reading: false });
    await expectBoth(chat);
  });

  test('shows neither while its list is read, where the project changed meanwhile, and then the chat that opened, alone', async () => {
    await left();
    const chat = await projectChat({ chats: [route(), tent()], reading: true, changedUnshown: true });
    expect(chat.screen.getByTestId('chat').element().childNodes).toHaveLength(0);

    const packed = chatOf('tent', recordsOf(sent('And the tent?', 1, 'ada'), said('The dome.'), ended(), CLOSED));
    const stove = chatOf('stove', recordsOf(sent('And the stove?', 1, 'ada'), said('The gas one.'), ended()));
    await chat.redraw({ chats: [route(), packed, stove], reading: false, changedUnshown: false });
    await expect.poll(() => textsOf(chat.messages)).toEqual(['And the stove?']);
    await expect.element(chat.closed).not.toBeInTheDocument();
    await expect.element(chat.before).toHaveTextContent('Load previous');
  });
});
