/** Which tab of the top bar (screen-nav.tsx; F160.1) is marked as the screen that shows, by the address alone. */

import { expect, test } from 'vitest';
import { WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';

test('at a new chat’s address Chat’s tab alone is marked', async () => {
  const screen = await mount(<WholeTopBar />, { at: '/#chat/new' });
  const marked = screen.getByTestId('shell.screens').css('a.active');
  await expect.element(screen.getByTestId('shell.screens.chat')).toHaveAttribute('aria-current', 'page');
  expect(marked.elements()).toEqual([screen.getByTestId('shell.screens.chat').element()]);
});
