/**
 * Chat's list of chats around its rows (chat-list.tsx; F178.1), off a phone at the conversation's left
 * and on one a page of the home: its place, its tint and its head; nothing in the rows' place before
 * the first read; and the find's line of no match and its Esc. A row is chat-row.browser.test.tsx's;
 * the pages of twenty, the server's find, the list following live and a read that fails are
 * tests/chats/list.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { ConversationHeadFrame, NewChatTitles } from '@/components/chats/chat-screen';
import { boxOf } from 'pilot-ui/testing/boxes';
import { chatOf, WholeChatList } from '@/testing/chats';
import { WholeHomeHead } from '@/testing/heads';
import { mount } from '@/testing/mount';

const PHONE = { width: 390, height: 844 };

const styleOf = (element: Element) => getComputedStyle(element);

/** A new chat's head, nothing picked. */
const newChatHead = (phone: boolean) => (
  <ConversationHeadFrame phone={phone} covered={false} onBack={() => undefined}>
    <NewChatTitles line={null} />
  </ConversationHeadFrame>
);

/** `count` chats, the newest first. */
const many = (count: number) => Array.from({ length: count }, (_, n) => chatOf(`c${n}`, { title: `Row ${n}` }));

test('stands at the conversation’s left on the side’s tint, the find field, New chat and KubeCoder’s icon at its head', async () => {
  const screen = await mount(<WholeChatList chats={[chatOf('c1')]}>{newChatHead(false)}</WholeChatList>);
  const [list, head] = [screen.getByTestId('chats.list'), screen.getByTestId('chats.head')];

  // The side column's width, on the side's tint, the conversation's column beside it, the divider over its edge.
  const [pane, column, divider] = [list, screen.getByTestId('chats.conversation'), screen.getByTestId('chats.list.divider')].map(boxOf);
  expect(pane.x).toBe(0);
  expect(pane.width).toBe(parseFloat(styleOf(document.documentElement).getPropertyValue('--tabs')));
  expect(column.x).toBe(pane.right);
  expect(divider.x).toBe(pane.right - 3);
  expect(styleOf(list.element()).backgroundColor).toBe(styleOf(head.element()).backgroundColor);

  // Its head: the find field, then New chat and KubeCoder's icon, 4 px apart.
  const [find, newChat, icon] = ['find', 'new', 'envs'].map((part) => screen.getByTestId(`chats.list.${part}`));
  await expect.element(find).toHaveAttribute('placeholder', 'Find a chat');
  await expect.element(find).toHaveAttribute('aria-label', 'Find a chat');
  await expect.element(newChat).toHaveAttribute('title', 'New chat');
  await expect.element(icon).toHaveAttribute('title', 'Environments');
  expect(boxOf(newChat).x).toBeGreaterThan(boxOf(find).right);
  expect(boxOf(icon).x - boxOf(newChat).right).toBe(4);
  // The conversation's head keeps "New chat" and the pick's line alone.
  expect(head.getByRole('button').query()).toBeNull();
});

test('stands empty while its first read is under way, with no line in the rows’ place', async () => {
  const screen = await mount(<WholeChatList chats={undefined} />);
  await expect.element(screen.getByTestId('chats.list')).toBeVisible();
  for (const part of ['row', 'failed', 'none']) expect(screen.getByTestId(`chats.list.${part}`).query()).toBeNull();
  await screen.rerender(<WholeChatList chats={[chatOf('c1')]} />);
  await expect.element(screen.getByTestId('chats.list.row')).toHaveAttribute('data-chat-id', 'c1');
});

test('says that no chat matches a text none does; Esc clears the find field, which keeps the focus', async () => {
  const onFind = vi.fn();
  const screen = await mount(<WholeChatList chats={[chatOf('c1')]} onFind={onFind} />);
  const find = screen.getByTestId('chats.list.find');
  await find.fill('mole');
  expect(onFind.mock.calls).toEqual([['mole']]);
  await screen.rerender(<WholeChatList chats={[]} found="mole" onFind={onFind} />);
  await expect.element(screen.getByTestId('chats.list.none')).toHaveTextContent('No chat matches “mole”');
  expect(screen.getByTestId('chats.list.row').query()).toBeNull();

  await userEvent.keyboard('{Escape}');
  await expect.element(find).toHaveValue('');
  await expect.element(find).toHaveFocus();
  expect(onFind.mock.calls).toEqual([['mole'], ['']]);
  await userEvent.keyboard('{Escape}');
  await expect.element(find).toHaveValue('');
  expect(onFind).toHaveBeenCalledTimes(2);
});

test('its head scrolls away with the rows', async () => {
  const screen = await mount(<WholeChatList chats={many(20)} />);
  const find = screen.getByTestId('chats.list.find');
  await expect.element(find).toBeInViewport();
  screen.getByTestId('chats.list.row').nth(19).element().scrollIntoView();
  await expect.element(find).not.toBeInViewport();
});

test('on a phone is a page of the home: its head in the home’s form standing while the rows scroll, the find field scrolling with them, the rows across the page on its background', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(
    <div className="home">
      <WholeHomeHead />
    </div>,
  );
  const homeHead = screen.getByTestId('shell.home-head');
  const { backgroundColor, color } = styleOf(homeHead.element());
  const { height } = boxOf(homeHead);

  // Its head: the home's block of colour, "Chat", New chat and KubeCoder's icon, white on it.
  await screen.rerender(<WholeChatList chats={many(14)}>{newChatHead(true)}</WholeChatList>);
  const [head, list, find, newChat, icon] = ['.head', '', '.find', '.new', '.envs'].map((part) => screen.getByTestId(`chats.list${part}`));
  await expect.element(head).toHaveTextContent('Chat');
  expect(styleOf(head.element()).backgroundColor).toBe(backgroundColor);
  expect(boxOf(head).height).toBe(height);
  await expect.element(newChat).toHaveAttribute('title', 'New chat');
  await expect.element(icon).toHaveAttribute('title', 'Environments');
  for (const part of [head.css('h1'), newChat, icon]) expect(styleOf(part.element()).color).toBe(color);
  expect(boxOf(newChat).y).toBeLessThan(boxOf(find).y);
  expect(screen.getByTestId('chats.head').query()).toBeNull();

  // Across the page on its background, with no divider.
  expect(boxOf(list)).toMatchObject({ x: 0, width: PHONE.width });
  expect(screen.getByTestId('chats.list.divider').query()).toBeNull();
  const row = screen.getByTestId('chats.list.row').first();
  const behind = styleOf(screen.getByTestId('chats').element()).backgroundColor;
  for (const part of [list, row]) expect(styleOf(part.element()).backgroundColor).toBe(behind);
  expect(boxOf(row).width).toBe(PHONE.width);

  // The rows scroll under the head, the find field with them, over the tabs at the page's foot.
  const at = boxOf(head);
  list.css('.cl-scroll').element().scrollBy({ top: 300 });
  await expect.element(find).not.toBeInViewport();
  expect(boxOf(head)).toEqual(at);
  expect(boxOf(screen.getByTestId('home.tabs')).bottom).toBe(PHONE.height);
});
