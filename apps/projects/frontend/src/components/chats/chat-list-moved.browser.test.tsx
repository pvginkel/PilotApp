/**
 * The open chat's row where a message moves it in Chat's list (chat-list.tsx; F178.1): the list scrolls
 * as little as keeps it in view, down past its fold as other chats move over it, or back to its top.
 * That the rows move live, the newest first, is tests/chats/list.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import type { ListedChat } from '@/hooks/use-chat-list';
import { chatOf, WholeChatList } from '@/testing/chats';
import { mount } from '@/testing/mount';

const OPEN = chatOf('open', { title: 'Which tent?' });
const NEWER = Array.from({ length: 8 }, (_, n) => chatOf(`newer-${n + 1}`, { title: `Chat ${n + 1}` }));

test('keeps the open chat’s row in view where a message moves it, down past the list’s fold or back to its top', async () => {
  await page.viewport(1280, 480);
  const drawn = (chats: ListedChat[]) => <WholeChatList chats={chats} open="open" />;
  const older = Array.from({ length: 3 }, (_, n) => chatOf(`older-${n + 1}`));
  const screen = await mount(drawn([OPEN, ...older]));
  const find = screen.getByTestId('chats.list.find');
  const row = (id: string) => screen.css(`[data-chat-id="${id}"]`);
  await expect.element(find).toBeInViewport();
  await expect.element(row('open')).toBeInViewport({ ratio: 1 });

  // Chats newer than it move it down past the list's fold: the rows scroll to keep it in view.
  const newest = [...NEWER].reverse();
  await screen.rerender(drawn([...newest, OPEN, ...older]));
  await expect.element(row('open')).toBeInViewport({ ratio: 1 });
  await expect.element(find).not.toBeInViewport();
  await expect.element(row(newest[0].id)).not.toBeInViewport();

  // A message puts it first again: in view at the list's top.
  await screen.rerender(drawn([OPEN, ...newest, ...older]));
  await expect.element(row('open')).toBeInViewport({ ratio: 1 });
});
