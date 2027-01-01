/**
 * The navigation (entries.tsx) in its two forms, drawn from entries of the test's own: icons in the top bar and the
 * tab line at a phone's foot, the one that the page is in marked, a dot where one has its badge, and what a press on one
 * does. What any tab line does
 * is pilot-ui's tab-line.browser.test.tsx's.
 */

import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { TopBar } from '@/components/shell/bars';
import { BarEntries, PhoneEntries } from '@/components/shell/entries';
import type { Entry } from '@/lib/apps';
import { SIZE } from '@/lib/look';

const entry = (title: string, address: string, d: string): Entry => ({
  title,
  address,
  phone: true,
  icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="${d}"/></svg>`,
});
const HARBOUR = entry('Harbour', '/harbour', 'M0 0h24v24h-24z');
const SHIPS = entry('Ships', '/harbour/ships', 'M12 0v24');
const ENTRIES = [HARBOUR, SHIPS];
/** With a badge of its own in the list of the apps. */
const LIGHTHOUSE: Entry = { ...entry('Lighthouse', '/lighthouse', 'M0 12h24'), badge: { entry: 'lamp', dot: 'Lamp out', says: 'a lamp out' } };
const addressOf = ({ address }: Entry) => `${address}/7`;

test('in the top bar each is its icon alone, white, by its name to a screen reader and in its tooltip, a white line under the one that shows', async () => {
  const screen = await render(<TopBar entries={<BarEntries entries={ENTRIES} current={SHIPS} dots={[]} onGo={() => undefined} addressOf={addressOf} />} menu={null} />);
  const bar = screen.getByTestId('app-shell.topbar');
  const [harbour, ships] = ['Harbour', 'Ships'].map((name) => screen.getByRole('link', { name }));
  await expect.element(harbour).toHaveTextContent('');
  await expect.element(harbour).toHaveAttribute('title', 'Harbour');
  await expect.element(harbour).toHaveAttribute('href', '/harbour/7');
  await expect.element(harbour).not.toHaveAttribute('aria-current');
  await expect.element(ships).toHaveAttribute('aria-current', 'page');

  // Side by side after the name, as high as the bar.
  const brand = boxOf(bar.css('.brand'));
  const [first, second] = [boxOf(harbour), boxOf(ships)];
  expect(first).toMatchObject({ x: brand.right + 12, y: 0, width: 40, height: 56 });
  expect(second).toMatchObject({ x: first.right, y: 0, width: 40, height: 56 });

  // The SVG of the list is as large as its icon, in the middle of it, in the bar's white.
  const icon = boxOf(harbour.css('.icon'));
  expect(icon).toMatchObject({ width: 22, height: 22, x: first.x + 9, y: 17 });
  const drawn = boxOf(harbour.css('path'));
  expect(drawn.x).toBeCloseTo(icon.x, 1);
  expect([drawn.y, drawn.width, drawn.height].map(Math.round)).toEqual([icon.y, 22, 22]);
  await expect.element(harbour.css('path')).toHaveStyle({ stroke: 'rgb(255, 255, 255)' });

  const line = (link: typeof ships) => getComputedStyle(link.element(), '::after');
  expect(line(ships).backgroundColor).toBe('rgb(255, 255, 255)');
  expect([line(ships).width, line(ships).height, line(ships).bottom]).toEqual(['28px', '3px', '10px']);
  expect(line(harbour).backgroundColor).toBe('rgba(0, 0, 0, 0)');
  await harbour.hover();
  expect(line(harbour).backgroundColor).toBe(cssColour('rgb(255 255 255 / 0.4)'));
});

test('a press in the top bar goes to another entry, does nothing on the one that shows, and with a key held is the browser’s', async () => {
  const onGo = vi.fn();
  const screen = await render(<BarEntries entries={ENTRIES} current={SHIPS} dots={[]} onGo={onGo} addressOf={addressOf} />);
  await screen.getByRole('link', { name: 'Ships' }).click();
  expect(onGo).not.toHaveBeenCalled();
  await screen.getByRole('link', { name: 'Harbour' }).click();
  expect(onGo.mock.calls).toEqual([[HARBOUR]]);

  // What is left to the browser is let through by the press alone, and held back here, so that no tab opens.
  const left: boolean[] = [];
  const hold = (event: MouseEvent) => {
    left.push(!event.defaultPrevented);
    event.preventDefault();
  };
  window.addEventListener('click', hold);
  for (const key of ['Control', 'Shift', 'Alt', 'Meta']) {
    await userEvent.keyboard(`{${key}>}`);
    await screen.getByRole('link', { name: 'Harbour' }).click();
    await userEvent.keyboard(`{/${key}}`);
  }
  window.removeEventListener('click', hold);
  expect(left).toEqual([true, true, true, true]);
  expect(onGo).toHaveBeenCalledTimes(1);
});

test('on a phone each is its icon over its name in the tab line, the one that shows on its pill, or none', async () => {
  await page.viewport(390, 844);
  // 100 %, whichever step a window starts at.
  SIZE.keep(1);
  const onGo = vi.fn();
  const screen = await render(<PhoneEntries entries={ENTRIES} current={SHIPS} dots={[]} onGo={onGo} keyboardUp={false} />);
  const [harbour, ships] = ['Harbour', 'Ships'].map((name) => screen.getByRole('tab', { name }));
  await expect.element(ships).toHaveAttribute('aria-selected', 'true');
  await expect.element(harbour).toHaveAttribute('aria-selected', 'false');
  expect(boxOf(harbour.css('.icon'))).toMatchObject({ width: 20, height: 20 });
  expect(Math.round(boxOf(harbour.css('path')).width)).toBe(20);

  await ships.click();
  expect(onGo).not.toHaveBeenCalled();
  await harbour.click();
  expect(onGo.mock.calls).toEqual([[HARBOUR]]);

  await screen.rerender(<PhoneEntries entries={ENTRIES} current={undefined} dots={[]} onGo={onGo} keyboardUp={false} />);
  for (const tab of [harbour, ships]) await expect.element(tab).toHaveAttribute('aria-selected', 'false');
});

test('a dot stands on the corner of an entry’s icon while its badge is among those that the person has, white in the top bar, ringed in the bar’s blue', async () => {
  const under = (...dots: string[]) => <TopBar entries={<BarEntries entries={[SHIPS, LIGHTHOUSE]} current={SHIPS} dots={dots} onGo={() => undefined} addressOf={addressOf} />} menu={null} />;
  const screen = await render(under('ships', 'lamp'));
  const dot = screen.getByRole('img');
  // One, since the list has no badge for the ships.
  await expect.element(dot).toHaveAccessibleName('Lamp out');
  const link = screen.getByRole('link', { name: 'Lighthouse', exact: true });
  expect(link.element().contains(dot.element())).toBe(true);
  const [icon, own] = [boxOf(link.css('.icon')), boxOf(dot)];
  expect(own).toMatchObject({ width: 8, height: 8, x: icon.right + 3 - 8, y: icon.y - 1 });
  await expect.element(dot).toHaveStyle({ backgroundColor: 'rgb(255, 255, 255)', boxShadow: `${cssColour('hsl(var(--primary))')} 0px 0px 0px 2px` });

  await screen.rerender(under('ships'));
  await expect.element(dot).not.toBeInTheDocument();
});

test('on a phone a tab has the dot by the same badge, and says it after its name', async () => {
  await page.viewport(390, 844);
  const entries = [SHIPS, LIGHTHOUSE];
  const under = (...dots: string[]) => <PhoneEntries entries={entries} current={SHIPS} dots={dots} onGo={() => undefined} keyboardUp={false} />;
  const screen = await render(under('ships', 'lamp'));
  const tab = screen.getByRole('tab', { name: 'Lighthouse, a lamp out', exact: true });
  const icon = tab.css('.icon').element();
  await expect.element(tab.css('.unread')).toBeVisible();
  expect(screen.getByTestId('shell.tabs').css('.unread').elements()).toHaveLength(1);

  await screen.rerender(under());
  const bare = screen.getByRole('tab', { name: 'Lighthouse', exact: true });
  await expect.element(bare).toBeVisible();
  expect(bare.css('.unread').query()).toBeNull();
  // The icon is drawn anew by nothing that a dot does.
  expect(bare.css('.icon').element()).toBe(icon);
});
