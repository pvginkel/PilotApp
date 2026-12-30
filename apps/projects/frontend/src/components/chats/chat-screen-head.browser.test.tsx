/**
 * The head of a conversation's view on a phone (F178.3): the arrow back, a chat's status mark and its
 * title on one line, and under them, inside the head and lined up with the title, where the chat runs;
 * a new chat's with no mark. That a row opens its chat so is tests/chats/phone.spec.ts's, and that the
 * mark follows the chat live tests/chats/phone-conversation.spec.ts's.
 */

import type { ReactNode } from 'react';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { ConversationHeadFrame, NewChatTitles, PickedLine } from '@/components/chats/chat-screen';
import { boxOf } from 'pilot-ui/testing/boxes';
import { chatOf, IN_CAMP, OpenedChat, WholeChatList } from '@/testing/chats';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';

const FLEET = { read: true, environments: [environment('camp', { name: 'The camp' })] };

/** A view over the list on a phone, by the parts of its head. */
async function view(conversation: ReactNode) {
  await page.viewport(390, 844);
  const drawn = (children: ReactNode) => (
    <WholeChatList chats={[]} over>
      {children}
    </WholeChatList>
  );
  const screen = await mount(drawn(conversation));
  const part = (name: string) => screen.getByTestId(`chats.${name}`);
  return {
    redrawn: (children: ReactNode) => screen.rerender(drawn(children)),
    head: part('head'),
    back: part('back'),
    mark: part('mark'),
    title: part('title'),
    /** Where the chat runs, on the line under the title. */
    where: part('line').css('.env-where'),
    env: part('line.env'),
    folder: part('line.folder'),
    pilot: part('line.pilot'),
    column: part('chat'),
  };
}

test('holds the arrow back, the status mark and the title on one line, and under them, inside it and lined up with the title, the environment and the folder', async () => {
  const chat = chatOf('c1', { ...IN_CAMP, title: 'Which trail do we take?' });
  const { redrawn, head, back, mark, title, where, env, folder, column } = await view(<OpenedChat chat={chat} fleet={FLEET} />);
  await expect.element(title).toHaveTextContent('Which trail do we take?');

  // The arrow back, then the mark, then the title, the mark on the title's line and the arrow beside it.
  await expect.element(mark).toHaveAttribute('title', 'Running');
  await expect.element(mark.css('svg')).toHaveClass('lucide-circle');
  const [arrow, sign, words] = [back, mark, title].map(boxOf);
  expect(arrow.right).toBeLessThanOrEqual(sign.left);
  expect(sign.right).toBeLessThanOrEqual(words.left);
  expect(sign.top + sign.height / 2).toBeCloseTo(words.top + words.height / 2, 0);
  expect(arrow.top).toBeLessThan(words.top + words.height / 2);
  expect(arrow.bottom).toBeGreaterThan(words.top + words.height / 2);

  // Under them the environment and the folder, the head grown past its one line's height to hold the two.
  await expect.element(env).toHaveTextContent('The camp');
  await expect.element(folder).toHaveTextContent('Camp');
  const [line, around] = [where, head].map(boxOf);
  expect(line.left).toBeCloseTo(words.left, 0);
  expect(line.top).toBeGreaterThanOrEqual(words.bottom);
  expect(line.bottom).toBeLessThanOrEqual(around.bottom);
  expect(around.height).toBeGreaterThan(52);
  expect(around.bottom).toBeLessThanOrEqual(boxOf(column).top);

  // The mark follows the chat: stopped, a square's outline.
  await redrawn(<OpenedChat chat={{ ...chat, running: false }} fleet={FLEET} />);
  await expect.element(mark).toHaveAttribute('title', 'Stopped');
  await expect.element(mark.css('svg')).toHaveClass('lucide-square');
});

test('has Pilot’s line under a chat with Pilot’s title, lined up with it', async () => {
  const { mark, title, where, pilot } = await view(<OpenedChat chat={chatOf('c1')} />);
  await expect.element(title).toHaveTextContent('Is the stove packed?');
  await expect.element(pilot).toHaveTextContent('Pilot');
  await expect.element(mark).toBeVisible();
  expect(boxOf(where).left).toBeCloseTo(boxOf(title).left, 0);
});

test('of a new chat has no mark, the pick’s line lined up with “New chat”, 6 px after the arrow', async () => {
  const { back, mark, title, where, pilot } = await view(
    <ConversationHeadFrame phone covered={false} onBack={() => undefined}>
      <NewChatTitles line={<PickedLine picked={{ pilot: true }} fleet={FLEET} />} />
    </ConversationHeadFrame>,
  );
  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(pilot).toHaveTextContent('Pilot');
  expect(mark.query()).toBeNull();
  // A phone's page draws at 107 %.
  expect(boxOf(title).left).toBeCloseTo(boxOf(back).right + (6 * 32) / 30, 0);
  expect(boxOf(where).left).toBeCloseTo(boxOf(title).left, 0);
});
