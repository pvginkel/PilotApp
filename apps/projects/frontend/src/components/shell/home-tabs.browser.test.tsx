/**
 * The home's tab line on a phone (home-tabs.tsx; F175.5), at the foot of the home and of Chat's list:
 * Projects and Chat, the one showing on its pill, Chat's dot, and out of view wherever a view lies over the
 * list. What a tab's press does to the browser's history is tests/chats/phone.spec.ts's, the keyboard over
 * the line src/hooks/use-keyboard.browser.test.tsx's, and what any tab line does pilot-ui's
 * tab-line.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { HomeFrame } from '@/components/projects/phone-home';
import { HomeTabLine } from '@/components/shell/home-tabs';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { chatOf, OpenedChat, WholeChatList } from '@/testing/chats';
import { WholeHomeHead } from '@/testing/heads';
import { mount } from '@/testing/mount';
import { projectTab, WholeProjectList } from '@/testing/project-list';

const PHONE = { width: 390, height: 844 };

const home = (
  <div className="flex h-window flex-col">
    <div className="screen-stack">
      <HomeFrame head={<WholeHomeHead />} tabs={<HomeTabLine shown="projects" dot={false} />}>
        <WholeProjectList projects={[projectTab()]} />
      </HomeFrame>
    </div>
  </div>
);

test('Chat’s tab has its dot while a reply is unread, and says so', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(<HomeTabLine shown="projects" dot />);
  const chat = screen.getByTestId('home.tabs.chat');
  await expect.element(screen.getByTestId('home.tabs.chat.unread')).toBeVisible();
  await expect.element(chat).toHaveAccessibleName('Chat, a reply unread');

  await screen.rerender(<HomeTabLine shown="projects" dot={false} />);
  await expect.element(screen.getByTestId('home.tabs.chat.unread')).not.toBeInTheDocument();
  await expect.element(chat).toHaveAccessibleName('Chat');
});

test('stands at the home’s foot and at Chat’s list’s, Projects and Chat each its icon over its name, the one showing on its pill; out of view under a view', async () => {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(home);
  const tabs = screen.getByTestId('home.tabs');
  const [projects, chat] = ['projects', 'chat'].map((tab) => screen.getByTestId(`home.tabs.${tab}`));

  // At the home's foot, across it: Projects showing, then Chat, and no other screen.
  expect(textsOf(tabs.getByRole('tab'))).toEqual(['Projects', 'Chat']);
  await expect.element(projects).toHaveAttribute('aria-selected', 'true');
  await expect.element(chat).toHaveAttribute('aria-selected', 'false');
  const line = boxOf(tabs);
  expect(line.width).toBe(PHONE.width);
  expect(line.bottom).toBe(PHONE.height);
  expect(boxOf(screen.getByTestId('home.list')).bottom).toBeLessThanOrEqual(line.y);
  await expect.element(projects.css('svg path').first()).toHaveAttribute('d', 'M3 7V5a2 2 0 0 1 2-2h2');
  await expect.element(chat.css('svg')).toHaveClass('lucide-message-square-text');
  expect(boxOf(chat.css('svg')).y).toBeLessThan(boxOf(chat).y + boxOf(chat).height / 2);
  await expect.element(projects).toHaveClass('on');
  await expect.element(chat).not.toHaveClass('on');

  // On Chat's list, Chat showing, where it stood.
  const chats = [chatOf('c1')];
  await screen.rerender(<WholeChatList chats={chats} />);
  await expect.element(screen.getByTestId('chats.list')).toBeVisible();
  await expect.element(tabs).toBeVisible();
  await expect.element(chat).toHaveAttribute('aria-selected', 'true');
  await expect.element(chat).toHaveClass('on');
  expect(boxOf(tabs)).toEqual(line);

  // Out of view under a view: a chat's, the picker's and the popup's screen.
  for (const [what, view] of [
    ['a chat’s', <WholeChatList chats={chats} over children={<OpenedChat chat={chats[0]} />} />],
    ['the picker’s', <WholeChatList chats={chats} picker={<div />} />],
    ['the popup’s', <WholeChatList chats={chats} popup={<div />} />],
  ] as const) {
    await screen.rerender(view);
    await expect.element(tabs, { message: what }).not.toBeVisible();
    await screen.rerender(<WholeChatList chats={chats} />);
    await expect.element(tabs).toBeVisible();
  }
});
