/**
 * What tells a phone (use-phone.ts; F98.3): a window under 744 px, or a screen under 600 px either way, so that a
 * phone on its side is one still, and a window on a desktop's screen is none for being short. That the `phone:`
 * variant tells the same windows apart is theme.browser.test.tsx's.
 */

import { useEffect } from 'react';
import { expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { isPhone, usePhone } from './use-phone';

const Which = () => <p>{usePhone() ? 'phone' : 'desk'}</p>;

test.each([
  { which: 'of 390 by 844', size: [390, 844], is: 'phone' },
  { which: 'of 844 by 390, a phone on its side,', size: [844, 390], is: 'phone' },
  { which: 'of 743px on a desktop’s screen', size: [743, 800], desktop: true, is: 'phone' },
  { which: 'of 744px on a desktop’s screen', size: [744, 800], desktop: true, is: 'desk' },
  { which: 'of 1280 by 420 on a desktop’s screen', size: [1280, 420], desktop: true, is: 'desk' },
])('a window $which is a $is’s, and a part drawn before hears of it, and of the way back', async ({ size: [width, height], desktop, is }) => {
  const which = (await render(<Which />)).getByText(/phone|desk/);
  await expect.element(which).toHaveTextContent('desk');
  await page.viewport(width, height);
  if (desktop) await commands.desktopScreen();
  await expect.element(which).toHaveTextContent(is);
  expect(isPhone()).toBe(is === 'phone');

  await page.viewport(1280, 720);
  await expect.element(which).toHaveTextContent('desk');
  expect(isPhone()).toBe(false);
});

test('a window that gets a phone’s size, and back, has a part and what it stands in drawn anew at once, though the part listened first', async () => {
  const drawn: string[] = [];
  const word = (phone: boolean) => (phone ? 'phone' : 'desk');
  function Part({ around }: { around: boolean }) {
    const phone = usePhone();
    useEffect(() => void drawn.push(`${word(phone)} in ${word(around)}`));
    return null;
  }
  const Around = () => <Part around={usePhone()} />;
  await render(<Around />);
  await page.viewport(390, 844);
  await expect.poll(() => drawn.at(-1)).toBe('phone in phone');
  await page.viewport(1280, 720);
  await expect.poll(() => drawn.at(-1)).toBe('desk in desk');
  expect(drawn.filter((each) => !['phone in phone', 'desk in desk'].includes(each))).toEqual([]);
});
