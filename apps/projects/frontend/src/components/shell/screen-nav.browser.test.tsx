/**
 * The dot on Chat's tab in the top bar (screen-nav.tsx; F175.4), as it is drawn. When it stands, what
 * takes it away and a tab's press are tests/chats/tab.spec.ts's.
 */

import { expect, test } from 'vitest';
import { boxOf } from 'pilot-ui/testing/boxes';
import { WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';

test('Chat’s dot is white on the bar’s blue at its icon’s corner, with no count, and leaves the tab its name', async () => {
  const screen = await mount(<WholeTopBar />);
  const dot = screen.getByTestId('shell.screens.chat.unread');
  expect(dot.query()).toBeNull();

  await screen.rerender(<WholeTopBar dot />);
  await expect.element(dot).toBeVisible();
  expect(dot.element().textContent).toBe('');
  const tab = screen.getByTestId('shell.screens.chat');
  await expect.element(tab).toHaveAccessibleName('Chat');
  const { backgroundColor, boxShadow } = getComputedStyle(dot.element());
  expect(backgroundColor).toBe('rgb(255, 255, 255)');
  expect(boxShadow).toBe(`${getComputedStyle(screen.getByTestId('app-shell.topbar').element()).backgroundColor} 0px 0px 0px 2px`);
  const [box, icon] = [dot, tab.css('svg')].map(boxOf);
  expect([box.width, box.height]).toEqual([8, 8]);
  expect(box.right).toBeCloseTo(icon.right + 3, 0);
  expect(box.y).toBeCloseTo(icon.y - 1, 0);
});
