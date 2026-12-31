/**
 * The page's bar in its two forms (bars.tsx): the one block of colour across the page's top, white on the primary
 * in both themes, with Pilot's mark and its name at its left and the avatar at its right.
 */

import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { SIZE, THEME } from '@/lib/look';

const avatar = <span className="avatar">AE</span>;

test.each([
  { bar: 'the top bar', drawn: <TopBar menu={avatar} />, testId: 'app-shell.topbar', width: 1280, height: 56, left: 20, right: 20, logo: 32 },
  { bar: 'the head of a phone’s home', drawn: <HomeHead menu={avatar} />, testId: 'shell.home-head', width: 390, height: 52, left: 16, right: 12, logo: 28 },
])('$bar is Pilot’s block of colour, its mark and name at the left and the avatar at the right', async ({ drawn, testId, width, height, left, right, logo }) => {
  await page.viewport(width, 800);
  // 100 %, whichever step a window starts at.
  SIZE.keep(1);
  const screen = await render(drawn);
  const bar = screen.getByTestId(testId);
  expect(boxOf(bar)).toMatchObject({ x: 0, y: 0, width, height });

  const brand = bar.css('.brand');
  await expect.element(brand).toHaveTextContent('Pilot');
  await expect.element(brand).toHaveStyle({ fontSize: '20px', fontWeight: '700' });
  const mark = brand.css('img.logo');
  expect(boxOf(mark)).toMatchObject({ x: left, y: (height - logo) / 2, width: logo, height: logo });
  // Three times the top bar's 32px, so that it is sharp on a phone.
  await expect.poll(() => (mark.element() as HTMLImageElement).naturalWidth).toBe(96);
  expect(width - boxOf(bar.css('.avatar')).right).toBe(right);

  for (const theme of ['light', 'dark'] as const) {
    THEME.keep(theme);
    await expect.element(bar).toHaveStyle({ backgroundColor: cssColour('hsl(var(--primary))'), color: 'rgb(255, 255, 255)' });
  }
});
