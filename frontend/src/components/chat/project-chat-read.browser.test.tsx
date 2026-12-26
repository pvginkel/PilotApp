/** What a project's chat shows before it has a chat to show (F113): nothing while its chats' first read is on its way, then what to ask. That a refused read is said, and the chat drawn once a later one lands, is tests/chat/chat-tab/closed-chats.spec.ts's. */

import { expect, test } from 'vitest';
import { projectChat } from '@/testing/project-chat';

const EMPTY = 'Ask Pilot about this project: how a session is going, what an item means, a change to the plan. Discuss on an item quotes it here.';

test('draws nothing while its chats are read, then says what to ask where the project has none', async () => {
  const chat = await projectChat({ chats: 'pending', reading: true });
  await expect.element(chat.field).toBeVisible();
  expect(chat.screen.getByTestId('chat').element().childNodes).toHaveLength(0);

  await chat.redraw({ chats: [], reading: false });
  await expect.element(chat.empty).toHaveTextContent(EMPTY);
  expect(chat.screen.getByTestId('chat').element().children).toHaveLength(1);
});
